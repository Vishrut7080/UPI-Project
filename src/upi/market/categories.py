"""NPCI All-India Merchant Category (MCC) and prominent segment growth analysis."""
from __future__ import annotations

import pandas as pd

from src.upi.metrics_shared import compute_growth_ratio


def analyze_mcc_categories(
    mcc_df: pd.DataFrame,
    other_cat_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Rank All-India P2M MCCs by latest volume, value, and YoY growth (ratios).

    All findings strictly apply at All-India level (not district-level).
    """
    latest_month = str(mcc_df["month"].max())
    latest_year = int(latest_month[:4])
    prior_month = f"{latest_year - 1}-{latest_month[5:7]}"

    totals = mcc_df[mcc_df["row_type"] == "total"].set_index("month")
    latest_tot_vol = float(totals.loc[latest_month, "volume_mn"])
    latest_tot_val = float(totals.loc[latest_month, "value_cr"])

    items = mcc_df[mcc_df["row_type"] == "mcc"].copy()
    cur = items[items["month"] == latest_month].copy()
    prev = items[items["month"] == prior_month].copy()

    merged = cur.merge(
        prev[["mcc", "volume_mn", "value_cr", "avg_ticket_inr"]],
        on="mcc",
        how="left",
        suffixes=("", "_prev_yoy"),
    )
    merged["p2m_volume_share"] = merged["volume_mn"] / latest_tot_vol
    merged["p2m_value_share"] = merged["value_cr"] / latest_tot_val
    merged["volume_yoy_growth"] = [
        compute_growth_ratio(r.volume_mn, r.volume_mn_prev_yoy)
        for r in merged.itertuples(index=False)
    ]
    merged["value_yoy_growth"] = [
        compute_growth_ratio(r.value_cr, r.value_cr_prev_yoy)
        for r in merged.itertuples(index=False)
    ]
    merged = merged.sort_values("volume_mn", ascending=False).reset_index(drop=True)
    merged["volume_rank"] = range(1, len(merged) + 1)

    # Prominent segments (Public Transport, Utility, Hospital, Education, Agriculture, Govt)
    seg_df = other_cat_df[other_cat_df["row_type"] == "segment"].copy()
    seg_latest = str(seg_df["month"].max())
    seg_prior = f"{int(seg_latest[:4]) - 1}-{seg_latest[5:7]}"
    seg_cur = seg_df[seg_df["month"] == seg_latest].copy()
    seg_prev = seg_df[seg_df["month"] == seg_prior].copy()
    seg_merged = seg_cur.merge(
        seg_prev[["segment", "volume_mn", "value_cr"]],
        on="segment",
        how="left",
        suffixes=("", "_prev_yoy"),
    )
    seg_merged["volume_yoy_growth"] = [
        compute_growth_ratio(r.volume_mn, r.volume_mn_prev_yoy)
        for r in seg_merged.itertuples(index=False)
    ]
    seg_merged["value_yoy_growth"] = [
        compute_growth_ratio(r.value_cr, r.value_cr_prev_yoy)
        for r in seg_merged.itertuples(index=False)
    ]
    seg_merged = seg_merged.sort_values("volume_mn", ascending=False).reset_index(drop=True)

    top_mcc = merged.iloc[0]
    yoy_valid = merged.dropna(subset=["volume_yoy_growth"])
    fastest_mcc = yoy_valid.sort_values("volume_yoy_growth", ascending=False).iloc[0]

    summary = {
        "latest_month": latest_month,
        "prior_yoy_month": prior_month,
        "total_p2m_volume_mn": round(latest_tot_vol, 2),
        "total_p2m_value_cr": round(latest_tot_val, 2),
        "top_mcc_code": str(top_mcc["mcc"]),
        "top_mcc_desc": str(top_mcc["description"]),
        "top_mcc_volume_mn": round(float(top_mcc["volume_mn"]), 2),
        "top_mcc_volume_share": round(float(top_mcc["p2m_volume_share"]), 4),
        "fastest_yoy_mcc_code": str(fastest_mcc["mcc"]),
        "fastest_yoy_mcc_desc": str(fastest_mcc["description"]),
        "fastest_yoy_mcc_growth": round(float(fastest_mcc["volume_yoy_growth"]), 4),
    }
    return merged, seg_merged, summary
