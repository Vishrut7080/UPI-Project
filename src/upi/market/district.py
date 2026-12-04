"""PhonePe district-quarter opportunity scoring and NPCI statewise cross-check."""
from __future__ import annotations

import pandas as pd

from src.upi.metrics_shared import (
    classify_district_opportunity,
    compute_atv,
    compute_growth_ratio,
    compute_tpm,
    compute_upm,
)


def score_districts(
    phonepe_df: pd.DataFrame,
    min_merchants_scale: int = 1000,
) -> tuple[pd.DataFrame, dict]:
    """Compute ATV, TPM, UPM, YoY growth (ratios), and transparent gap flags per district.

    Compares the latest PhonePe quarter against the same quarter one year prior,
    keyed strictly on (state, district).
    """
    df = phonepe_df.copy()
    latest_year, latest_quarter = (
        df.sort_values(["year", "quarter"])[["year", "quarter"]].iloc[-1].tolist()
    )
    prior_year, prior_quarter = int(latest_year) - 1, int(latest_quarter)

    cur = df[(df["year"] == latest_year) & (df["quarter"] == latest_quarter)].copy()
    prev = df[(df["year"] == prior_year) & (df["quarter"] == prior_quarter)].copy()

    merged = cur.merge(
        prev[["state", "district", "txn_count", "txn_value_inr", "registered_merchants"]],
        on=["state", "district"],
        how="left",
        suffixes=("", "_prev_yoy"),
    )

    atvs, tpms, upms = [], [], []
    txn_g, mer_g, val_g = [], [], []
    for row in merged.itertuples(index=False):
        atvs.append(compute_atv(row.txn_value_inr, row.txn_count))
        tpms.append(compute_tpm(row.txn_count, row.registered_merchants))
        upms.append(compute_upm(row.registered_users, row.registered_merchants))
        txn_g.append(compute_growth_ratio(row.txn_count, row.txn_count_prev_yoy))
        mer_g.append(
            compute_growth_ratio(row.registered_merchants, row.registered_merchants_prev_yoy)
        )
        val_g.append(compute_growth_ratio(row.txn_value_inr, row.txn_value_inr_prev_yoy))

    merged["atv_inr"] = atvs
    merged["tpm"] = tpms
    merged["upm"] = upms
    merged["txn_growth_yoy"] = txn_g
    merged["merchant_growth_yoy"] = mer_g
    merged["value_growth_yoy"] = val_g
    merged["growth_spread"] = merged["txn_growth_yoy"] - merged["merchant_growth_yoy"]
    merged["meets_scale_filter"] = (
        merged["registered_merchants"].fillna(0) >= min_merchants_scale
    )

    valid_cur = merged[merged["upm"].notna() & merged["tpm"].notna()]
    upm_median = float(valid_cur["upm"].median())
    tpm_median = float(valid_cur["tpm"].median())

    acq_flags, act_flags, opp_flags = [], [], []
    for row in merged.itertuples(index=False):
        acq, act, flag = classify_district_opportunity(
            row.txn_growth_yoy,
            row.merchant_growth_yoy,
            row.upm,
            row.tpm,
            upm_median=upm_median,
            tpm_median=tpm_median,
        )
        acq_flags.append(acq)
        act_flags.append(act)
        opp_flags.append(flag)

    merged["acquisition_gap"] = acq_flags
    merged["activation_gap"] = act_flags
    merged["opportunity_flag"] = opp_flags

    # Rank scaled districts first, then by transaction YoY growth and volume
    merged = merged.sort_values(
        by=["meets_scale_filter", "acquisition_gap", "txn_growth_yoy", "txn_count"],
        ascending=[False, False, False, False],
        na_position="last",
    ).reset_index(drop=True)
    merged["opportunity_rank"] = range(1, len(merged) + 1)

    scaled = merged[merged["meets_scale_filter"]]
    summary = {
        "latest_period": f"{int(latest_year)}-Q{int(latest_quarter)}",
        "prior_yoy_period": f"{prior_year}-Q{prior_quarter}",
        "total_districts_latest": int(len(merged)),
        "scaled_districts": int(len(scaled)),
        "min_merchants_scale": min_merchants_scale,
        "upm_median": round(upm_median, 2),
        "tpm_median": round(tpm_median, 2),
        "median_atv_inr": round(float(merged["atv_inr"].median()), 2),
        "acquisition_gap_count": int(merged["acquisition_gap"].sum()),
        "activation_gap_count": int(merged["activation_gap"].sum()),
        "both_gaps_count": int((merged["opportunity_flag"] == "both").sum()),
        "scaled_acquisition_gap_count": int(scaled["acquisition_gap"].sum()),
        "scaled_activation_gap_count": int(scaled["activation_gap"].sum()),
        "scaled_both_gaps_count": int((scaled["opportunity_flag"] == "both").sum()),
    }
    return merged, summary


def _norm_state(name: str) -> str:
    return (
        str(name)
        .lower()
        .replace("&", "and")
        .replace("-", " ")
        .strip()
    )


def build_statewise_crosscheck(
    district_scores_df: pd.DataFrame,
    npci_statewise_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict]:
    """Compare PhonePe latest-quarter state shares against NPCI Oct 2026 state totals.

    Explicitly tracks NPCI's Unclassified share (where district/state mapping is absent).
    """
    pp_states = (
        district_scores_df.groupby("state", as_index=False)[
            ["txn_count", "txn_value_inr", "registered_merchants"]
        ]
        .sum()
    )
    pp_tot_txn = float(pp_states["txn_count"].sum())
    pp_tot_val = float(pp_states["txn_value_inr"].sum())
    pp_states["phonepe_txn_share"] = pp_states["txn_count"] / pp_tot_txn
    pp_states["phonepe_val_share"] = pp_states["txn_value_inr"] / pp_tot_val
    pp_states["state_key"] = pp_states["state"].map(_norm_state)

    sw_states = npci_statewise_df[npci_statewise_df["row_type"] == "state_total"].copy()
    sw_states["state_key"] = sw_states["state_ut"].map(_norm_state)
    sw_states["npci_vol_share_total"] = sw_states["volume_share_pct"] / 100.0
    sw_states["npci_val_share_total"] = sw_states["value_share_pct"] / 100.0

    unclassified = npci_statewise_df[npci_statewise_df["row_type"] == "unclassified"]
    unclassified_vol_share = (
        float(unclassified["volume_share_pct"].iloc[0]) / 100.0
        if not unclassified.empty
        else 0.0
    )

    joined = pp_states.merge(
        sw_states[
            [
                "state_key",
                "state_ut",
                "volume_mn",
                "value_cr",
                "npci_vol_share_total",
                "npci_val_share_total",
            ]
        ],
        on="state_key",
        how="outer",
    )
    joined = joined.sort_values("phonepe_txn_share", ascending=False).reset_index(drop=True)

    matched = joined.dropna(subset=["phonepe_txn_share", "npci_vol_share_total"])
    corr = float(matched["phonepe_txn_share"].corr(matched["npci_vol_share_total"]))
    summary = {
        "matched_states": int(len(matched)),
        "npci_unclassified_volume_share": round(unclassified_vol_share, 4),
        "state_share_pearson_r": round(corr, 4),
    }
    return joined, summary
