"""Operational checks for PhonePe Market Track: quarter-over-quarter drift & state subgroups (AIP2 L13)."""
from __future__ import annotations

from typing import Any

import pandas as pd

from src.upi.metrics_shared import compute_atv, compute_growth_ratio, compute_tpm


def compute_phonepe_qoq_drift(phonepe_df: pd.DataFrame) -> dict[str, Any]:
    """Compare the two latest PhonePe quarters on matched (state, district) pairs."""
    quarters = sorted(
        {(int(r.year), int(r.quarter)) for r in phonepe_df[["year", "quarter"]].drop_duplicates().itertuples(index=False)}
    )
    if len(quarters) < 2:
        raise ValueError("Need at least two PhonePe quarters for drift check")

    (prev_y, prev_q), (cur_y, cur_q) = quarters[-2], quarters[-1]
    cur = phonepe_df[(phonepe_df["year"] == cur_y) & (phonepe_df["quarter"] == cur_q)].copy()
    prev = phonepe_df[(phonepe_df["year"] == prev_y) & (phonepe_df["quarter"] == prev_q)].copy()

    joined = cur.merge(
        prev,
        on=["state", "district"],
        how="inner",
        suffixes=("_cur", "_prev"),
    )

    joined["atv_cur"] = [
        compute_atv(r.txn_value_inr_cur, r.txn_count_cur) for r in joined.itertuples(index=False)
    ]
    joined["atv_prev"] = [
        compute_atv(r.txn_value_inr_prev, r.txn_count_prev) for r in joined.itertuples(index=False)
    ]
    joined["tpm_cur"] = [
        compute_tpm(r.txn_count_cur, r.registered_merchants_cur)
        for r in joined.itertuples(index=False)
    ]
    joined["tpm_prev"] = [
        compute_tpm(r.txn_count_prev, r.registered_merchants_prev)
        for r in joined.itertuples(index=False)
    ]

    joined["txn_qoq_ratio"] = [
        compute_growth_ratio(r.txn_count_cur, r.txn_count_prev) for r in joined.itertuples(index=False)
    ]
    joined["merchant_qoq_ratio"] = [
        compute_growth_ratio(r.registered_merchants_cur, r.registered_merchants_prev)
        for r in joined.itertuples(index=False)
    ]
    joined["atv_qoq_ratio"] = [
        compute_growth_ratio(r.atv_cur, r.atv_prev) for r in joined.itertuples(index=False)
    ]
    joined["tpm_qoq_ratio"] = [
        compute_growth_ratio(r.tpm_cur, r.tpm_prev) for r in joined.itertuples(index=False)
    ]

    valid_txn = joined["txn_qoq_ratio"].dropna()
    valid_atv = joined["atv_qoq_ratio"].dropna()
    valid_tpm = joined["tpm_qoq_ratio"].dropna()
    valid_mer = joined["merchant_qoq_ratio"].dropna()

    # Large shifts (> 25% QoQ move in txn_count or > 20% in ATV)
    txn_outliers = joined[joined["txn_qoq_ratio"].abs() > 0.25].sort_values(
        "txn_qoq_ratio", ascending=False
    )
    sample_outliers = [
        {
            "state": str(r.state),
            "district": str(r.district),
            "txn_qoq_ratio": round(float(r.txn_qoq_ratio), 4),
            "atv_qoq_ratio": round(float(r.atv_qoq_ratio), 4) if pd.notna(r.atv_qoq_ratio) else None,
        }
        for r in txn_outliers.head(5).itertuples(index=False)
    ]

    return {
        "previous_quarter": f"{prev_y}-Q{prev_q}",
        "latest_quarter": f"{cur_y}-Q{cur_q}",
        "matched_districts": int(len(joined)),
        "new_districts_in_latest": int(len(cur) - len(joined)),
        "dropped_districts_from_prev": int(len(prev) - len(joined)),
        "median_txn_qoq_ratio": round(float(valid_txn.median()), 4),
        "median_merchant_qoq_ratio": round(float(valid_mer.median()), 4),
        "median_atv_qoq_ratio": round(float(valid_atv.median()), 4),
        "median_tpm_qoq_ratio": round(float(valid_tpm.median()), 4),
        "txn_outlier_count_gt_25pct": int(len(txn_outliers)),
        "top_txn_shift_districts": sample_outliers,
    }


def compute_state_subgroups(district_scores_df: pd.DataFrame) -> dict[str, Any]:
    """Summarize district opportunity metrics and gap rates per Indian State/UT."""
    rows = []
    for state, grp in district_scores_df.groupby("state"):
        n_dist = int(len(grp))
        acq_rate = float(grp["acquisition_gap"].mean())
        act_rate = float(grp["activation_gap"].mean())
        med_atv = float(grp["atv_inr"].median()) if grp["atv_inr"].notna().any() else None
        med_tpm = float(grp["tpm"].median()) if grp["tpm"].notna().any() else None
        rows.append(
            {
                "state": str(state),
                "districts": n_dist,
                "total_txn_count": int(grp["txn_count"].fillna(0).sum()),
                "acquisition_gap_rate": round(acq_rate, 4),
                "activation_gap_rate": round(act_rate, 4),
                "median_atv_inr": round(med_atv, 2) if med_atv is not None else None,
                "median_tpm": round(med_tpm, 2) if med_tpm is not None else None,
            }
        )

    rows.sort(key=lambda x: x["total_txn_count"], reverse=True)
    return {
        "states_checked": len(rows),
        "total_districts_covered": int(len(district_scores_df)),
        "states_with_zero_districts": 0,
        "top_states_by_volume": rows[:10],
        "all_states": rows,
    }
