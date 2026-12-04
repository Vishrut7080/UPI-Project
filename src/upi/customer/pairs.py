"""Product pairs bought on the same invoice, with support and lift."""
from __future__ import annotations

import pandas as pd


def top_pairs(df: pd.DataFrame, top_products: int = 200, n: int = 10) -> pd.DataFrame:
    baskets = df[["invoice", "stock_code"]].drop_duplicates()
    n_invoices = baskets["invoice"].nunique()
    item_count = baskets["stock_code"].value_counts()

    # Only the most common products, so the self-join stays small.
    b = baskets[baskets["stock_code"].isin(item_count.head(top_products).index)]
    pairs = b.merge(b, on="invoice", suffixes=("_a", "_b"))
    pairs = pairs[pairs["stock_code_a"] < pairs["stock_code_b"]]   # each pair once, no self-pairs
    if pairs.empty:
        return pd.DataFrame(columns=["stock_code_a", "stock_code_b", "together", "support", "lift"])

    counts = pairs.groupby(["stock_code_a", "stock_code_b"]).size().rename("together").reset_index()
    counts["support"] = counts["together"] / n_invoices
    p_a = counts["stock_code_a"].map(item_count) / n_invoices
    p_b = counts["stock_code_b"].map(item_count) / n_invoices
    counts["lift"] = counts["support"] / (p_a * p_b)

    names = df.drop_duplicates("stock_code").set_index("stock_code")["description"]
    counts["description_a"] = counts["stock_code_a"].map(names)
    counts["description_b"] = counts["stock_code_b"].map(names)
    return counts.sort_values("together", ascending=False).head(n).reset_index(drop=True)