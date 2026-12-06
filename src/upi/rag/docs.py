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
    "auc": "AUC (area under the ROC curve) is the chance that a randomly chosen customer who bought again "
           "is ranked above one who did not: 0.5 is a coin flip, 1.0 is a perfect ranking.",
    "baseline": "A baseline is a simple rule a model or forecasting approach must beat to earn a claim: for the repeat model, the "
                "Champions rule and recency alone; for the volume forecast, same month last year and last value.",
    "logistic_regression": "Logistic regression turns a few numbers per customer (recency, frequency, spend) "
                           "into a probability between 0 and 1.",
    "mape": "MAPE is the average absolute percentage error: the typical size of a forecast's miss as a share of ",
    "forecast": "The national UPI volume forecast takes NPCI's latest all-India monthly volume and grows it by "
                "each calendar month's growth a year earlier, 1 to 3 months ahead, with a range from past "
                "backtest errors. It was chosen among 8 forecasting approaches on earlier months, then tested on later ones.",
}

EXTRA_LIMITS = [
    "No customer-level Indian UPI data is public, so the customer track proves the method, not Indian behaviour.",
    "No margins, competitor share or causal ROI: repeat rates show who returns, not what a campaign caused.",
    "NPCI categories are all-India only: category growth cannot be claimed inside a district.",
    "The repeat-purchase model ranks customers; it shows no campaign effect. The volume forecast extends "
    "recent growth and season; it cannot explain why volume moves.",
]

# Plain-language phrasings for each row. The rows are written in analyst language
# ("bought", "repeat rate", "lift"), so questions in everyday words missed them.
ALIASES = {
    "repeat_rate_90d_champions": "Which customers are likely to buy again, come back or return.",
    "top_pair_lift": "Products bought together, bundles, cross-sell.",
    "users_per_merchant_upm": "Merchants signed up but not used.",
    "repeat_model_auc": "How accurate is the model; model accuracy; how well we predict repeat buyers; prediction score.",
    "volume_forecast_mape": "Will UPI volume keep growing; future UPI volume next month and next three months; forecast.",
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