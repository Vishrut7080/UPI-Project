"""End-to-end Market Track pipeline: exports market_table() and Recommendation rows."""
from __future__ import annotations

import calendar
import json
from pathlib import Path
from typing import Any

import pandas as pd

from src.upi.clean.market import load_and_validate_market
from src.upi.market.categories import analyze_mcc_categories
from src.upi.market.checks import compute_phonepe_qoq_drift, compute_state_subgroups
from src.upi.market.district import build_statewise_crosscheck, score_districts
from src.upi.market.national import analyze_national_benchmark
from src.upi.market.forecast import VolumeForecastReport, fit_volume_forecast, forecast_recommendation
from src.upi.schema import Recommendation

ROOT = Path(__file__).resolve().parents[3]
REPORTS_DIR = ROOT / "reports"


def market_table(data_dir: Path | None = None) -> pd.DataFrame:
    """Shared hand-off: return latest-quarter ranked district opportunity table."""
    datasets = load_and_validate_market(data_dir=data_dir)
    district_df, _ = score_districts(datasets.phonepe)
    return district_df


def _build_recommendations(
    district_df: pd.DataFrame,
    district_summary: dict[str, Any],
    nat_summary: dict[str, Any],
    mcc_df: pd.DataFrame,
    mcc_summary: dict[str, Any],
    sw_summary: dict[str, Any],
    forecast: VolumeForecastReport | None = None,
) -> list[Recommendation]:
    scaled = district_df[district_df["meets_scale_filter"]].copy()

    # 1. Top acquisition-gap district (scaled, positive merchant base growth to avoid boundary artifacts)
    acq_pool = scaled[scaled["acquisition_gap"] & (scaled["merchant_growth_yoy"].fillna(-1) >= 0)]
    if acq_pool.empty:
        acq_pool = scaled[scaled["acquisition_gap"]]
    acq_top = acq_pool.sort_values(
        ["growth_spread", "txn_count"], ascending=[False, False]
    ).iloc[0]
    # 2. Top activation-gap district (scaled, highest UPM among activation_gap)
    act_top = (
        scaled[scaled["activation_gap"]]
        .sort_values(["upm", "registered_users"], ascending=[False, False])
        .iloc[0]
    )
    # 3. Fastest YoY MCC (all-India P2M)
    yoy_mccs = mcc_df.dropna(subset=["volume_yoy_growth"]).sort_values(
        "volume_yoy_growth", ascending=False
    )
    fastest_mcc = yoy_mccs.iloc[0]
    top_mcc = mcc_df.iloc[0]

    peak_month_name = calendar.month_abbr[nat_summary["seasonal_peak_month"]]

    recs = [
        Recommendation(
            finding=(
                f"{int(district_summary['scaled_acquisition_gap_count'])} scaled Indian districts show "
                f"a merchant acquisition gap, led by {acq_top['district'].title()} ({acq_top['state']})"
            ),
            source="phonepe",
            track="market",
            period=f"{district_summary['prior_yoy_period']} to {district_summary['latest_period']}",
            metric="txn_growth_yoy",
            value=round(float(acq_top["txn_growth_yoy"]), 4),
            unit="ratio",
            action=(
                f"Prioritize merchant QR onboarding and field sales in {acq_top['district'].title()} "
                f"and top acquisition-gap districts where transaction demand is outpacing merchant sign-ups."
            ),
            confidence="high",
            kpi="quarterly_new_active_merchants_and_merchant_growth_yoy",
            caveat=(
                "PhonePe Pulse covers one payment app; registered_merchants are cumulative "
                "registrations, not active monthly merchants."
            ),
        ),
        Recommendation(
            finding=(
                f"{int(district_summary['scaled_activation_gap_count'])} scaled districts show an "
                f"activation gap (high users/merchant, low txns/merchant), e.g. "
                f"{act_top['district'].title()} ({act_top['state']})"
            ),
            source="phonepe",
            track="market",
            period=district_summary["latest_period"],
            metric="users_per_merchant_upm",
            value=round(float(act_top["upm"]), 2),
            unit="multiple",
            action=(
                "Shift from new-merchant acquisition to merchant activation (QR standees, "
                "checkout nudges, instant-settlement education) in high-UPM, low-TPM districts."
            ),
            confidence="medium",
            kpi="transactions_per_merchant_tpm_lift",
            caveat=(
                f"TPM/UPM use cumulative PhonePe registrations; NPCI Oct 2026 statewise "
                f"cross-check aligns on state shares (r={sw_summary['state_share_pearson_r']:.2f}) "
                f"but leaves {sw_summary['npci_unclassified_volume_share']*100:.1f}% unclassified."
            ),
        ),
        Recommendation(
            finding=(
                f"National UPI average ticket size compressed from "
                f"INR {nat_summary['start_avg_ticket_inr']:.0f} to "
                f"INR {nat_summary['latest_avg_ticket_inr']:.0f} as everyday micro-payments scaled"
            ),
            source="npci",
            track="market",
            period=nat_summary["national_period"],
            metric="national_avg_ticket_inr",
            value=nat_summary["latest_avg_ticket_inr"],
            unit="INR",
            action=(
                "Design low-friction small-ticket bundles, quick-checkout QR flows, and "
                "sub-INR 650 entry SKUs instead of optimizing only for high-value baskets."
            ),
            confidence="high",
            kpi="share_of_orders_under_inr_750_and_repeat_checkout_rate",
            caveat="National aggregate across all P2P and P2M UPI transactions.",
        ),
        Recommendation(
            finding=(
                f"Merchant payments (P2M) now drive {nat_summary['latest_p2m_volume_share']*100:.1f}% "
                f"of all UPI volume, with seasonal peak volume in {peak_month_name}"
            ),
            source="npci",
            track="market",
            period=nat_summary["p2m_period"],
            metric="p2m_volume_share",
            value=nat_summary["latest_p2m_volume_share"],
            unit="ratio",
            action=(
                f"Concentrate festive inventory and merchant promotional budgets ahead of "
                f"{peak_month_name} (seasonal index {nat_summary['seasonal_peak_index']:.2f}x)."
            ),
            confidence="high",
            kpi="p2m_peak_month_revenue_share_and_campaign_conversion",
            caveat="All-India P2P/P2M split; seasonal index is detrended via centered 12-month MA.",
        ),
        Recommendation(
            finding=(
                f"Groceries & supermarkets (MCC {top_mcc['mcc']}) lead P2M UPI volume at "
                f"{top_mcc['p2m_volume_share']*100:.1f}% share, while MCC {fastest_mcc['mcc']} "
                f"({fastest_mcc['description']}) grew fastest YoY"
            ),
            source="npci",
            track="market",
            period=f"{mcc_summary['prior_yoy_month']} to {mcc_summary['latest_month']}",
            metric="fastest_mcc_volume_yoy_growth",
            value=round(float(fastest_mcc["volume_yoy_growth"]), 4),
            unit="ratio",
            action=(
                "Benchmark merchant category mix against All-India P2M leaders (groceries, "
                "QSR/fast food, restaurants, bakeries, pharmacies) when prioritizing retail verticals."
            ),
            confidence="high",
            kpi="category_wise_monthly_p2m_volume_growth",
            caveat=(
                "NPCI MCC statistics are published at All-India level only and cannot be "
                "disaggregated to individual districts."
            ),
        ),
    ]
    if forecast is not None and forecast.fitted:
        recs.append(forecast_recommendation(forecast))
    return recs


