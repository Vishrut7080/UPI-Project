
"""All-India UPI volume forecast: log trend plus month-of-year, checked by a rolling-origin backtest.

Market track only: NPCI's national monthly series, joined to nothing else. It extends past trend and
season; it does not explain why volume moves and makes no state, district or category forecast.

Month-of-year effects use the same year/cal_month split as national.py's seasonal index, but are
estimated inside each training window: national.py's index uses a centred 12-month moving average
over the whole series, which would leak future months into the backtest.
"""
from __future__ import annotations

from typing import Self

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, model_validator

from src.upi.schema import Recommendation

HORIZON = 3
N_ORIGINS = 12
MIN_TRAIN_MONTHS = 24
SENSITIVITY_START = "2021-01"
TREND_ANCHOR = 2020 * 12


def caveat_for(n_months: int) -> str:
    return f"One national series of {n_months} months; no state, district or category forecast; not a causal claim."


def shift_month(month: str, k: int) -> str:
    t = int(month[:4]) * 12 + int(month[5:7]) - 1 + k
    return f"{t // 12}-{t % 12 + 1:02d}"


class BacktestRow(BaseModel):
    origin: str
    target: str
    horizon: int
    actual_mn: float
    model_mn: float
    seasonal_naive_mn: float
    last_value_mn: float


class HorizonScore(BaseModel):
    horizon: int
    mape_model: float
    mape_seasonal_naive: float
    mape_last_value: float
    mae_model_mn: float
    mae_seasonal_naive_mn: float
    mae_last_value_mn: float
    beats_baseline: bool

    @model_validator(mode="after")
    def _flag_follows_mapes(self) -> Self:
        if self.beats_baseline != (self.mape_model < min(self.mape_seasonal_naive, self.mape_last_value)):
            raise ValueError("beats_baseline must follow from the MAPEs.")
        return self


class ForecastPoint(BaseModel):
    month: str
    horizon: int
    volume_mn: float
    low_mn: float
    high_mn: float


class VolumeForecastReport(BaseModel):
    fitted: bool
    reason: str = ""
    series_start: str | None = None
    series_end: str | None = None
    n_months: int | None = None
    backtest_window: str | None = None
    backtest: list[BacktestRow] = Field(default_factory=list)
    horizons: list[HorizonScore] = Field(default_factory=list)
    forecast: list[ForecastPoint] = Field(default_factory=list)
    sensitivity_start: str | None = None
    sensitivity_horizons: list[HorizonScore] = Field(default_factory=list)
    sensitivity_forecast: list[ForecastPoint] = Field(default_factory=list)
    beats_baseline: bool | None = None
    caveat: str = "One national series; no state, district or category forecast; not a causal claim."

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if not self.fitted:
            if not self.reason:
                raise ValueError("An unfitted forecast must say why.")
            if self.beats_baseline is not None or self.n_months is not None or self.horizons or self.forecast:
                raise ValueError("An unfitted forecast must not carry any numbers.")
        elif not self.horizons or self.beats_baseline != all(h.beats_baseline for h in self.horizons):
            raise ValueError("beats_baseline must follow from the MAPEs at every horizon.")
        return self


def prepare_series(nat_df: pd.DataFrame) -> pd.DataFrame:
    s = nat_df[["month", "volume_mn"]].sort_values("month").reset_index(drop=True).copy()
    s["month"] = s["month"].astype(str)
    s["year"] = s["month"].str.slice(0, 4).astype(int)        # same split as national.py
    s["cal_month"] = s["month"].str.slice(5, 7).astype(int)
    s["t"] = s["year"] * 12 + s["cal_month"] - 1
    s["volume_mn"] = s["volume_mn"].astype(float)
    return s


def _design(t: np.ndarray, cal_month: np.ndarray) -> np.ndarray:
    t = np.asarray(t, dtype=float)
    m = np.asarray(cal_month)
    cols = [np.ones_like(t), (t - TREND_ANCHOR) / 12.0]
    cols += [(m == k).astype(float) for k in range(2, 13)]
    return np.column_stack(cols)


def forecast_from(s: pd.DataFrame, origin: int, horizon: int = HORIZON) -> np.ndarray:
    """Fit on months 0..origin only, forecast the next `horizon` months."""
    train = s.iloc[: origin + 1]
    coef, *_ = np.linalg.lstsq(_design(train["t"].to_numpy(), train["cal_month"].to_numpy()),
                               np.log(train["volume_mn"].to_numpy()), rcond=None)
    t_new = int(train["t"].iloc[-1]) + np.arange(1, horizon + 1)
    return np.exp(_design(t_new, t_new % 12 + 1) @ coef)


def _problem(s: pd.DataFrame) -> str | None:
    need = MIN_TRAIN_MONTHS + N_ORIGINS + HORIZON - 1
    if len(s) < need:
        return (f"{len(s)} months; need at least {need} ({MIN_TRAIN_MONTHS} to train, then {N_ORIGINS} "
                f"backtest origins {HORIZON} months ahead).")
    if s["volume_mn"].isna().any() or (s["volume_mn"] <= 0).any():
        return "Volume has blanks or non-positive values; they are not filled in."
    if (s["t"].diff().dropna() != 1).any():
        return "Months are not consecutive; gaps are not filled in."
    return None


def _mape(actual: np.ndarray, fc: np.ndarray) -> float:
    return round(float(np.mean(np.abs(actual - fc) / actual)), 4)


