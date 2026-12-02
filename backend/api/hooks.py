"""
StreamingHook — pushes AfterToolCall events into an asyncio Queue from the agent thread,
so the SSE generator can forward them to the browser in real time.

It also remembers the listings the agent searched and the scores it computed, so the final
`done` event can carry structured `products` next to the agent's prose answer.

Listings and photos are kept per chat, not per request: pass `store` (loaded from session_store) and
`on_update` (saves it), so a follow-up turn that only re-scores earlier items still finds their titles.
Scores stay per request, so each answer shows only what was scored in that turn.
"""

import asyncio
import json
import logging
import threading

from strands.hooks import AfterToolCallEvent, HookProvider

logger = logging.getLogger(__name__)


def _result_json(result):
    """Parse the JSON a tool returned out of Strands' {"content": [{"text": ...}]} wrapper.

    Concatenates all text blocks before parsing (the same approach as recorder.py's
    read_tool_output) so large responses split across multiple content blocks are handled.
    """
    if not isinstance(result, dict):
        return None
    parts = [
        block.get("text", "")
        for block in (result.get("content") or [])
        if isinstance(block, dict) and block.get("text")
    ]
    text = "".join(parts)
    if not text:
        return None
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def _url_key(url) -> str:
    """Normalize URL for matching — strips all query params so a listing URL with
    tracking params (wmlspartner, veh, cn …) still matches the clean URL the agent
    passes to score_product. The product identity is always in the path for the
    retailers we work with (Amazon /dp/ASIN, Walmart /ip/.../ID, etc.)."""
    from urllib.parse import urlsplit, urlunsplit
    try:
        p = urlsplit(str(url).strip())
        return urlunsplit((p.scheme.lower(), p.netloc.lower().replace("www.", ""),
                           p.path.rstrip("/"), "", ""))
    except Exception:
        return str(url).strip()


class StreamingHook(HookProvider):
    def __init__(self, queue: asyncio.Queue, loop: asyncio.AbstractEventLoop,
                 store: dict | None = None, on_update=None):
        self._queue = queue
        self._loop = loop
        self.calls: list[dict] = []
        # when a store is given these dicts live inside it, so earlier turns' data is already here
        store = store if store is not None else {}
        self._listings: dict[str, dict] = store.setdefault("listings", {})
        self._images: dict[str, str] = store.setdefault("images", {})   # product page url -> image read from the page
        self._scored: dict[str, dict] = {}
        self._on_update = on_update
        self._lock = threading.Lock()   # tools can finish on different threads at once

    def register_hooks(self, registry, **kwargs):
        registry.add_callback(AfterToolCallEvent, self._on_tool_call)

    def _on_tool_call(self, event: AfterToolCallEvent):
        result = event.result
        status = (
            result.get("status", "success") if isinstance(result, dict) else "success"
        )
        call = {
            "tool": event.tool_use["name"],
            "status": status,
            "blocked": event.cancel_message is not None,
        }
        self.calls.append(call)
        try:
            self._collect(event)
        except Exception:
            logger.warning(
                "could not collect product data from %s", call["tool"], exc_info=True
            )
        # thread-safe push into the asyncio queue
        self._loop.call_soon_threadsafe(
            self._queue.put_nowait, {"event": "tool_call", "data": call}
        )

    def _collect(self, event: AfterToolCallEvent):
        if event.cancel_message is not None:
            return
        name = event.tool_use.get("name")
        data = _result_json(event.result)
        changed = False
        with self._lock:
            if name == "search_listings" and isinstance(data, list):
                for item in data:
                    if isinstance(item, dict) and item.get("url") and item.get("title"):
                        key = _url_key(item["url"])
                        self._listings.pop(key, None)   # re-add so the newest are last
                        self._listings[key] = item
                        changed = True
            elif name == "fetch_product_evidence" and isinstance(data, dict):
                image = data.get("image_url")
                if isinstance(image, str) and image.startswith(("http://", "https://")):
                    for url in (data.get("url"), (event.tool_use.get("input") or {}).get("url")):
                        if url:
                            key = _url_key(url)
                            self._images.pop(key, None)
                            self._images[key] = image
                            changed = True
            elif name == "score_product" and isinstance(data, dict):
                if data.get("url") and data.get("available", True):
                    self._scored[_url_key(data["url"])] = {
                        "scores": data,
                        "inputs": dict(event.tool_use.get("input") or {}),
                    }
            snapshot = {"listings": dict(self._listings), "images": dict(self._images)} if changed else None
        if snapshot is not None and self._on_update is not None:
            self._on_update(snapshot)

    def products(self) -> list[dict]:
        """Every product the agent scored this turn, eligible ones first, best overall score first."""
        items = []
        for key, entry in self._scored.items():
            scores = entry["scores"]
            inputs = entry["inputs"]
            listing = self._listings.get(key, {})
            items.append(
                {
                    "title": listing.get("title") or "Unnamed listing",
                    "merchant": listing.get("merchant") or "Unknown seller",
                    "price": listing.get("price", inputs.get("price")),
                    "rating": listing.get("rating"),
                    "reviews": listing.get("reviews"),
                    "url": scores["url"],
                    # the product page's own photo is best; the search thumbnail covers products with no page read
                    "image_url": self._images.get(key) or listing.get("thumbnail"),
                    "scores": {
                        k: scores.get(k)
                        for k in ("price", "quality", "legitimacy", "overall")
                    },
                    "eligible": bool(scores.get("eligible")),
                    "risk": scores.get("risk"),
                    "evidence": [str(line) for line in (scores.get("evidence") or [])],
                    "natural_fiber_pct": inputs.get("natural_fiber_pct"),
                    "composition": inputs.get("composition"),
                }
            )
        items.sort(key=lambda p: (not p["eligible"], -(p["scores"]["overall"] or 0)))
        return items
