
from pathlib import Path

import pandas as pd
import pytest

from src.upi.clean.uci import clean_transactions
from src.upi.customer.metrics import default_cutoff, rfm_table
from src.upi.customer.pipeline import run_customer_pipeline
from src.upi.schema import Recommendation

CLEAN = Path(__file__).resolve().parents[1] / "data" / "processed" / "uci_clean.parquet"


def _toy_sales() -> pd.DataFrame:
    """20 customers, 1 to 5 purchases each, 30 days apart."""
    rows = []
    for c in range(1, 21):
        for k in range(c % 5 + 1):
            rows.append({
                "invoice": f"{c}-{k}", "stock_code": f"S{k}", "description": f"item {k}",
                "quantity": 1, "invoice_date": pd.Timestamp("2011-01-01") + pd.Timedelta(days=30 * k + c),
                "price": 10.0, "customer_id": c, "country": "UK",
            })
    df = pd.DataFrame(rows)
    df["amount"] = df["quantity"] * df["price"]
    return df


def test_clean_counts_every_dropped_row():
    raw = pd.DataFrame({
        "Invoice": ["1", "2", "C3", "4"],
        "StockCode": ["A", "B", "A", "B"],
        "Description": ["a", "b", "a", "b"],
        "Quantity": [2, 1, -1, 3],
        "InvoiceDate": ["2011-01-01"] * 4,
        "Price": [1.5, 2.0, 1.5, 0.0],
        "Customer ID": [10, None, 10, 11],
        "Country": ["UK"] * 4,
    })
    clean, returns, report = clean_transactions(raw)
    assert len(clean) == 1
    assert len(returns) == 1
    assert report["dropped_missing_customer_id_rows"] == 1
    assert report["dropped_nonpositive_price_rows"] == 1


def test_rfm_ignores_purchases_after_cutoff():
    """Leakage test: a huge purchase after the cutoff must not change any RFM value."""
    df = _toy_sales()
    cutoff = default_cutoff(df)
    before = rfm_table(df, cutoff)

    late = df.iloc[[0]].copy()
    late["invoice"] = "late"
    late["invoice_date"] = cutoff + pd.Timedelta(days=1)
    late["amount"] = 1_000_000.0
    after = rfm_table(pd.concat([df, late]), cutoff)

    pd.testing.assert_frame_equal(before, after)
    assert (before["recency_days"] > 0).all()


def test_pipeline_rows_match_schema():
    rows = run_customer_pipeline(_toy_sales())
    assert 1 <= len(rows) <= 10
    assert all(isinstance(r, Recommendation) and r.track == "customer" for r in rows)


@pytest.mark.skipif(not CLEAN.exists(), reason="run scripts/prepare_uci.py first")
def test_pipeline_on_uci():
    rows = run_customer_pipeline(pd.read_parquet(CLEAN))
    assert len(rows) == 5
    assert all(r.source == "uci" and r.caveat for r in rows)