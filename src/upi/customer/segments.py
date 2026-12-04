"""Score customers 1-5 on recency, frequency and monetary value, then name 5 segments."""
from __future__ import annotations

import numpy as np
import pandas as pd

SEGMENT_ORDER = ["Champions", "Loyal", "At risk", "New", "Lost"]


def _score(values: pd.Series, higher_is_better: bool) -> pd.Series:
    """Quintile score 1-5. Ranking first breaks ties, so the 5 groups are equal-sized."""
    ranks = values.rank(method="first")
    labels = [1, 2, 3, 4, 5] if higher_is_better else [5, 4, 3, 2, 1]
    return pd.qcut(ranks, 5, labels=labels).astype(int)


def assign_segments(rfm: pd.DataFrame) -> pd.DataFrame:
    if len(rfm) < 5:
        raise ValueError("Need at least 5 customers before the cutoff to score RFM.")
    out = rfm.copy()
    out["r_score"] = _score(out["recency_days"], higher_is_better=False)  # fewer days = better
    out["f_score"] = _score(out["frequency"], higher_is_better=True)
    out["m_score"] = _score(out["monetary"], higher_is_better=True)
    r, f = out["r_score"], out["f_score"]
    # Checked in order: the first rule that matches wins.
    out["segment"] = np.select(
        [(r >= 4) & (f >= 4), (r <= 2) & (f >= 3), f >= 3, r >= 4],
        ["Champions", "At risk", "Loyal", "New"],
        default="Lost",
    )
    return out
