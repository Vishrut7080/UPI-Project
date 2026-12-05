"""Caveats are enforced in code: a model answer always shows the caveat of every row it cites."""
import io
import json

from src.upi.rag import gemini, local
from src.upi.rag.answer import Explainer, enforce_caveats
from src.upi.schema import Recommendation, RecommendationTable

CAVEAT = "UK online retailer, 2009-2011: shows the method, not Indian UPI customer behaviour."
REPEAT = "rec:repeat_rate_90d_champions"
TICKET = "rec:national_avg_ticket_inr"


def _explainer() -> Explainer:
    common = {"period": "2026-Q3", "action": "Do something.", "confidence": "high", "kpi": "kpi"}
    return Explainer(RecommendationTable(rows=[
        Recommendation(finding="Champions bought again within 90 days at 61%.", source="uci", track="customer",
                       metric="repeat_rate_90d_champions", value=0.6123, unit="ratio", caveat=CAVEAT, **common),
        Recommendation(finding="Average UPI ticket size fell as micro-payments scaled.", source="npci",
                       track="market", metric="national_avg_ticket_inr", value=1350.5, unit="INR", **common),
    ]))


def _gemini_says(monkeypatch, text):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    body = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}], "usageMetadata": {}}
    monkeypatch.setattr(gemini, "urlopen", lambda request, timeout: io.BytesIO(json.dumps(body).encode()))
    monkeypatch.setattr(gemini.logger, "info", lambda line: None)


def test_dropped_caveat_is_appended_to_a_gemini_answer(monkeypatch):
    _gemini_says(monkeypatch, f"Champions are most likely to buy again. [{REPEAT}]")
    ans = _explainer().answer("Which customers are most likely to buy again?", hosted=True, engine="cloud")
    assert ans.mode == "llm"
    assert ans.text.endswith(f"Caveat: {CAVEAT} [{REPEAT}]")
    assert ans.caveats_enforced == [REPEAT]


def test_kept_caveat_is_not_repeated(monkeypatch):
    kept = f"Champions are most likely to buy again; {CAVEAT.lower()} [{REPEAT}]"
    _gemini_says(monkeypatch, kept)
    ans = _explainer().answer("Which customers are most likely to buy again?", hosted=True, engine="cloud")
    assert ans.text == kept
    assert ans.caveats_enforced == []


def test_row_without_caveat_appends_nothing(monkeypatch):
    text = f"The average ticket is INR 1,350.50. [{TICKET}]"
    _gemini_says(monkeypatch, text)
    ans = _explainer().answer("How has the average ticket size changed?", hosted=True, engine="cloud")
    assert ans.text == text
    assert ans.caveats_enforced == []


def test_dropped_caveat_is_appended_to_a_local_answer(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    reply = {"message": {"role": "assistant", "content": f"Champions return most. [{REPEAT}]"}}
    monkeypatch.setattr(local, "urlopen", lambda request, timeout: io.BytesIO(json.dumps(reply).encode()))
    monkeypatch.setattr(local.logger, "info", lambda line: None)
    ans = _explainer().answer("Which customers are most likely to buy again?", hosted=True, engine="local")
    assert ans.mode == "local"
    assert CAVEAT in ans.text
    assert ans.caveats_enforced == [REPEAT]


def test_template_answers_already_carry_caveats_and_are_untouched():
    ans = _explainer().answer("Which customers are most likely to buy again?")
    assert ans.mode == "template"
    assert CAVEAT in ans.text
    assert ans.caveats_enforced == []


def test_only_cited_rows_get_their_caveat():
    text, appended = enforce_caveats(f"Ticket size fell. [{TICKET}]", {REPEAT: CAVEAT})
    assert appended == [] and CAVEAT not in text
