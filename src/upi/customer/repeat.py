"""Validate the segments: who actually bought again in the 90 days AFTER the cutoff."""
from __future__ import annotations

import pandas as pd

from src.upi.customer.metrics import REPEAT_WINDOW_DAYS
from src.upi.customer.segments import SEGMENT_ORDER


def repeat_by_segment(df: pd.DataFrame, segments: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    window_end = cutoff + pd.Timedelta(days=REPEAT_WINDOW_DAYS)
    future = df[(df["invoice_date"] >= cutoff) & (df["invoice_date"] < window_end)]
    out = segments.copy()
    out["repeated_90d"] = out.index.isin(future["customer_id"].unique())
    summary = out.groupby("segment").agg(
        customers=("repeated_90d", "size"),
        repeat_rate=("repeated_90d", "mean"),
        revenue=("monetary", "sum"),
    )
    summary["revenue_share"] = summary["revenue"] / summary["revenue"].sum()
    return summary.reindex([s for s in SEGMENT_ORDER if s in summary.index])
