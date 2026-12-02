"""
POST /chat — streams the agent's work as Server-Sent Events.

SSE event types the frontend will receive, in order:
  thinking   → agent started, show a loading indicator (carries the session_id)
  tool_call  → one tool finished (search, merchant check, page read, score, question)
  question   → agent is waiting for the shopper; answer it with POST /chat/answer
  done       → final markdown response + session_id + usage stats
  error      → something went wrong; show an error state

POST /chat/answer — delivers the shopper's reply to a waiting question. The same
agent run then continues; the stream stays open while it waits.

DELETE /chat/{session_id} — ends a chat: forgets everything saved for it (the agent's memory and the
product data for the cards). Chats idle for two hours are removed the same way when a new chat starts.
"""

import asyncio
import contextvars
import json
import queue as queue_module
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import AsyncGenerator

from fastapi import APIRouter, HTTPException, Response
from sse_starlette.sse import EventSourceResponse
from strands import tool

from quickshop.agent.orchestrator import build_agent
from quickshop.evidence.tool import get_usage
from quickshop.tools import DEFAULT_TOOLS
from .. import session_store
from ..hooks import StreamingHook
from ..models import AnswerRequest, AnswerResponse, ChatRequest

router = APIRouter(tags=["chat"])

# One shared executor — the agent is CPU/IO-bound, 4 workers is plenty
_executor = ThreadPoolExecutor(max_workers=4)

# How long ask_user waits for the shopper before the agent moves on.
ANSWER_TIMEOUT_S = 300


@dataclass
class _Run:
    """One running /chat request: where its events go and where answers arrive."""

    session_id: str
    queue: asyncio.Queue
    loop: asyncio.AbstractEventLoop
    answers: queue_module.Queue = field(default_factory=queue_module.Queue)
    ask_lock: threading.Lock = field(default_factory=threading.Lock)  # one question at a time
    state_lock: threading.Lock = field(default_factory=threading.Lock)
    waiting: bool = False
    closed: bool = False

    def push(self, event: str, data: dict) -> None:
        self.loop.call_soon_threadsafe(self.queue.put_nowait, {"event": event, "data": data})

    def answer(self, text: str | None) -> bool:
        """Hand an answer (None = the shopper left) to a waiting ask_user. False if none waits."""
        with self.state_lock:
            if not self.waiting:
                return False
            self.waiting = False
            self.answers.put(text)
            return True


# Strands runs tools on other threads but copies contextvars into them,
# so ask_user finds its request here (a thread-local would not be visible).
_current_run: contextvars.ContextVar[_Run | None] = contextvars.ContextVar("current_run", default=None)

# session_id -> the run currently streaming for it, so /chat/answer can find it
_runs: dict[str, _Run] = {}
_runs_lock = threading.Lock()


@tool
def ask_user(question: str) -> str:
    """Ask the shopper a short clarifying question (e.g. their size or height).

    Ask one question at a time and only for what is strictly needed.
    The shopper's reply arrives in this same conversation; wait for it.

    Args:
        question: The question to show the shopper.

    Returns:
        The shopper's answer, or a note that there was no answer.
    """
    run = _current_run.get()
    if run is None:
        return "No answer given. Continue without it and say so in your reply."
    with run.ask_lock:
        with run.state_lock:
            if run.closed:
                return "The shopper has left. Stop and give your best answer without it."
            while not run.answers.empty():  # drop a reply that arrived after an earlier timeout
                run.answers.get_nowait()
            run.waiting = True
        run.push("question", {"question": question, "session_id": run.session_id})
        try:
            answer = run.answers.get(timeout=ANSWER_TIMEOUT_S)
        except queue_module.Empty:
            with run.state_lock:
                run.waiting = False
            return (
                "The shopper did not reply within five minutes. Continue without it "
                "and say so in your reply."
            )
    if answer is None:
        return "The shopper has left. Stop and give your best answer without it."
    return answer.strip() or "No answer given. Continue without it and say so in your reply."


# Replace stdin ask_user with the web version
_WEB_TOOLS = [t for t in DEFAULT_TOOLS if t.tool_name != "ask_user"] + [ask_user]


def _sse(event: str, payload: dict) -> dict:
    """Format one SSE event for sse-starlette."""
    return {"event": event, "data": json.dumps(payload)}


