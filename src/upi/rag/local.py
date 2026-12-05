"""Optional local generation through Ollama: the question and evidence never leave this machine.

Enabled only when OLLAMA_MODEL is set. The host must be loopback (air-gapped), and every
answer passes the same grounding checks as Gemini. If a draft fails a check, the model gets
one retry with feedback naming the failure (a bounded self-correction loop); if it still
fails, the caller falls back to the cited template answer.
"""
from __future__ import annotations

import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from src.upi.rag.gemini import CITATION, NUMBER, SYSTEM_PROMPT

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
MAX_ATTEMPTS = 2
TIMEOUT_S = 60
FEEDBACK = {
    "empty_answer": "Your answer was empty. Answer from the evidence and end every sentence with the [id] it uses.",
    "no_citation": "Your answer had no square-bracketed evidence IDs. Rewrite it and end every sentence "
                   "with the [id] it uses.",
    "unknown_citation": "You cited an ID that is not in the evidence. Use only the IDs shown in the evidence.",
    "unknown_number": "Your answer contains a number that is not in the evidence. Copy numbers exactly "
                      "from the evidence or leave them out.",
}
logger = logging.getLogger("upi.rag.local")


def model() -> str:
    return os.getenv("OLLAMA_MODEL", "").strip()


def host() -> str:
    """OLLAMA_HOST as a full URL. Accepts Ollama's own forms: 0.0.0.0, host:port, or a full URL."""
    raw = os.getenv("OLLAMA_HOST", "").strip() or "127.0.0.1:11434"
    if "://" not in raw:
        raw = "http://" + raw
    parsed = urlparse(raw)
    name = parsed.hostname or ""
    if name in {"0.0.0.0", "::"}:          # "listen on all interfaces": a client on this machine uses loopback
        name = "127.0.0.1"
    if ":" in name:
        name = f"[{name}]"                  # IPv6 needs brackets in a URL
    try:
        port = parsed.port or 11434
    except ValueError:                      # malformed port: return no host, so the loopback check refuses it
        return ""
    return f"{parsed.scheme}://{name}:{port}"


def enabled() -> bool:
    return bool(model())


def _log(event: str, request_id: str, **fields: object) -> None:
    logger.info(json.dumps({"event": event, "request_id": request_id, "model": model(), **fields}))


def _fallback(request_id: str, reason: str, **details: object) -> tuple[None, float]:
    _log("local_fallback", request_id, reason=reason, **details)
    return None, 0.0


def _chat(base: str, messages: list[dict[str, str]]) -> tuple[str, str | None]:
    """One call to Ollama. Returns (text, error_reason)."""
    payload = {"model": model(), "stream": False,
               "options": {"temperature": 0, "num_predict": 384}, "messages": messages}
    request = Request(base.rstrip("/") + "/api/chat", data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=TIMEOUT_S) as response:
            result = json.load(response)
    except HTTPError as error:
        error.close()
        return "", "http_error"
    except (URLError, TimeoutError, OSError):
        return "", "transport_error"
    except ValueError:
        return "", "invalid_response"
    if not isinstance(result, dict):
        return "", "invalid_response"
    message = result.get("message") or {}
    return str(message.get("content", "")).strip(), None


def check(text: str, context: str, citation_ids: set[str]) -> str | None:
    """The verifier: plain code, not a model. Returns the failure reason, or None if grounded."""
    if not text:
        return "empty_answer"
    used = set(CITATION.findall(text))
    stated = {v.replace(",", "") for v in NUMBER.findall(CITATION.sub("", text))}
    known = {v.replace(",", "") for v in NUMBER.findall(CITATION.sub("", context))}
    if not used:
        return "no_citation"
    if used - citation_ids:
        return "unknown_citation"
    if stated - known:
        return "unknown_number"
    return None


def generate(
    question: str, evidence: list[str], citation_ids: set[str], *, request_id: str
) -> tuple[str | None, float]:
    if not enabled():
        return _fallback(request_id, "missing_model")
    base = host()
    if (urlparse(base).hostname or "") not in LOOPBACK:   # air-gapped: never call another machine
        return _fallback(request_id, "non_local_host", host=base)

    context = "\n".join(evidence)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"question": question, "evidence": evidence})},
    ]
    reason = "no_attempt"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        text, error = _chat(base, messages)
        if error:                                   # Ollama unreachable: retrying won't help
            return _fallback(request_id, error, attempt=attempt)
        reason = check(text, context, citation_ids)
        if reason is None:
            _log("local_generation", request_id, host=base, outbound_network=False, attempts=attempt)
            return text, 0.0
        _log("local_retry", request_id, reason=reason, attempt=attempt)
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": FEEDBACK[reason]}]
    return _fallback(request_id, reason, attempts=MAX_ATTEMPTS)