def _mae(actual: np.ndarray, fc: np.ndarray) -> float:
    return round(float(np.mean(np.abs(actual - fc))), 2)


def _evaluate(s: pd.DataFrame):
    y = s["volume_mn"].to_numpy()
    months = s["month"].tolist()
    n = len(s)
    origins = list(range(n - HORIZON - N_ORIGINS, n - HORIZON))
    rows: list[BacktestRow] = []
    for o in origins:
        fc = forecast_from(s, o)
        for h in range(1, HORIZON + 1):
            tgt = o + h
            rows.append(BacktestRow(
                origin=months[o], target=months[tgt], horizon=h, actual_mn=round(float(y[tgt]), 2),
                model_mn=round(float(fc[h - 1]), 2), seasonal_naive_mn=round(float(y[tgt - 12]), 2),
                last_value_mn=round(float(y[o]), 2),
            ))
    scores, errors = [], {}
    for h in range(1, HORIZON + 1):
        hr = [r for r in rows if r.horizon == h]
        a = np.array([r.actual_mn for r in hr])
        fm = np.array([r.model_mn for r in hr])
        fs = np.array([r.seasonal_naive_mn for r in hr])
        fl = np.array([r.last_value_mn for r in hr])
        m_model, m_sn, m_lv = _mape(a, fm), _mape(a, fs), _mape(a, fl)
        scores.append(HorizonScore(
            horizon=h, mape_model=m_model, mape_seasonal_naive=m_sn, mape_last_value=m_lv,
            mae_model_mn=_mae(a, fm), mae_seasonal_naive_mn=_mae(a, fs), mae_last_value_mn=_mae(a, fl),
            beats_baseline=m_model < min(m_sn, m_lv),
        ))
        errors[h] = a / fm - 1
    last = n - 1
    fc = forecast_from(s, last)
    points = []
    for h in range(1, HORIZON + 1):
        lo, hi = np.percentile(errors[h], [10, 90])
        points.append(ForecastPoint(
            month=shift_month(months[last], h), horizon=h, volume_mn=round(float(fc[h - 1]), 2),
            low_mn=round(float(fc[h - 1] * (1 + lo)), 2), high_mn=round(float(fc[h - 1] * (1 + hi)), 2),
        ))
    window = f"backtest origins {months[origins[0]]} to {months[origins[-1]]}, targets to {months[-1]}"
    return rows, scores, points, window


def fit_volume_forecast(nat_df: pd.DataFrame) -> VolumeForecastReport:
    s = prepare_series(nat_df)
    problem = _problem(s)
    if problem:
        return VolumeForecastReport(fitted=False, reason=problem)
    rows, scores, points, window = _evaluate(s)
    sens = s[s["month"] >= SENSITIVITY_START].reset_index(drop=True)
    sens_scores, sens_points = [], []
    if _problem(sens) is None:
        _, sens_scores, sens_points, _ = _evaluate(sens)
    return VolumeForecastReport(
        fitted=True, series_start=months_first(s), series_end=str(s["month"].iloc[-1]), n_months=len(s),
        backtest_window=window, backtest=rows, horizons=scores, forecast=points,
        sensitivity_start=SENSITIVITY_START, sensitivity_horizons=sens_scores, sensitivity_forecast=sens_points,
        beats_baseline=all(h.beats_baseline for h in scores), caveat=caveat_for(len(s)),
    )


def months_first(s: pd.DataFrame) -> str:
    return str(s["month"].iloc[0])


def backtest_uses_only_past(nat_df: pd.DataFrame) -> bool:
    """Multiply every month after each origin by 10: that origin's forecast must not change."""
    s = prepare_series(nat_df)
    n = len(s)
    for o in range(max(0, n - HORIZON - N_ORIGINS), n - HORIZON):
        changed = s.copy()
        changed.loc[o + 1:, "volume_mn"] *= 10
        if not np.allclose(forecast_from(s, o), forecast_from(changed, o)):
            return False
    return True


def forecast_recommendation(report: VolumeForecastReport) -> Recommendation:
    k = len(report.horizons)
    model = round(sum(h.mape_model for h in report.horizons) / k, 4)
    sn = round(sum(h.mape_seasonal_naive for h in report.horizons) / k, 4)
    lv = round(sum(h.mape_last_value for h in report.horizons) / k, 4)
    backtest = (f"over {N_ORIGINS} backtest origins it missed by {model:.1%} on average 1 to {HORIZON} months "
                f"ahead, against {sn:.1%} for same month last year and {lv:.1%} for last value carried forward")
    if report.beats_baseline:
        nxt = report.forecast[0]
        finding = (f"A trend-plus-season model forecasts {nxt.month} national UPI volume at "
                   f"{nxt.volume_mn:,.0f} mn; {backtest}.")
        action = ("Plan merchant capacity and festive budgets on the forecast range, not the single number, "
                  "and recheck it each month when NPCI publishes.")
    else:
        finding = (f"A trend-plus-season regression on national UPI volume did not beat simple baselines: "
                   f"{backtest}, so its forecast is not used.")
        action = ("Do not plan on this model's forecast; use the latest NPCI monthly volume as the short-term "
                  "reference and recheck each month.")
    return Recommendation(
        finding=finding, source="npci", track="market", period=report.backtest_window,
        metric="volume_forecast_mape", value=model, unit="ratio", action=action,
        confidence="medium" if report.beats_baseline else "low",
        kpi="monthly_forecast_error_against_npci_actuals",
        caveat=report.caveat,
    )