import asyncio
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("fastapi")
pytest.importorskip("sse_starlette")

from fastapi.testclient import TestClient  # noqa: E402
from strands._async import run_async  # noqa: E402

from backend.api.main import app  # noqa: E402
from backend.api.routers import chat  # noqa: E402


class _FakeAgent:
    """Calls ask_user the way Strands does: on another thread, with contextvars copied."""

    def __init__(self, questions):
        self.questions = questions

    def __call__(self, query):
        answers = [
            run_async(lambda q=q: asyncio.to_thread(chat.ask_user._tool_func, question=q))
            for q in self.questions
        ]
        return f"query={query} answers={answers}"


@pytest.fixture
def fake_agent(monkeypatch):
    def install(*questions):
        monkeypatch.setattr(chat, "build_agent", lambda **kwargs: _FakeAgent(questions))
        monkeypatch.setattr(chat, "_credits_used", lambda: 0)

    return install


def _events(response):
    event = None
    for line in response.iter_lines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and event:
            yield event, json.loads(line.split(":", 1)[1].strip())
            event = None


def test_question_waits_for_the_answer_and_the_same_run_continues(fake_agent):
    fake_agent("What is your height?")
    with TestClient(app) as client:
        with client.stream("POST", "/chat", json={"query": "black jeans"}) as response:
            seen = []
            for event, data in _events(response):
                seen.append(event)
                if event == "thinking":
                    session_id = data["session_id"]
                elif event == "question":
                    assert data == {"question": "What is your height?", "session_id": session_id}
                    # answer from another thread while the stream is still open
                    reply = {}
                    t = threading.Thread(
                        target=lambda: reply.update(
                            r=client.post("/chat/answer", json={"session_id": session_id, "answer": "5 ft 10"})
                        )
                    )
                    t.start()
                    t.join(timeout=10)
                    assert reply["r"].status_code == 200
                elif event == "done":
                    assert data["response"] == "query=black jeans answers=['5 ft 10']"
                    assert data["session_id"] == session_id
    assert seen == ["thinking", "question", "done"]


def test_answer_without_a_waiting_question_is_rejected(fake_agent):
    with TestClient(app) as client:
        response = client.post("/chat/answer", json={"session_id": "nope", "answer": "32"})
    assert response.status_code == 409


def test_unanswered_question_times_out_and_the_agent_moves_on(fake_agent, monkeypatch):
    fake_agent("What size?")
    monkeypatch.setattr(chat, "ANSWER_TIMEOUT_S", 0.2)
    with TestClient(app) as client:
        with client.stream("POST", "/chat", json={"query": "shirt"}) as response:
            done = [data for event, data in _events(response) if event == "done"]
    assert "did not reply within five minutes" in done[0]["response"]
    assert chat._runs == {}
