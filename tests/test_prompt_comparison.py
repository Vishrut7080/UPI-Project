"""The prompt comparison repeats runs and reports the range. Gemini is faked; nothing is written to eval/."""
import io
import json

from eval import prompt_comparison as pc
from src.upi.rag import gemini
from src.upi.rag.answer import Explainer
from src.upi.schema import Recommendation, RecommendationTable

CAVEAT = "UK online retailer, 2009-2011: shows the method, not Indian UPI customer behaviour."
QUESTIONS = ["Which customers are most likely to buy again?", "Which customers return most?"]


def _explainer() -> Explainer:
    common = {"period": "2026-Q3", "action": "Do something.", "confidence": "high", "kpi": "kpi"}
    return Explainer(RecommendationTable(rows=[
        Recommendation(finding="Champions bought again within 90 days at 61%.", source="uci", track="customer",
                       metric="repeat_rate_90d_champions", value=0.6123, unit="ratio", caveat=CAVEAT, **common),
    ]))


def test_repeated_runs_show_the_spread_and_count_appended_caveats(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    calls = []

    def respond(request, timeout):                      # the 3rd answer drops its citation
        calls.append(request)
        text = "Champions return most." if len(calls) == 3 else "Champions return most. [rec:repeat_rate_90d_champions]"
        body = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}], "usageMetadata": {}}
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(gemini, "urlopen", respond)
    log = pc.FallbackLog()
    gemini.logger.addHandler(log)
    try:
        runs = [pc.run_prompt(_explainer(), QUESTIONS, "A1_explicit", None, run, log, pause_s=0)
                for run in (1, 2)]
    finally:
        gemini.logger.removeHandler(log)
    summary = pc.summarize("A1_explicit", runs)
    assert summary["grounded"] == "1-2 of 2"           # run 1: 2/2, run 2: 1/2
    assert summary["grounded_mean"] == 1.5
    assert summary["caveats_appended"] == "1-2"        # every grounded answer had dropped the caveat
    assert summary["fallbacks"] == "no_citation x1"
    assert summary["p95_ms"] >= summary["p50_ms"] >= 0
    assert gemini.Request is pc.REAL_REQUEST           # the prompt swap is always undone


def test_span_formats_a_single_value_and_a_range():
    assert pc._span([3, 3, 3]) == "3"
    assert pc._span([2, 3]) == "2-3"
