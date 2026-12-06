import numpy as np
import pytest

from src.upi.clean.market import load_and_validate_market
from src.upi.market import market_recommendations
from src.upi.market.forecast import (
    HORIZON, N_ORIGINS, fit_volume_forecast, forecast_from, prepare_series, shift_month,
)


@pytest.fixture(scope="module")
def national():
    return load_and_validate_market().npci_national


def test_forecast_never_sees_a_future_month(national):
    s = prepare_series(national)
    origin = len(s) - 10
    changed = s.copy()
    changed.loc[origin + 1:, "volume_mn"] *= 10
    np.testing.assert_allclose(forecast_from(s, origin), forecast_from(changed, origin))
    for r in fit_volume_forecast(national).backtest:
        assert r.origin < r.target
        assert shift_month(r.target, -12) <= r.origin


def test_partial_month_excluded(national):
    report = fit_volume_forecast(national)
    assert report.series_end == "2026-11"
    assert [p.month for p in report.forecast] == ["2026-12", "2027-01", "2027-02"]


def test_horizons_have_the_right_length(national):
    report = fit_volume_forecast(national)
    assert [h.horizon for h in report.horizons] == list(range(1, HORIZON + 1))
    assert len(report.forecast) == HORIZON
    assert len(report.backtest) == HORIZON * N_ORIGINS
    assert all(p.low_mn <= p.high_mn for p in report.forecast)


def test_same_input_same_output(national):
    assert fit_volume_forecast(national).model_dump() == fit_volume_forecast(national).model_dump()


def test_beats_baseline_follows_the_mapes(national):
    report = fit_volume_forecast(national)
    expected = all(h.mape_approach < min(h.mape_seasonal_naive, h.mape_last_value) for h in report.horizons)
    assert report.beats_baseline is expected


def test_too_few_months_gives_reason_and_no_numbers(national):
    report = fit_volume_forecast(national.tail(20))
    assert report.fitted is False and report.reason
    assert report.horizons == [] and report.beats_baseline is None


def test_market_rows_include_the_forecast():
    assert "volume_forecast_mape" in [r.metric for r in market_recommendations()]