"""answer(question): refuse, or retrieve, look up exact numbers and cite every line.

Each step logs one JSON line with the caller's request_id, so the API's X-Request-ID
links the HTTP response to the retrieval, lookup and citation events.
"""
from __future__ import annotations

import json
import logging
import os
import re
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel

from src.upi.rag import local
from src.upi.rag.docs import Doc, build_corpus
from src.upi.rag.gemini import CITATION, generate
from src.upi.rag.guard import MAX_CONTEXT_TOKENS, MAX_DOCS, MIN_RETRIEVAL_SCORE, estimate_tokens, pre_check
from src.upi.rag.retrieve import Retriever
from src.upi.rag.table import default_table, format_value, lookup
from src.upi.schema import Recommendation, RecommendationTable

logger = logging.getLogger("upi.rag")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)
logger.propagate = False


def _log(event: str, request_id: str, **fields: Any) -> None:
    logger.info(json.dumps({"event": event, "request_id": request_id, **fields}, default=str))


class Citation(BaseModel):
    id: str
    source: str
    excerpt: str
    score: float


class Answer(BaseModel):
    question: str
    text: str
    citations: list[Citation] = []
    looked_up_numbers: dict[str, dict[str, Any]] = {}
    refused: bool = False
    reason: str = ""
    mode: Literal["template", "llm", "local"] = "template"
    caveats_enforced: list[str] = []
    context_tokens: int = 0
    cost_usd: float = 0.0


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower().rstrip(".")


def enforce_caveats(text: str, caveats: dict[str, str]) -> tuple[str, list[str]]:
    """Append the caveat of every cited row whose caveat the answer does not already contain.

    Returns the answer and the ids whose caveat was appended. Caveats come from the table, so
    the appended text adds no number or citation that was not already in the evidence.
    """
    cited = set(CITATION.findall(text))
    body = _normalize(text)
    missing = [rid for rid, caveat in caveats.items() if rid in cited and _normalize(caveat) not in body]
    for rid in missing:
        text = f"{text.rstrip()} Caveat: {caveats[rid]} [{rid}]"
    return text, missing


class Explainer:
    def __init__(self, table: RecommendationTable):
        self.table = table
        self.retriever = Retriever(build_corpus(table))

    def answer(
        self, question: str, k: int = MAX_DOCS, request_id: str = "-", *,
        hosted: bool = False, engine: str = "auto", repair: bool = False,
    ) -> Answer:
        reason = pre_check(question)
        if reason:
            _log("rag_refused", request_id, reason=reason)
            return self._refuse(question, reason)

        hits = self.retriever.search(question, k=k)
        kept = [(d, s) for d, s in hits if s >= MIN_RETRIEVAL_SCORE]   # every hit must clear the floor, not just the top one
        _log("rag_retrieval", request_id,
             row_ids=[d.id for d, _ in hits], scores=[round(s, 3) for _, s in hits],
             kept_ids=[d.id for d, _ in kept])
        hits = kept
        if not hits:
            reason = "nothing in the project's findings, definitions or sources matches it"
            _log("rag_refused", request_id, reason=reason)
            return self._refuse(question, reason)

        parts, citations, numbers, caveats, used = [], [], {}, {}, 0
        for doc, score in hits:
            text, row = self._render(doc)
            tokens = estimate_tokens(text)
            if used + tokens > MAX_CONTEXT_TOKENS:
                break
            if row is not None:   # the number comes from the table, never from text
                numbers[doc.id] = {"metric": row.metric, "value": row.value, "unit": row.unit, "period": row.period}
                _log("rag_lookup", request_id, row_id=doc.id, **numbers[doc.id])
                if row.caveat:
                    caveats[doc.id] = row.caveat
            parts.append(f"{text} [{doc.id}]")
            citations.append(Citation(id=doc.id, source=self._source(doc, row), excerpt=text[:240],
                                      score=round(score, 3)))
            used += tokens
        if not parts:
            return self._refuse(question, "the answer would exceed the per-request cost cap")

        ids = {c.id for c in citations}
        has_key = bool(os.getenv("GEMINI_API_KEY", "").strip())
        use_cloud = hosted and (engine == "cloud" or (engine == "auto" and has_key))
        use_local = hosted and (engine == "local" or (engine == "auto" and not has_key and local.enabled()))
        generated, cost, mode = None, 0.0, "template"
        if use_cloud:
            generated, cost = generate(question, parts, ids, request_id=request_id, repair=repair)
            mode = "llm" if generated else "template"
        elif use_local:
            generated, cost = local.generate(question, parts, ids, request_id=request_id)
            mode = "local" if generated else "template"
        enforced: list[str] = []
        if generated:   # a model may drop a caveat: show every cited row's caveat, whatever the model wrote
            generated, enforced = enforce_caveats(generated, caveats)
            if enforced:
                _log("caveat_enforced", request_id, row_ids=enforced, mode=mode)
        _log("rag_citations", request_id, citation_ids=[c.id for c in citations],
             context_tokens=used, cost_usd=cost, mode=mode)
        return Answer(question=question, text=generated or "\n".join(parts), citations=citations,
                      looked_up_numbers=numbers, context_tokens=used, mode=mode, cost_usd=cost,
                      caveats_enforced=enforced)

    def _render(self, doc: Doc) -> tuple[str, Recommendation | None]:
        if doc.metric is None:
            return doc.text, None
        row = lookup(doc.metric, self.table)
        text = (f"{row.finding} {row.metric} = {format_value(row)} ({row.period}, source: {row.source}). "
                f"Recommended action: {row.action}")
        return text + (f" Caveat: {row.caveat}" if row.caveat else ""), row

    @staticmethod
    def _source(doc: Doc, row: Recommendation | None) -> str:
        if row is not None:
            return row.source                      # phonepe / npci / uci
        if doc.id.startswith("def:"):
            return "definitions"
        if doc.id.startswith(("source:", "limit:sources-")):
            return "data/SOURCES.md"
        return "limitations"

    @staticmethod
    def _refuse(question: str, reason: str) -> Answer:
        return Answer(question=question, text=f"I can't answer that: {reason}.", refused=True, reason=reason)


@lru_cache(maxsize=1)
def default_explainer() -> Explainer:
    return Explainer(default_table())


def answer(
    question: str, *, request_id: str = "-", engine: str = "auto", explainer: Explainer | None = None,
) -> dict[str, Any]:
    """Contract agreed with Garima for src/upi/api/app.py: a plain dict.

    `explainer` is the one built from a merchant's upload (kept on the app's state); without it, the default
    explainer answers from the published table, exactly as before.
    """
    result = (explainer or default_explainer()).answer(
        question, request_id=request_id, hosted=True, engine=engine, repair=True,
    )
    return {
        "answer": result.text,
        "citations": [{"id": c.id, "source": c.source, "excerpt": c.excerpt} for c in result.citations],
        "looked_up_numbers": result.looked_up_numbers,
        "refused": result.refused,
        "cost_usd": result.cost_usd,
        "mode": result.mode,
        "context_tokens": result.context_tokens,
    }
