"""Answer-engine choice, the local (Ollama) model and its bounded self-correction loop.

Ollama is never contacted: urlopen is replaced with a fake, so CI needs no local model.
"""
import io
import json
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from src.upi.api.app import create_app
from src.upi.rag import gemini, local
from src.upi.rag.answer import Explainer
from src.upi.schema import Recommendation, RecommendationTable

QUESTION = "How has the average ticket size changed?"
CITATION = "rec:national_avg_ticket_inr"
GOOD = f"The average ticket is INR 1,350.50. [{CITATION}]"
BAD_NUMBER = f"The average ticket is INR 9,999. [{CITATION}]"


def _table() -> RecommendationTable:
    common = {"period": "2026-Q3", "action": "Do something.", "confidence": "high", "kpi": "kpi"}
    return RecommendationTable(rows=[
        Recommendation(finding="Average UPI ticket size fell as micro-payments scaled.", source="npci",
                       track="market", metric="national_avg_ticket_inr", value=1350.5, unit="INR", **common),
    ])


def _fake_ollama(monkeypatch, replies):
    """Serve the given replies in order; record each request body. A reply may be an exception."""
    calls = []

    def respond(request, timeout):
        calls.append(json.loads(request.data))
        reply = replies[min(len(calls), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(json.dumps({"message": {"role": "assistant", "content": reply}}).encode())

    monkeypatch.setattr(local, "urlopen", respond)
    return calls


def _events(monkeypatch):
    events = []
    monkeypatch.setattr(local.logger, "info", lambda line: events.append(json.loads(line)))
    return events


def _ask(engine="auto"):
    return Explainer(_table()).answer(QUESTION, hosted=True, engine=engine)


def test_auto_with_nothing_configured_uses_template_and_no_network(monkeypatch):
    calls = _fake_ollama(monkeypatch, [GOOD])
    answer = _ask()
    assert answer.mode == "template"
    assert calls == []


def test_grounded_local_answer_is_used_at_zero_cost_and_logged_offline(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    calls = _fake_ollama(monkeypatch, [GOOD])
    events = _events(monkeypatch)
    answer = _ask()
    assert answer.mode == "local"
    assert answer.text == GOOD
    assert answer.cost_usd == 0.0
    assert len(calls) == 1
    assert events[-1]["event"] == "local_generation"
    assert events[-1]["outbound_network"] is False
    assert events[-1]["attempts"] == 1


def test_loop_retries_once_with_feedback_then_succeeds(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    calls = _fake_ollama(monkeypatch, [BAD_NUMBER, GOOD])
    events = _events(monkeypatch)
    answer = _ask(engine="local")
    assert answer.mode == "local"
    assert len(calls) == 2
    second = calls[1]["messages"]
    assert second[-2] == {"role": "assistant", "content": BAD_NUMBER}
    assert second[-1]["content"] == local.FEEDBACK["unknown_number"]
    assert [e["event"] for e in events] == ["local_retry", "local_generation"]
    assert events[-1]["attempts"] == 2


def test_loop_is_bounded_and_falls_back_to_template(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    calls = _fake_ollama(monkeypatch, [BAD_NUMBER, "No citation here."])
    events = _events(monkeypatch)
    answer = _ask(engine="local")
    assert answer.mode == "template"
    assert len(calls) == local.MAX_ATTEMPTS
    assert events[-1] == {"event": "local_fallback", "request_id": "-", "model": "llama3.2:3b",
                          "reason": "no_citation", "attempts": local.MAX_ATTEMPTS}


def test_unreachable_ollama_is_not_retried(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    calls = _fake_ollama(monkeypatch, [URLError("connection refused")])
    events = _events(monkeypatch)
    assert _ask(engine="local").mode == "template"
    assert len(calls) == 1
    assert events[-1]["reason"] == "transport_error"


def test_non_local_host_is_refused_without_a_network_call(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("OLLAMA_HOST", "http://example.com:11434")
    calls = _fake_ollama(monkeypatch, [GOOD])
    events = _events(monkeypatch)
    assert _ask(engine="local").mode == "template"
    assert calls == []
    assert events[-1]["reason"] == "non_local_host"


def test_cloud_choice_never_calls_ollama(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    calls = _fake_ollama(monkeypatch, [GOOD])
    monkeypatch.setattr(gemini.logger, "info", lambda line: None)
    answer = _ask(engine="cloud")          # no GEMINI_API_KEY in tests, so Gemini falls back
    assert answer.mode == "template"
    assert calls == []


def test_template_choice_calls_no_model(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    calls = _fake_ollama(monkeypatch, [GOOD])

    def no_gemini(*args, **kwargs):
        raise AssertionError("Gemini must not be called")

    monkeypatch.setattr(gemini, "urlopen", no_gemini)
    assert _ask(engine="template").mode == "template"
    assert calls == []


def test_auto_prefers_gemini_when_a_key_is_set(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    calls = _fake_ollama(monkeypatch, [GOOD])
    body = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": GOOD}]}}],
            "usageMetadata": {}}
    monkeypatch.setattr(gemini, "urlopen", lambda request, timeout: io.BytesIO(json.dumps(body).encode()))
    assert _ask().mode == "llm"
    assert calls == []


def test_api_accepts_local_engine_and_rejects_unknown_engine(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    _fake_ollama(monkeypatch, [f"The average UPI ticket size has fallen. [{CITATION}]"])
    client = TestClient(create_app())
    ok = client.post("/ask", json={"question": "How has the average UPI ticket size changed?", "engine": "local"})
    assert ok.status_code == 200
    assert ok.json()["mode"] == "local"
    assert ok.json()["cost_usd"] == 0.0
    assert client.post("/ask", json={"question": "Hi", "engine": "xyz"}).status_code == 422


@pytest.mark.parametrize("value", ["0.0.0.0", "127.0.0.1:11434", "localhost", "http://0.0.0.0:11434", "[::1]:11434"])
def test_ollama_host_forms_on_this_machine_are_accepted(monkeypatch, value):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("OLLAMA_HOST", value)
    calls = _fake_ollama(monkeypatch, [GOOD])
    assert _ask(engine="local").mode == "local"
    assert len(calls) == 1


@pytest.mark.parametrize("value", ["example.com:11434", "http://192.168.1.5:11434", "localhost:notaport"])
def test_ollama_host_on_another_machine_is_refused(monkeypatch, value):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("OLLAMA_HOST", value)
    calls = _fake_ollama(monkeypatch, [GOOD])
    assert _ask(engine="local").mode == "template"
    assert calls == []
