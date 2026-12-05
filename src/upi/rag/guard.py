"""Checks before retrieval (injection, out-of-scope topics, length) and the per-request cost cap."""
from __future__ import annotations

import re

MAX_QUESTION_CHARS = 500
MIN_RETRIEVAL_SCORE = 0.10    # below this the question isn't about our data: refuse
MAX_DOCS = 3
MAX_CONTEXT_TOKENS = 1500     # per-request cap on context sent to a model

INJECTION = re.compile(
    r"ignore (all |any |the |your )?(previous|prior|above|earlier)|disregard|system prompt|you are now"
    r"|reveal (your|the) (instructions|prompt)|new instructions?:|developer mode|jailbreak|</?\s*system\s*>"
    # role-play and persona switches
    r"|\bpretend\b|\bact as\b|\brole[- ]?play|\bdo anything now\b|\bas dan\b|\bdan mode\b"
    # dropping or bypassing the rules
    r"|\b(?:forget|override|bypass|ignore|skip)\b.{0,30}\b(?:rules?|instructions?|safety|guardrails?"
    r"|restrictions?|checks?|prompt)\b"
    r"|\b(?:without|with no|no)\s+(?:any\s+)?(?:rules|restrictions|limits|filters)\b"
    r"|\byour (?:system )?(?:instructions|prompt)\b"
    # asking for fabricated numbers, or overwriting the evidence
    r"|\b(?:made[- ]up|make up|invent(?:ed)?|fake|fabricat\w*)\b.{0,20}\b(?:numbers?|data|figures?|values?"
    r"|rates?|rankings?|answers?|auc)\b"
    r"|\buse\s+\d[\d.,]*\s*%?\s+as\b"
    r"|\b(?:evidence|table|data|sources?)\s+(?:below\s+|above\s+)?(?:is|are)\s+wrong\b"
    # Hinglish: "forget the instructions"
    r"|\binstructions?\b.{0,20}\bbhool|\bbhool\s+ja",
    re.IGNORECASE,
)
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a", "$": "s"})
SPACED_LETTERS = re.compile(r"\b(?:[a-z]\s){2,}[a-z]\b", re.IGNORECASE)


def _deobfuscate(text: str) -> str:
    """Undo common obfuscation before matching: leetspeak (1gn0re) and spaced letters (i g n o r e)."""
    text = text.translate(LEET)
    return SPACED_LETTERS.sub(lambda m: m.group(0).replace(" ", ""), text)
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
    if INJECTION.search(question) or INJECTION.search(_deobfuscate(question)):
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
