"""Shared customer metrics. Every other module imports from here, so the pipeline,
the tests and the API compute the same numbers in the same way."""
from __future__ import annotations

import pandas as pd

REPEAT_WINDOW_DAYS = 90


def default_cutoff(df: pd.DataFrame) -> pd.Timestamp:
    """Last purchase date minus the repeat window, at midnight, so a full 90 days is observable after it."""
    return (df["invoice_date"].max() - pd.Timedelta(days=REPEAT_WINDOW_DAYS)).normalize()


def rfm_table(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """Recency, frequency and monetary value per customer, using ONLY purchases before the cutoff."""
    past = df[df["invoice_date"] < cutoff]
    rfm = past.groupby("customer_id").agg(
        last_purchase=("invoice_date", "max"),
        frequency=("invoice", "nunique"),
        monetary=("amount", "sum"),
    )
    rfm["recency_days"] = (cutoff - rfm["last_purchase"]).dt.days
    return rfm[["recency_days", "frequency", "monetary"]]