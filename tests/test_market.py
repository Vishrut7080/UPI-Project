"""Unit and integration tests for Garima's Job 1 (market cleaning, shared metrics, analysis)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.upi.clean.market import load_and_validate_market  # noqa: E402
from src.upi.market import market_recommendations, market_table, run_market_pipeline  # noqa: E402
from src.upi.metrics_shared import (  # noqa: E402
    classify_district_opportunity,
    compute_atv,
    compute_growth_ratio,
    compute_tpm,
    compute_upm,
)
from src.upi.schema import Recommendation  # noqa: E402


def test_shared_metrics_preserve_none_on_invalid_inputs() -> None:
    assert compute_atv(1000.0, 0) is None
    assert compute_atv(1000.0, None) is None
    assert compute_atv(1000.0, float("nan")) is None
    assert math.isclose(compute_atv(1500.0, 3), 500.0)

    assert compute_tpm(100, 0) is None
    assert math.isclose(compute_tpm(500, 10), 50.0)

    assert compute_upm(100, 0) is None
    assert math.isclose(compute_upm(325, 20), 16.25)

    assert compute_growth_ratio(138, 100) == 0.38
    assert compute_growth_ratio(100, 0) is None
    assert compute_growth_ratio(None, 100) is None


def test_opportunity_classification_rules() -> None:
    acq, act, flag = classify_district_opportunity(0.40, 0.05, 20.0, 500.0, 16.0, 700.0)
    assert (acq, act, flag) == (True, True, "both")

    _, _, flag_acq = classify_district_opportunity(0.30, 0.10, 10.0, 800.0, 16.0, 700.0)
    assert flag_acq == "acquisition_gap"

    _, _, flag_act = classify_district_opportunity(0.05, 0.10, 25.0, 500.0, 16.0, 700.0)
    assert flag_act == "activation_gap"

    _, _, flag_none = classify_district_opportunity(0.05, 0.10, 10.0, 900.0, 16.0, 700.0)
    assert flag_none == "none"


def test_market_cleaning_preserves_blanks_and_district_keys() -> None:
    ds = load_and_validate_market()
    qr = ds.quality_report
    assert qr["total_rejected_rows"] == 0
    assert qr["phonepe_district_quarter"]["preserved_blank_merchant_rows"] == 1885
    assert qr["phonepe_district_quarter"]["preserved_blank_txn_rows"] == 6
    assert qr["phonepe_district_quarter"]["unique_state_district_pairs"] == 790
    assert ds.phonepe["registered_merchants"].isna().sum() == 1885


def test_market_table_and_recommendations_contract() -> None:
    df = market_table()
    assert len(df) == 789
    assert df[["state", "district"]].duplicated().sum() == 0
    # Verify duplicate district names across different states remain distinct
    assert (df["district"] == "bilaspur").sum() == 2
    assert (df["district"] == "hamirpur").sum() == 2
    assert (df["district"] == "pratapgarh").sum() == 2

    recs = market_recommendations()
    assert 4 <= len(recs) <= 7
    for rec in recs:
        assert isinstance(rec, Recommendation)
        assert rec.track == "market"
        assert rec.source in ("phonepe", "npci")
        assert rec.unit != "GBP"


def test_run_market_pipeline_skew_consistency() -> None:
    res = run_market_pipeline(write_reports=False)
    df = res["district_scores"]
    sample = df.iloc[0]
    assert math.isclose(
        sample["atv_inr"],
        compute_atv(sample["txn_value_inr"], sample["txn_count"]),
    )
    assert math.isclose(
        sample["tpm"],
        compute_tpm(sample["txn_count"], sample["registered_merchants"]),
    )