def market_recommendations(data_dir: Path | None = None) -> list[Recommendation]:
    """Return validated market-track Recommendation rows for merging."""
    result = run_market_pipeline(data_dir=data_dir, write_reports=False)
    return result["recommendations"]


def run_market_pipeline(
    data_dir: Path | None = None,
    reports_dir: Path | None = None,
    write_reports: bool = True,
) -> dict[str, Any]:
    """Run cleaning, district scoring, national/MCC analysis, and emit report artifacts."""
    datasets = load_and_validate_market(data_dir=data_dir)
    district_df, district_summary = score_districts(datasets.phonepe)
    sw_df, sw_summary = build_statewise_crosscheck(district_df, datasets.npci_statewise)
    nat_df, seasonal_df, nat_summary = analyze_national_benchmark(
        datasets.npci_national, datasets.npci_p2p_p2m
    )
    forecast = fit_volume_forecast(datasets.npci_national)
    mcc_df, seg_df, mcc_summary = analyze_mcc_categories(
        datasets.npci_mcc, datasets.npci_other_categories
    )
    drift_check = compute_phonepe_qoq_drift(datasets.phonepe)
    subgroup_check = compute_state_subgroups(district_df)
    recommendations = _build_recommendations(
        district_df=district_df,
        district_summary=district_summary,
        nat_summary=nat_summary,
        mcc_df=mcc_df,
        mcc_summary=mcc_summary,
        sw_summary=sw_summary,
        forecast=forecast,
    )

    if write_reports:
        out = reports_dir or REPORTS_DIR
        out.mkdir(parents=True, exist_ok=True)
        district_df.to_csv(out / "district_scores.csv", index=False)
        sw_df.to_csv(out / "statewise_crosscheck.csv", index=False)
        nat_df.to_csv(out / "national_benchmark.csv", index=False)
        seasonal_df.to_csv(out / "national_seasonal_index.csv", index=False)
        mcc_df.to_csv(out / "mcc_growth.csv", index=False)
        seg_df.to_csv(out / "other_categories_growth.csv", index=False)
        (out / "market_data_quality.json").write_text(
            json.dumps(datasets.quality_report, indent=2), encoding="utf-8"
        )
        (out / "market_summary.json").write_text(
            json.dumps(
                {
                    "district_summary": district_summary,
                    "statewise_crosscheck": sw_summary,
                    "national_summary": nat_summary,
                    "mcc_summary": mcc_summary,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (out / "drift_and_subgroups.json").write_text(
            json.dumps(
                {
                    "phonepe_qoq_drift": drift_check,
                    "state_subgroups": subgroup_check,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (out / "market_recommendations.json").write_text(
            json.dumps([r.model_dump() for r in recommendations], indent=2),
            encoding="utf-8",
        )

    return {
        "district_scores": district_df,
        "statewise_crosscheck": sw_df,
        "national_benchmark": nat_df,
        "seasonal_index": seasonal_df,
        "mcc_growth": mcc_df,
        "other_categories_growth": seg_df,
        "quality_report": datasets.quality_report,
        "district_summary": district_summary,
        "statewise_summary": sw_summary,
        "national_summary": nat_summary,
        "mcc_summary": mcc_summary,
        "drift_check": drift_check,
        "subgroup_check": subgroup_check,
        "recommendations": recommendations,
        "volume_forecast": forecast
    }


if __name__ == "__main__":
    res = run_market_pipeline(write_reports=True)
    print("=== Market Pipeline Complete ===")
    print("Quality rejected rows:", res["quality_report"]["total_rejected_rows"])
    print("District summary:", json.dumps(res["district_summary"], indent=2))
    print("National summary:", json.dumps(res["national_summary"], indent=2))
    print("MCC summary:", json.dumps(res["mcc_summary"], indent=2))
    print("Statewise crosscheck:", json.dumps(res["statewise_summary"], indent=2))
    print(f"Generated {len(res['recommendations'])} market Recommendation rows.")
