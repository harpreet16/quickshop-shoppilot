"""
Per-chat product memory, kept next to the harness's own session files.

The harness already saves what the agent said and did for each chat (under SESSION_DIR/session and
SESSION_DIR/context). It does not save what the product cards need: each listing's title, seller,
price and photo. Without those, a follow-up turn that only re-scores earlier items shows
"Unnamed listing". This module saves them in one small JSON file per chat:

    .sessions/products/<session_id>.json  ->  {"listings": {...}, "images": {...}, "updated_at": ...}

A chat ends when the shopper presses End chat (delete), or when it has been idle for two hours (sweep).
Session ids come from the browser and become file names, so only lowercase UUIDs are accepted.
"""

import json
import logging
import re
import shutil
import threading
import time
from pathlib import Path

from quickshop.agent.orchestrator import SESSION_DIR

logger = logging.getLogger(__name__)

IDLE_EXPIRY_S = 2 * 60 * 60   # a chat nobody has touched for two hours is deleted
MAX_ITEMS = 200               # newest listings and images kept per chat

# lowercase only: the harness lowercases ids, so "ABC" and "abc" would otherwise share one folder
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

_lock = threading.Lock()


def is_valid_session_id(value) -> bool:
    return isinstance(value, str) and _UUID.match(value) is not None


def _root() -> Path:
    return Path(SESSION_DIR)


def _products_file(session_id: str) -> Path:
    return _root() / "products" / f"{session_id}.json"


def _chat_paths(session_id: str) -> list[Path]:
    """Everything stored for one chat: our product file plus the harness's two folders."""
    root = _root()
    return [_products_file(session_id), root / "session" / session_id, root / "context" / session_id]


def _empty() -> dict:
    return {"listings": {}, "images": {}}


def load(session_id: str) -> dict:
    """The saved product data for this chat, or an empty set when there is none (or it is unreadable)."""
    if not is_valid_session_id(session_id):
        return _empty()
    with _lock:
        try:
            data = json.loads(_products_file(session_id).read_text())
        except (OSError, ValueError):
            return _empty()
    if not isinstance(data, dict):
        return _empty()
    listings, images = data.get("listings"), data.get("images")
    return {
        "listings": listings if isinstance(listings, dict) else {},
        "images": images if isinstance(images, dict) else {},
    }


def save(session_id: str, data: dict) -> None:
    """Write this chat's product data. Never raises: a failed save must not break the chat."""
    if not is_valid_session_id(session_id):
        return
    payload = {
        "listings": dict(list((data.get("listings") or {}).items())[-MAX_ITEMS:]),
        "images": dict(list((data.get("images") or {}).items())[-MAX_ITEMS:]),
        "updated_at": time.time(),
    }
    path = _products_file(session_id)
    with _lock:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # write to a temp file first so a crash never leaves half a file
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload))
            tmp.replace(path)
        except OSError:
            logger.warning("could not save product memory for chat %s", session_id, exc_info=True)


def delete(session_id: str) -> bool:
    """Remove everything stored for this chat. False when the id is not a valid chat id."""
    if not is_valid_session_id(session_id):
        return False
    with _lock:
        for path in _chat_paths(session_id):
            try:
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                logger.warning("could not delete %s", path, exc_info=True)
    return True


def _latest_mtime(path: Path) -> float:
    """When anything under this path last changed (0 if it does not exist)."""
    try:
        latest = path.stat().st_mtime
    except OSError:
        return 0.0
    if path.is_dir():
        for child in path.rglob("*"):
            try:
                latest = max(latest, child.stat().st_mtime)
            except OSError:
                continue
    return latest


def _stored_ids() -> set[str]:
    ids = set()
    root = _root()
    for folder in (root / "session", root / "context"):
        if folder.is_dir():
            ids.update(p.name for p in folder.iterdir() if p.is_dir() and is_valid_session_id(p.name))
    products = root / "products"
    if products.is_dir():
        ids.update(p.stem for p in products.glob("*.json") if is_valid_session_id(p.stem))
    return ids


def sweep(active=frozenset(), max_age_s: float = IDLE_EXPIRY_S, now: float | None = None) -> list[str]:
    """Delete every chat idle for longer than max_age_s. Chats in `active` (running now) are kept.

    Only folders named like a UUID are touched, so anything else in the directory is left alone.
    Returns the ids that were deleted.
    """
    now = time.time() if now is None else now
    removed = []
    for session_id in _stored_ids():
        if session_id in active:
            continue
        last_touched = max(_latest_mtime(path) for path in _chat_paths(session_id))
        if last_touched and now - last_touched > max_age_s:
            delete(session_id)
            removed.append(session_id)
    return removed