def _credits_used() -> int:
    """Firecrawl credits spent so far by this server process (the counter is never reset)."""
    try:
        return int(get_usage().get("firecrawl", {}).get("credits_used", 0))
    except Exception:
        return 0


def _active_session_ids() -> set[str]:
    with _runs_lock:
        return set(_runs)


async def _agent_stream(query: str, session_id: str) -> AsyncGenerator[dict, None]:
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()
    run = _Run(session_id=session_id, queue=queue, loop=loop)
    # what earlier turns of this chat found (titles, sellers, photos), so follow-up cards are complete
    streaming_hook = StreamingHook(
        queue,
        loop,
        store=session_store.load(session_id),
        on_update=lambda data: session_store.save(session_id, data),
    )

    with _runs_lock:
        if session_id in _runs:
            yield _sse("error", {"message": "This conversation is already running.", "code": "BUSY"})
            return
        _runs[session_id] = run

    def _run():
        _current_run.set(run)
        try:
            agent = build_agent(
                tools=_WEB_TOOLS,
                session_id=session_id,
                extra_hooks=[streaming_hook],
            )
            credits_before = _credits_used()
            result = agent(query)
            response_text = str(result).strip()
            credits = max(_credits_used() - credits_before, 0)
            run.push(
                "done",
                {
                    "response": response_text,
                    "session_id": session_id,
                    "tool_calls": len(streaming_hook.calls),
                    "firecrawl_credits": credits,
                    "products": streaming_hook.products(),
                },
            )
        except Exception as exc:
            run.push("error", {"message": str(exc), "code": "AGENT_ERROR"})
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)  # sentinel

    try:
        yield _sse(
            "thinking",
            {"message": "Finding the best options for you…", "session_id": session_id},
        )
        loop.run_in_executor(_executor, contextvars.Context().run, _run)
        while True:
            item = await queue.get()
            if item is None:
                break
            yield _sse(item["event"], item["data"])
    finally:
        # Stream ended or the browser went away: release a waiting question so the
        # agent thread does not sit for the full timeout, and stop routing answers here.
        with run.state_lock:
            run.closed = True
        run.answer(None)
        with _runs_lock:
            if _runs.get(session_id) is run:
                del _runs[session_id]


@router.post(
    "/chat",
    summary="Start or continue a shopping conversation",
    description=(
        "Streams the agent's progress as Server-Sent Events. "
        "Connect with `EventSource` or any SSE client. "
        "Pass back the `session_id` from the `thinking` or `done` event to continue the conversation."
    ),
)
async def chat(body: ChatRequest):
    session_id = body.session_id or str(uuid.uuid4())
    if not session_store.is_valid_session_id(session_id):
        raise HTTPException(status_code=422, detail="session_id must be a lowercase UUID.")
    if body.session_id is None:
        # a new chat is a good moment to clear out chats nobody came back to
        await asyncio.to_thread(session_store.sweep, _active_session_ids())
    return EventSourceResponse(_agent_stream(body.query, session_id))


@router.post(
    "/chat/answer",
    response_model=AnswerResponse,
    summary="Answer the question the agent is waiting on",
    description=(
        "Send the shopper's reply to a `question` event. The open /chat stream for "
        "that session continues. Returns 409 when no question is waiting."
    ),
    responses={409: {"description": "No question is waiting for this session"}},
)
async def answer(body: AnswerRequest):
    with _runs_lock:
        run = _runs.get(body.session_id)
    if run is None or not run.answer(body.answer):
        raise HTTPException(status_code=409, detail="No question is waiting for this session.")
    return AnswerResponse()


@router.delete(
    "/chat/{session_id}",
    status_code=204,
    summary="End a chat and forget it",
    description=(
        "Deletes everything saved for the chat: the agent's memory and the product data. "
        "If the chat is still running, its stream is closed first. Safe to call for a chat that no longer exists."
    ),
)
async def end_chat(session_id: str):
    if not session_store.is_valid_session_id(session_id):
        raise HTTPException(status_code=422, detail="session_id must be a lowercase UUID.")
    with _runs_lock:
        run = _runs.get(session_id)
    if run is not None:
        # release a waiting question so the agent thread does not sit for the full timeout
        with run.state_lock:
            run.closed = True
        run.answer(None)
    await asyncio.to_thread(session_store.delete, session_id)
    return Response(status_code=204)
