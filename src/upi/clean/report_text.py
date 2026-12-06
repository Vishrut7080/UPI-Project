"""The cleaning report from clean_transactions, said the way a shop owner would understand it.

Each problem gets one note: how many rows, what was wrong, and how to fix the file next time.
Rows with no problem produce no note, so a clean file gets only the summary line.
"""
from __future__ import annotations

from datetime import date


def _rows(n: int) -> str:
    return f"{n:,} row" + ("" if n == 1 else "s")


def _indian(amount: float) -> str:
    """12345678.5 -> '1,23,45,678.50' (Indian digit grouping)."""
    whole, frac = f"{abs(amount):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    sign = "-" if amount < 0 else ""
    return sign + ",".join(groups + [tail]) + "." + frac


def _day(iso: str) -> str:
    return date.fromisoformat(iso[:10]).strftime("%d %b %Y")


# (report field, what went wrong, how to fix it next time)
PROBLEMS = (
    ("dropped_missing_customer_id_rows", "had no Customer ID, so we could not tell who bought",
     "give every sale a customer number (for example a loyalty number or the last digits of a phone number)."),
    ("dropped_bad_date_rows", "had a date we could not read",
     "write dates as year-month-day, for example 2026-11-14."),
    ("dropped_nonpositive_price_rows", "had a price that was blank, zero or negative",
     "enter the price of one item in rupees, for example 120."),
    ("dropped_nonpositive_quantity_rows", "had a quantity that was blank, zero or negative",
     "enter how many items were sold, for example 2. Record returns as a cancelled invoice instead."),
)


# Every finding the customer pipeline can produce, and why a file might not support it, in plain words.
FINDING_GAPS = (
    ("repeat_rate_90d_champions",
     "No comparison of your best and lapsed customers yet: the file needs both a group who buy often and recently "
     "and a group who stopped. More customers and a longer sales history help."),
    ("revenue_share_champions",
     "No share of revenue from your best customers yet, for the same reason: no clear best-customer group."),
    ("at_risk_revenue",
     "No at-risk group: nobody who used to buy often has gone quiet. That may be good news, or the history is short."),
    ("month1_retention",
     "No first-month return rate: no customer bought again in the month after their first purchase."),
    ("top_pair_lift",
     "No bundle suggestion: no two products are bought together more often than chance."),
)


def missing_finding_notes(produced_metrics: set[str]) -> list[str]:
    """One sentence per finding the file could not support, so a merchant knows why a question has no answer."""
    return [note for metric, note in FINDING_GAPS if metric not in produced_metrics]


def plain_quality_notes(report: dict) -> list[str]:
    """Summary first, then one sentence per kind of row we left out."""
    notes = [
        f"We used {report['clean_sales_rows']:,} of your {report['raw_rows']:,} rows: "
        f"{report['clean_unique_customers']:,} customers, {report['clean_unique_invoices']:,} bills, "
        f"from {_day(report['clean_date_min'])} to {_day(report['clean_date_max'])}, "
        f"worth INR {_indian(report['clean_total_amount'])} in total."
    ]
    for field, problem, fix in PROBLEMS:
        n = int(report.get(field) or 0)
        if n:
            notes.append(f"We ignored {_rows(n)} because they {problem}. Next time, {fix}")
    cancelled = int(report.get("all_cancelled_invoice_rows") or 0)
    if cancelled:
        notes.append(f"{_rows(cancelled).capitalize()} had an invoice number starting with C, which marks a "
                     "cancellation or return, so they are not counted as sales. That is expected; nothing to fix.")
    return notes
