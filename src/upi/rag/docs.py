"""The documents the explainer searches. Each has a stable id, which is its citation."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from src.upi.schema import RecommendationTable

ROOT = Path(__file__).resolve().parents[3]
SOURCES_MD = ROOT / "data" / "SOURCES.md"


@dataclass(frozen=True)
class Doc:
    id: str
    text: str
    metric: str | None = None   # set for recommendation rows, so numbers are looked up, not copied


DEFINITIONS = {
    "rfm": "RFM scores each customer on Recency (days since last purchase), Frequency (number of invoices) "
           "and Monetary value (total spend), using only purchases before the cutoff date.",
    "segments": "Customer segments: Champions buy recently and often; Loyal buy often; At risk used to buy often "
                "but have gone quiet; New bought recently but rarely; Lost are everyone else.",
    "repeat_rate": "The 90-day repeat rate is the share of customers in a segment who bought again in the 90 days "
                   "after the cutoff. It validates the segments without leaking future data into them.",
    "cohort_retention": "Cohort retention groups customers by the month of their first purchase and measures what "
                        "share buy again one, two or more months later.",
    "lift": "Lift is how many times more often two products appear on the same invoice than chance would predict. "
            "Support is the share of all invoices that contain both products.",
    "acquisition_gap": "An acquisition gap is a district where transaction growth outpaces growth in registered "
                       "merchants: demand is rising faster than merchant sign-ups.",
    "activation_gap": "An activation gap is a district with many registered users per merchant (UPM) but few "
                      "transactions per merchant (TPM): merchants are signed up but not being used.",
    "p2m": "P2M means person-to-merchant UPI payments; P2P means person-to-person transfers.",
    "mcc": "An MCC (merchant category code) classifies the type of merchant, such as groceries or restaurants. "
           "NPCI publishes MCC volumes for all of India only.",
    "ticket_size": "Average ticket size is total UPI value divided by the number of UPI transactions.",
}

EXTRA_LIMITS = [
    "No customer-level Indian UPI data is public, so the customer track proves the method, not Indian behaviour.",
    "No margins, competitor share or causal ROI: repeat rates show who returns, not what a campaign caused.",
    "NPCI categories are all-India only: category growth cannot be claimed inside a district.",
]

# Plain-language phrasings for each row. The rows are written in analyst language
# ("bought", "repeat rate", "lift"), so questions in everyday words missed them.
ALIASES = {
    "repeat_rate_90d_champions": "Which customers are likely to buy again, come back or return.",
    "top_pair_lift": "Products bought together, bundles, cross-sell.",
    "users_per_merchant_upm": "Merchants signed up but not used.",
}

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def row_docs(table: RecommendationTable) -> list[Doc]:
    return [
        Doc(
            id=f"rec:{r.metric}",
            metric=r.metric,
            text=f"{r.finding} Action: {r.action} KPI: {r.kpi.replace('_', ' ')}. "
                 f"Metric: {r.metric.replace('_', ' ')}. Track: {r.track}. Source: {r.source}. "
                 f"Period: {r.period}. Caveat: {r.caveat} {ALIASES.get(r.metric, '')}",
        )
        for r in table.rows
    ]


def sources_docs(path: Path = SOURCES_MD) -> list[Doc]:
    """One doc per dataset row in SOURCES.md, one per caveat bullet."""
    docs, n = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("| ") and not line.startswith("| Dataset"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            docs.append(Doc(id=f"source:{_slug(cells[0])}", text=" | ".join(cells)))
        elif line.startswith("- "):
            n += 1
            docs.append(Doc(id=f"limit:sources-{n}", text=line[2:]))
    return docs


def build_corpus(table: RecommendationTable, sources_path: Path = SOURCES_MD) -> list[Doc]:
    docs = row_docs(table)
    docs += [Doc(id=f"def:{k}", text=v) for k, v in DEFINITIONS.items()]
    docs += sources_docs(sources_path)
    docs += [Doc(id=f"limit:extra-{i}", text=t) for i, t in enumerate(EXTRA_LIMITS, 1)]
    return docs