
"""Monthly cohort retention: of the customers who first bought in month M, what share buy in M+1, M+2, ..."""
from __future__ import annotations

import pandas as pd


def cohort_retention(df: pd.DataFrame, max_months: int = 12) -> pd.DataFrame:
    month = df["invoice_date"].dt.year * 12 + df["invoice_date"].dt.month - 1   # months as integers
    first = month.groupby(df["customer_id"]).transform("min")
    t = pd.DataFrame({"customer_id": df["customer_id"], "cohort": first, "offset": month - first})
    t = t[t["offset"] <= max_months]

    counts = t.groupby(["cohort", "offset"])["customer_id"].nunique().unstack().fillna(0)
    # A cell after the last month in the data was never observed: leave it blank, not 0.
    last = month.max()
    observable = pd.DataFrame({o: counts.index + o <= last for o in counts.columns}, index=counts.index)
    retention = counts.div(counts[0], axis=0).where(observable)

    retention.index = [f"{c // 12}-{c % 12 + 1:02d}" for c in retention.index]
    retention.index.name = "cohort"
    return retention