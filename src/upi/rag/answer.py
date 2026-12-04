
"""answer(question): refuse, or retrieve, look up exact numbers and cite every sentence."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import BaseModel

from src.upi.rag.docs import Doc, build_corpus
from src.upi.rag.guard import MAX_CONTEXT_TOKENS, MAX_DOCS, MIN_RETRIEVAL_SCORE, estimate_tokens, pre_check
from src.upi.rag.retrieve import Retriever
from src.upi.rag.table import default_table, format_value, lookup
from src.upi.schema import RecommendationTable


class Citation(BaseModel):
    id: str
    score: float


class Answer(BaseModel):
    question: str
    text: str
    citations: list[Citation] = []
    refused: bool = False
    reason: str = ""
    mode: Literal["template", "llm"] = "template"   # "template" = no language model wired up yet
    context_tokens: int = 0
    cost_usd: float = 0.0


class Explainer:
    def __init__(self, table: RecommendationTable):
        self.table = table
        self.retriever = Retriever(build_corpus(table))

    def answer(self, question: str, k: int = MAX_DOCS) -> Answer:
        reason = pre_check(question)
        if reason:
            return self._refuse(question, reason)

        hits = self.retriever.search(question, k=k)
        if not hits or hits[0][1] < MIN_RETRIEVAL_SCORE:
            return self._refuse(question, "nothing in the project's findings, definitions or sources matches it")

        parts, citations, used = [], [], 0
        for doc, score in hits:
            part = self._render(doc)
            tokens = estimate_tokens(part)
            if used + tokens > MAX_CONTEXT_TOKENS:
                break
            parts.append(f"{part} [{doc.id}]")
            citations.append(Citation(id=doc.id, score=round(score, 3)))
            used += tokens
        if not parts:
            return self._refuse(question, "the answer would exceed the per-request cost cap")
        return Answer(question=question, text="\n".join(parts), citations=citations, context_tokens=used)

    def _render(self, doc: Doc) -> str:
        if doc.metric is None:
            return doc.text
        row = lookup(doc.metric, self.table)   # the number comes from the table, never from text
        text = (f"{row.finding} {row.metric} = {format_value(row)} ({row.period}, source: {row.source}). "
                f"Recommended action: {row.action}")
        return text + (f" Caveat: {row.caveat}" if row.caveat else "")

    @staticmethod
    def _refuse(question: str, reason: str) -> Answer:
        return Answer(question=question, text=f"I can't answer that: {reason}.", refused=True, reason=reason)


@lru_cache(maxsize=1)
def default_explainer() -> Explainer:
    return Explainer(default_table())


def answer(question: str) -> Answer:
    return default_explainer().answer(question)
