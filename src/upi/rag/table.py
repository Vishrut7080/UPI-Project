"""The merged recommendation table and exact lookup. Every number the explainer states comes from here."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from src.upi.customer.pipeline import run_customer_pipeline, repeat_model_row
from src.upi.market.pipeline import market_recommendations
from src.upi.schema import Recommendation, RecommendationTable

ROOT = Path(__file__).resolve().parents[3]
UCI_CLEAN = ROOT / "data" / "processed" / "uci_clean.parquet"


def build_table(customer_df: pd.DataFrame | None = None) -> RecommendationTable:
    """Market rows + customer rows. The tracks meet only here, as finished summary rows."""
    if customer_df is None and UCI_CLEAN.exists():
        customer_df = pd.read_parquet(UCI_CLEAN)
    rows = market_recommendations()
    if customer_df is not None:
        rows += run_customer_pipeline(customer_df)
        model_row = repeat_model_row(customer_df)
        if model_row is not None:
            rows.append(model_row)
    return RecommendationTable(rows=rows)   # validates 1 to 12 rows


@lru_cache(maxsize=1)
def default_table() -> RecommendationTable:
    """Built once per process: both pipelines take a few seconds."""
    return build_table()


def lookup(metric: str, table: RecommendationTable) -> Recommendation | None:
    """Exact lookup by metric name. Returns None rather than guessing."""
    for row in table.rows:
        if row.metric == metric:
            return row
    return None


def format_value(row: Recommendation) -> str:
    if row.value is None:
        return "not available"
    if row.unit == "ratio":
        return f"{row.value:.1%}"
    if row.unit in ("INR", "GBP"):
        return f"{row.unit} {row.value:,.2f}"
    if row.unit == "multiple":
        return f"{row.value:.2f}x"
    return f"{row.value:,.0f}"
