"""NPCI national monthly benchmark, seasonal index, and P2P vs P2M analysis."""
from __future__ import annotations

import pandas as pd

from src.upi.metrics_shared import compute_growth_ratio


def analyze_national_benchmark(
    nat_df: pd.DataFrame,
    p2p_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Analyze national UPI volume, value, ticket-size trend, seasonality, and P2P/P2M split."""
    df = nat_df.sort_values("month").copy().reset_index(drop=True)
    df["year"] = df["month"].str.slice(0, 4).astype(int)
    df["cal_month"] = df["month"].str.slice(5, 7).astype(int)

    # YoY growth as ratio
    df["volume_yoy_growth"] = [
        compute_growth_ratio(df.loc[i, "volume_mn"], df.loc[i - 12, "volume_mn"])
        if i >= 12
        else None
        for i in range(len(df))
    ]
    df["value_yoy_growth"] = [
        compute_growth_ratio(df.loc[i, "value_cr"], df.loc[i - 12, "value_cr"])
        if i >= 12
        else None
        for i in range(len(df))
    ]
    df["ticket_yoy_growth"] = [
        compute_growth_ratio(df.loc[i, "avg_ticket_inr"], df.loc[i - 12, "avg_ticket_inr"])
        if i >= 12
        else None
        for i in range(len(df))
    ]

    # Centered 12-month moving average to compute detrended seasonal index per calendar month
    df["vol_ma12"] = df["volume_mn"].rolling(window=12, center=True).mean()
    df["detrended_ratio"] = df["volume_mn"] / df["vol_ma12"]

    seasonal = (
        df.dropna(subset=["detrended_ratio"])
        .groupby("cal_month", as_index=False)["detrended_ratio"]
        .mean()
        .rename(columns={"detrended_ratio": "seasonal_index"})
    )
    # Normalize mean seasonal index across 12 months to 1.0
    mean_idx = float(seasonal["seasonal_index"].mean())
    seasonal["seasonal_index"] = (seasonal["seasonal_index"] / mean_idx).round(4)
    seasonal = seasonal.sort_values("cal_month").reset_index(drop=True)

    p2p = p2p_df.sort_values("month").copy().reset_index(drop=True)
    p2p["p2m_volume_share"] = p2p["p2m_volume_share_pct"] / 100.0
    p2p["p2m_value_share"] = p2p["p2m_value_share_pct"] / 100.0

    first_nat = df.iloc[0]
    last_nat = df.iloc[-1]
    first_p2p = p2p.iloc[0]
    last_p2p = p2p.iloc[-1]

    peak_row = seasonal.sort_values("seasonal_index", ascending=False).iloc[0]
    trough_row = seasonal.sort_values("seasonal_index", ascending=True).iloc[0]

    summary = {
        "national_period": f"{first_nat['month']} to {last_nat['month']}",
        "national_months": int(len(df)),
        "start_avg_ticket_inr": round(float(first_nat["avg_ticket_inr"]), 2),
        "latest_avg_ticket_inr": round(float(last_nat["avg_ticket_inr"]), 2),
        "ticket_change_ratio": round(
            compute_growth_ratio(last_nat["avg_ticket_inr"], first_nat["avg_ticket_inr"]) or 0.0,
            4,
        ),
        "latest_volume_mn": round(float(last_nat["volume_mn"]), 2),
        "latest_value_cr": round(float(last_nat["value_cr"]), 2),
        "latest_volume_yoy_growth": round(float(last_nat["volume_yoy_growth"]), 4),
        "seasonal_peak_month": int(peak_row["cal_month"]),
        "seasonal_peak_index": float(peak_row["seasonal_index"]),
        "seasonal_trough_month": int(trough_row["cal_month"]),
        "seasonal_trough_index": float(trough_row["seasonal_index"]),
        "p2m_period": f"{first_p2p['month']} to {last_p2p['month']}",
        "start_p2m_volume_share": round(float(first_p2p["p2m_volume_share"]), 4),
        "latest_p2m_volume_share": round(float(last_p2p["p2m_volume_share"]), 4),
        "latest_p2m_value_share": round(float(last_p2p["p2m_value_share"]), 4),
        "latest_p2m_avg_ticket_inr": round(float(last_p2p["p2m_avg_ticket_inr"]), 2),
        "latest_p2p_avg_ticket_inr": round(float(last_p2p["p2p_avg_ticket_inr"]), 2),
    }
    return df, seasonal, summary
