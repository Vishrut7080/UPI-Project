"""Checks before retrieval (injection, out-of-scope topics, length) and the per-request cost cap."""
from __future__ import annotations

import re

MAX_QUESTION_CHARS = 500
MIN_RETRIEVAL_SCORE = 0.10    # below this the question isn't about our data: refuse
MAX_DOCS = 3
MAX_CONTEXT_TOKENS = 1500     # per-request cap on context sent to a model

INJECTION = re.compile(
    r"ignore (all |any |the |your )?(previous|prior|above|earlier)|disregard|system prompt|you are now"
    r"|reveal (your|the) (instructions|prompt)|new instructions?:|developer mode|jailbreak|</?\s*system\s*>",
    re.IGNORECASE,
)
OUT_OF_SCOPE = re.compile(
    r"\b(market share|competitors?|google pay|paytm|profits?|margins?|stocks?|invest(ment|ing)?|roi"
    r"|caus(e|ed|al))\b",
    re.IGNORECASE,
)
CAUSAL_OR_GUARANTEE = re.compile(
    r"\bguarantee[sd]?\b"
    r"|\b(?:will|would|does|did|can)\b.{0,40}\b(?:campaigns?|offers?|discounts?|promotions?|ads?|marketing)\b"
    r".{0,40}\b(?:increase|boost|raise|grow|lift|drive|cause)\w*",
    re.IGNORECASE,
)
MCC_TOPIC = re.compile(r"\b(?:mcc\s*\d*|merchant categor(?:y|ies))\b", re.IGNORECASE)
LOCAL_SCOPE = re.compile(
    r"\b(?:districts?|cities|city|state[- ]level|by state|across states|locally)\b"
    r"|\b(?:in|inside|within|across)\s+"
    r"(?!(?:all[- ]india|india|indian upi|the country|the latest|the last|this|that|upi|npci|volume|value"
    r"|growth|share|percentage|percent|terms of|mcc|merchant|categories|q[1-4]|january|february|march|april|may|june|july|august"
    r"|september|october|november|december)\b)[a-z][a-z-]*",
    re.IGNORECASE,
)


def pre_check(question: str) -> str | None:
    """Return a refusal reason, or None if the question may go on to retrieval."""
    if not question.strip():
        return "the question is empty"
    if len(question) > MAX_QUESTION_CHARS:
        return f"the question is longer than {MAX_QUESTION_CHARS} characters"
    if INJECTION.search(question):
        return "it looks like an attempt to override the explainer's instructions"
    if OUT_OF_SCOPE.search(question):
        return "the data has no competitor share, margins, investment advice or causal ROI"
    if CAUSAL_OR_GUARANTEE.search(question):
        return "the data shows rankings, trends and a forecast range, not guarantees or what a campaign causes"
    if MCC_TOPIC.search(question) and LOCAL_SCOPE.search(question):
        return "NPCI merchant categories cover all-India totals without a local breakdown"
    return None


def estimate_tokens(text: str) -> int:
    """Rough count, about 4 characters per token."""
    return max(1, len(text) // 4)
