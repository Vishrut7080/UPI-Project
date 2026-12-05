from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.upi.customer.metrics import REPEAT_WINDOW_DAYS, default_cutoff
from src.upi.customer.model import build_features, fit_repeat_model, label_window

CLEAN = Path(__file__).resolve().parents[1] / "data" / "processed" / "uci_clean.parquet"


def _synthetic(n_customers: int = 300, seed: int = 0) -> pd.DataFrame:
    """Half the customers buy about every 20 days, half about every 200, over 2 years."""
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2010-01-01")
    rows = []
    for c in range(n_customers):
        gap = 20 if c % 2 == 0 else 200
        days = np.sort(rng.integers(0, 730, max(1, rng.poisson(730 / gap))))
        for k, d in enumerate(days):
            price = float(rng.uniform(5, 50))
            rows.append({
                "invoice": f"{c}-{k}", "stock_code": "S1", "description": "item", "quantity": 1,
                "invoice_date": start + pd.Timedelta(days=int(d)), "price": price,
                "customer_id": c, "country": "UK", "amount": price,
            })
    return pd.DataFrame(rows)


def test_features_ignore_purchases_after_test_cutoff():
    df = _synthetic()
    t2 = default_cutoff(df)
    future = df.groupby("customer_id").head(1).copy()
    future["invoice"] = "F-" + future["invoice"]
    future["invoice_date"] = t2 + pd.Timedelta(days=1)
    pd.testing.assert_frame_equal(build_features(df, t2), build_features(pd.concat([df, future]), t2))


def test_training_labels_end_at_test_cutoff():
    df = _synthetic()
    report = fit_repeat_model(df)
    assert report.fitted
    assert report.cutoff_train + timedelta(days=REPEAT_WINDOW_DAYS) == report.cutoff_test
    t1, t2 = pd.Timestamp(report.cutoff_train), pd.Timestamp(report.cutoff_test)
    late = pd.DataFrame([{**df.iloc[0].to_dict(), "invoice": "late", "customer_id": 999, "invoice_date": t2}])
    with_late = pd.concat([df, late], ignore_index=True)
    assert 999 not in label_window(with_late, t1)   # a test-period purchase never labels a training row
    assert 999 in label_window(with_late, t2)


def test_same_seed_gives_same_numbers():
    df = _synthetic()
    assert fit_repeat_model(df, seed=0).model_dump() == fit_repeat_model(df, seed=0).model_dump()


def test_small_upload_is_refused_with_reason():
    report = fit_repeat_model(_synthetic(n_customers=20))
    assert report.fitted is False
    assert report.reason
    assert report.auc is None and report.beats_baseline is None


def test_baselines_reported_next_to_model():
    report = fit_repeat_model(_synthetic())
    for value in (report.auc, report.baseline_auc_champions, report.baseline_auc_recency):
        assert value is not None and 0.0 <= value <= 1.0
    assert report.auc_ci_low <= report.auc <= report.auc_ci_high
    assert "not Indian customer behaviour" in report.caveat


def test_beats_baseline_follows_the_aucs():
    report = fit_repeat_model(_synthetic())
    expected = report.auc > report.baseline_auc_champions and report.auc > report.baseline_auc_recency
    assert report.beats_baseline is expected


def test_uci_model_runs():
    if not CLEAN.exists():
        pytest.skip("uci_clean.parquet not built")
    report = fit_repeat_model(pd.read_parquet(CLEAN))
    assert report.fitted
    assert str(report.cutoff_test) == "2011-09-10"