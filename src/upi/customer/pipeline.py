"""Customer track: turn a cleaned transactions table into recommendation rows."""
from __future__ import annotations

from typing import Literal

import pandas as pd

from src.upi.customer.model import fit_repeat_model
from src.upi.customer.cohorts import cohort_retention
from src.upi.customer.metrics import REPEAT_WINDOW_DAYS, default_cutoff, rfm_table
from src.upi.customer.pairs import top_pairs
from src.upi.customer.repeat import repeat_by_segment
from src.upi.customer.segments import assign_segments
from src.upi.schema import Recommendation

UCI_CAVEAT = "UK online retailer, 2009-2011: shows the method, not Indian UPI customer behaviour."


def run_customer_pipeline(
    df: pd.DataFrame,
    source: Literal["uci", "merchant_upload"] = "uci",
    currency: Literal["INR", "GBP"] = "GBP",
) -> list[Recommendation]:
    """df must already be cleaned by clean_transactions()."""
    cutoff = default_cutoff(df)
    window_end = cutoff + pd.Timedelta(days=REPEAT_WINDOW_DAYS)
    segments = assign_segments(rfm_table(df, cutoff))
    summary = repeat_by_segment(df, segments, cutoff)
    retention = cohort_retention(df)
    pairs = top_pairs(df, n=1)

    full_period = f"{df['invoice_date'].min():%Y-%m} to {df['invoice_date'].max():%Y-%m}"
    repeat_period = f"RFM before {cutoff:%Y-%m-%d}; repeat {cutoff:%Y-%m-%d} to {window_end:%Y-%m-%d}"
    common = {"source": source, "track": "customer", "caveat": UCI_CAVEAT if source == "uci" else ""}
    rows: list[Recommendation] = []

    if {"Champions", "Lost"} <= set(summary.index):
        champ = float(summary.loc["Champions", "repeat_rate"])
        lost = float(summary.loc["Lost", "repeat_rate"])
        rows.append(Recommendation(
            **common,
            finding=f"Champions bought again within 90 days at {champ:.0%}, against {lost:.0%} for Lost customers.",
            period=repeat_period, metric="repeat_rate_90d_champions", value=round(champ, 4), unit="ratio",
            action="Focus retention offers on Champions and Loyal customers; do not spend discounts on Lost ones.",
            confidence="high" if champ - lost >= 0.2 else "medium",
            kpi="90-day repeat rate by segment",
        ))
        share = float(summary.loc["Champions", "revenue_share"])
        rows.append(Recommendation(
            **common,
            finding=f"Champions are {summary.loc['Champions', 'customers']} customers who bring {share:.0%} of revenue.",
            period=f"before {cutoff:%Y-%m-%d}", metric="revenue_share_champions", value=round(share, 4), unit="ratio",
            action="Protect top customers with early access or loyalty perks rather than blanket discounts.",
            confidence="high", kpi="Champions' share of revenue each quarter",
        ))

    if "At risk" in summary.index:
        at_risk = float(summary.loc["At risk", "revenue"])
        rows.append(Recommendation(
            **common,
            finding=f"{summary.loc['At risk', 'customers']} At-risk customers used to buy often but have gone quiet; "
                    f"they spent {at_risk:,.0f} {currency} before the cutoff.",
            period=f"before {cutoff:%Y-%m-%d}", metric="at_risk_revenue", value=round(at_risk, 2), unit=currency,
            action="Send a win-back message to At-risk customers.",
            confidence="medium", kpi="At-risk repeat rate in the next 90 days",
        ))

    if 1 in retention.columns and pd.notna(retention[1].mean()):
        m1 = float(retention[1].mean())
        rows.append(Recommendation(
            **common,
            finding=f"On average only {m1:.0%} of new customers buy again in the month after their first purchase.",
            period=full_period, metric="month1_retention", value=round(m1, 4), unit="ratio",
            action="Nudge a second purchase within 30 days of the first.",
            confidence="medium", kpi="Month-1 retention of new cohorts",
        ))

    # Only pairs bought together more often than chance (lift above 1) are worth bundling; at or below 1 the
    # "bundle this pair" action would have nothing behind it.
    pairs = pairs[pairs["lift"] > 1]
    if not pairs.empty:
        p = pairs.iloc[0]
        rows.append(Recommendation(
            **common,
            finding=f"'{p['description_a']}' and '{p['description_b']}' appear together on {p['together']} invoices, "
                    f"{p['lift']:.1f}x more often than chance.",
            period=full_period, metric="top_pair_lift", value=round(float(p["lift"]), 2), unit="multiple",
            action="Bundle or cross-sell this pair at checkout.",
            confidence="medium", kpi="Attach rate of the second item",
        ))

    return rows

def repeat_model_row(df: pd.DataFrame, source: Literal["uci", "merchant_upload"] = "uci") -> Recommendation | None:
    """One row for the repeat-purchase model, or None if it cannot be fitted. Kept out of
    run_customer_pipeline so that function still returns its five rows."""
    report = fit_repeat_model(df)
    if not report.fitted:
        return None
    best = max(report.baseline_auc_champions, report.baseline_auc_recency)
    return Recommendation(
        finding=(f"On a later 90-day period it never saw, a logistic-regression model ranked customers by chance "
                 f"of buying again with AUC {report.auc:.2f}, against {best:.2f} for the best simple baseline; "
                 f"{report.precision_top10:.0%} of its top 10% bought again."),
        source=source, track="customer",
        period=(f"labels {report.cutoff_train} to {report.cutoff_test} for training; "
                f"tested on the 90 days from {report.cutoff_test}"),
        metric="repeat_model_auc", value=report.auc, unit="ratio",
        action=("Use the ranking to order a retention contact list; measure any offer against a held-out "
                "group before crediting it with sales."),
        confidence="medium" if report.beats_baseline else "low",
        kpi="AUC on a later period against the Champions and recency baselines",
        caveat=report.caveat,
    )