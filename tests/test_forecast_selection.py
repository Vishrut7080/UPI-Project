"""The forecast approach is chosen on earlier months, then tested on later ones; every candidate is past-only."""
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from src.upi.clean.market import load_and_validate_market
from src.upi.market.forecast import (
    CANDIDATES, HORIZON, VolumeForecastReport, backtest_origins, backtest_uses_only_past, fit_volume_forecast,
    forecast_from, prepare_series, selection_origins,
)


@pytest.fixture(scope="module")
def national():
    return load_and_validate_market().npci_national


@pytest.mark.parametrize("approach", list(CANDIDATES))
def test_every_candidate_sees_only_months_up_to_its_origin(national, approach):
    s = prepare_series(national)
    origin = len(s) - 10
    changed = s.copy()
    changed.loc[origin + 1:, "volume_mn"] *= 10
    np.testing.assert_allclose(forecast_from(s, origin, approach=approach),
                               forecast_from(changed, origin, approach=approach))


def test_leak_check_covers_every_candidate(national):
    assert backtest_uses_only_past(national)


def test_selection_targets_end_before_the_test_window():
    n = 78
    val, test = selection_origins(n), backtest_origins(n)
    assert len(val) == len(test) == 12
    assert max(val) + HORIZON <= min(test)            # no validation target is a test target


def test_chosen_approach_has_the_lowest_validation_mape(national):
    report = fit_volume_forecast(national)
    sel = report.approach_selection
    assert set(sel.validation_mape) == set(sel.test_mape) == set(CANDIDATES)
    assert report.approach == sel.chosen == min(sel.validation_mape, key=sel.validation_mape.get)


def test_a_report_cannot_claim_an_approach_its_selection_did_not_choose(national):
    data = fit_volume_forecast(national).model_dump()
    other = next(m for m in CANDIDATES if m != data["approach"])
    with pytest.raises(ValidationError):
        VolumeForecastReport.model_validate({**data, "approach": other})
    with pytest.raises(ValidationError):
        VolumeForecastReport.model_validate({**data, "approach_selection": {**data["approach_selection"], "chosen": other}})


def test_each_forecast_range_contains_its_point(national):
    for p in fit_volume_forecast(national).forecast:
        assert p.low_mn <= p.volume_mn <= p.high_mn


def test_one_trend_overshoots_when_growth_slows():
    # 48 months of slowing growth with a fixed seasonal pattern: one trend over all months overshoots,
    # recent seasonal growth does not.
    months = pd.period_range("2020-01", periods=48, freq="M").astype(str)
    t = np.arange(48)
    season = 0.05 * np.sin(2 * np.pi * t / 12)
    s = prepare_series(pd.DataFrame({"month": months, "volume_mn": np.exp(3 * np.log1p(t / 6) + season)}))
    actual = s["volume_mn"].to_numpy()[-3:]
    err = {m: np.mean(np.abs(forecast_from(s, 44, approach=m) - actual) / actual)
           for m in ("trend_season", "seasonal_growth_1y")}
    assert forecast_from(s, 44, approach="trend_season")[0] > actual[0]
    assert err["seasonal_growth_1y"] < err["trend_season"]


def test_walk_forward_runs_are_ordered_and_each_picks_its_own_winner(national):
    from src.upi.market.forecast import WALK_FORWARD_RUNS, select_approach

    report = fit_volume_forecast(national)
    runs = report.walk_forward
    assert len(runs) == WALK_FORWARD_RUNS
    assert [r.as_of for r in runs] == sorted(r.as_of for r in runs)
    assert runs[-1].as_of == report.series_end and runs[-1].chosen == report.approach
    s = prepare_series(national)
    first = s.iloc[: len(s) - (WALK_FORWARD_RUNS - 1)].reset_index(drop=True)
    assert runs[0].chosen == select_approach(first).chosen


def test_holt_parameters_come_from_training_months_only(national):
    s = prepare_series(national)
    origin = len(s) - 8
    changed = s.copy()
    changed.loc[origin + 1:, "volume_mn"] *= 0.1
    for approach in ("holt_damped", "ar_growth", "seasonal_growth_3y"):
        np.testing.assert_allclose(forecast_from(s, origin, approach=approach),
                                   forecast_from(changed, origin, approach=approach))
