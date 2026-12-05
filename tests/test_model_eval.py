import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.upi.customer.metrics import REPEAT_WINDOW_DAYS, default_cutoff
from src.upi.customer.model import evaluate_cutoff, fit_repeat_model, recommend_model, run_harness

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "processed" / "uci_clean.parquet"
REPORT = ROOT / "reports" / "model_comparison.json"


def _synthetic(n_customers: int = 300, seed: int = 0) -> pd.DataFrame:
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


def _fake(logistic: float, challenger: float) -> dict:
    return {"evaluated": True, "models": {"logistic_regression": {"auc": logistic},
                                          "hist_gradient_boosting": {"auc": challenger}}}


def test_recommendation_rule():
    assert recommend_model([_fake(0.70, 0.72), _fake(0.70, 0.71)]) == "hist_gradient_boosting"
    assert recommend_model([_fake(0.70, 0.72), _fake(0.70, 0.705)]) == "logistic_regression"
    assert recommend_model([{"evaluated": False}]) is None


def test_cutoff_ignores_data_after_its_own_test_window():
    df = _synthetic()
    t = default_cutoff(df) - pd.Timedelta(days=60)
    later = df.groupby("customer_id").head(1).copy()
    later["invoice"] = "L-" + later["invoice"]
    later["invoice_date"] = t + pd.Timedelta(days=REPEAT_WINDOW_DAYS)
    assert evaluate_cutoff(df, t) == evaluate_cutoff(pd.concat([df, later], ignore_index=True), t)


def test_harness_logistic_matches_single_model():
    df = _synthetic()
    c = evaluate_cutoff(df, default_cutoff(df))
    assert c["models"]["logistic_regression"]["auc"] == fit_repeat_model(df).auc


def test_harness_runs_on_uci_and_follows_its_rule():
    if not CLEAN.exists():
        pytest.skip("uci_clean.parquet not built")
    df = pd.read_parquet(CLEAN)
    result = run_harness(df)
    evaluated = [c for c in result["cutoffs"] if c["evaluated"]]
    assert evaluated
    for c in evaluated:
        test, train = pd.Timestamp(c["test_cutoff"]), pd.Timestamp(c["train_cutoff"])
        assert train + pd.Timedelta(days=REPEAT_WINDOW_DAYS) == test
        assert test + pd.Timedelta(days=REPEAT_WINDOW_DAYS) <= df["invoice_date"].max()
    assert result["recommended_model"] == recommend_model(result["cutoffs"])


def test_saved_report_follows_its_rule():
    if not REPORT.exists():
        pytest.skip("run eval/run_model_eval.py first")
    saved = json.loads(REPORT.read_text(encoding="utf-8"))
    assert saved["recommended_model"] == recommend_model(saved["cutoffs"])