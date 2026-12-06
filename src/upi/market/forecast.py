
"""All-India UPI volume forecast: an approach chosen on earlier months, checked by a rolling-origin backtest.

Market track only: NPCI's national monthly series, joined to nothing else. It extends recent growth and
season; it does not explain why volume moves and makes no state, district or category forecast.

Eight candidate approaches are scored on 12 validation origins whose targets all fall on or before the first
test origin; the one with the lowest validation MAPE is then scored on the 12 test origins and compared
with the two baselines. Every candidate's validation and test MAPE is published, so the choice can be
checked. The first approach, one log trend plus month-of-year over all months, missed by about 40% because
UPI growth has slowed since 2020; it stays in the candidate list.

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
    approach_mn: float
    seasonal_naive_mn: float
    last_value_mn: float


class HorizonScore(BaseModel):
    horizon: int
    mape_approach: float
    mape_seasonal_naive: float
    mape_last_value: float
    mae_approach_mn: float
    mae_seasonal_naive_mn: float
    mae_last_value_mn: float
    beats_baseline: bool

    @model_validator(mode="after")
    def _flag_follows_mapes(self) -> Self:
        if self.beats_baseline != (self.mape_approach < min(self.mape_seasonal_naive, self.mape_last_value)):
            raise ValueError("beats_baseline must follow from the MAPEs.")
        return self


class ApproachSelection(BaseModel):
    window: str
    chosen: str
    validation_mape: dict[str, float]     # mean MAPE over horizons 1-3, used to choose
    test_mape: dict[str, float]           # the same on the test origins, published for every candidate

    @model_validator(mode="after")
    def _chosen_is_the_validation_winner(self) -> Self:
        if self.chosen != min(self.validation_mape, key=self.validation_mape.__getitem__):
            raise ValueError("The chosen approach must have the lowest validation MAPE.")
        return self


class WalkForwardRun(BaseModel):
    as_of: str                            # the last month the run could see
    chosen: str
    mape_approach: float                     # mean over horizons 1-3 on that run's 12 test origins
    mape_last_value: float
    mape_seasonal_naive: float
    beats_baseline: bool

    @model_validator(mode="after")
    def _flag_follows_mapes(self) -> Self:
        if self.beats_baseline != (self.mape_approach < min(self.mape_last_value, self.mape_seasonal_naive)):
            raise ValueError("A walk-forward run's beats_baseline must follow from its MAPEs.")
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
    approach: str | None = None
    approach_selection: ApproachSelection | None = None
    backtest: list[BacktestRow] = Field(default_factory=list)
    horizons: list[HorizonScore] = Field(default_factory=list)
    forecast: list[ForecastPoint] = Field(default_factory=list)
    sensitivity_start: str | None = None
    sensitivity_approach: str | None = None
    sensitivity_horizons: list[HorizonScore] = Field(default_factory=list)
    sensitivity_forecast: list[ForecastPoint] = Field(default_factory=list)
    walk_forward: list[WalkForwardRun] = Field(default_factory=list)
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
        if self.approach_selection is not None and self.approach != self.approach_selection.chosen:
            raise ValueError("The forecast must use the approach its own selection chose.")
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


def _trend_season(s: pd.DataFrame, origin: int, horizon: int, window: int | None = None) -> np.ndarray:
    """Log trend plus month-of-year, fitted on months up to the origin (the last `window` of them, if set)."""
    train = s.iloc[(0 if window is None else max(0, origin + 1 - window)): origin + 1]
    coef, *_ = np.linalg.lstsq(_design(train["t"].to_numpy(), train["cal_month"].to_numpy()),
                               np.log(train["volume_mn"].to_numpy()), rcond=None)
    t_new = int(train["t"].iloc[-1]) + np.arange(1, horizon + 1)
    return np.exp(_design(t_new, t_new % 12 + 1) @ coef)


def _drift(s: pd.DataFrame, origin: int, horizon: int, months: int = 12) -> np.ndarray:
    """The last value, grown at the average monthly log growth of the last `months` months."""
    ly = np.log(s["volume_mn"].to_numpy()[: origin + 1])
    growth = float(np.mean(np.diff(ly[-(months + 1):])))
    return np.exp(ly[-1] + growth * np.arange(1, horizon + 1))


def _seasonal_growth(s: pd.DataFrame, origin: int, horizon: int, years: int = 1) -> np.ndarray:
    """The last value, grown each month ahead by that calendar month's growth over the last `years` years."""
    ly = np.log(s["volume_mn"].to_numpy()[: origin + 1])
    cal = s["cal_month"].to_numpy()[: origin + 1]
    step, step_month = np.diff(ly), cal[1:]          # step[i]: growth into the month cal[i + 1]
    level, out = ly[-1], []
    for h in range(1, horizon + 1):
        month = (int(cal[-1]) - 1 + h) % 12 + 1
        level += float(np.mean(step[step_month == month][-years:]))
        out.append(level)
    return np.exp(np.array(out))


HOLT_GRID = [(a, b, phi) for a in (0.2, 0.4, 0.6, 0.8) for b in (0.05, 0.1, 0.2) for phi in (0.8, 0.9, 0.98)]


def _holt_path(ly: np.ndarray, alpha: float, beta: float, phi: float) -> tuple[float, float, float]:
    """Run Holt's damped trend over log volume; return the final level, trend and one-step squared error."""
    level, trend, sse = ly[0], ly[1] - ly[0], 0.0
    for y in ly[1:]:
        pred = level + phi * trend
        sse += (y - pred) ** 2
        new_level = alpha * y + (1 - alpha) * pred
        trend = beta * (new_level - level) + (1 - beta) * phi * trend
        level = new_level
    return level, trend, sse


def _holt_damped(s: pd.DataFrame, origin: int, horizon: int) -> np.ndarray:
    """Holt's damped trend on log volume (no season); parameters picked by one-step error on training months."""
    ly = np.log(s["volume_mn"].to_numpy()[: origin + 1])
    alpha, beta, phi = min(HOLT_GRID, key=lambda p: _holt_path(ly, *p)[2])
    level, trend, _ = _holt_path(ly, alpha, beta, phi)
    steps = np.cumsum([phi ** i for i in range(1, horizon + 1)])
    return np.exp(level + steps * trend)


def _ar_growth(s: pd.DataFrame, origin: int, horizon: int, months: int = 36) -> np.ndarray:
    """Monthly log growth regressed on last month's growth and month-of-year, over the last `months` months."""
    ly = np.log(s["volume_mn"].to_numpy()[: origin + 1])
    cal = s["cal_month"].to_numpy()[: origin + 1]
    g = np.diff(ly)[-(months + 1):]                   # growth into each month
    gm = cal[1:][-(months + 1):]

    def row(prev: float, month: int) -> list[float]:
        return [1.0, prev] + [float(month == k) for k in range(2, 13)]

    x = np.array([row(g[i - 1], gm[i]) for i in range(1, len(g))])
    coef, *_ = np.linalg.lstsq(x, g[1:], rcond=None)
    level, prev, out = ly[-1], g[-1], []
    for h in range(1, horizon + 1):
        prev = float(np.array(row(prev, (int(cal[-1]) - 1 + h) % 12 + 1)) @ coef)
        level += prev
        out.append(level)
    return np.exp(np.array(out))


# Candidates in order (a tie goes to the earlier one). Each sees only months up to its origin.
CANDIDATES = {
    "trend_season": ("log trend plus month-of-year, fitted on all months", _trend_season),
    "trend_season_24m": ("log trend plus month-of-year, fitted on the last 24 months",
                         lambda s, o, h: _trend_season(s, o, h, window=24)),
    "drift_12m": ("last value grown at the average monthly growth of the last 12 months", _drift),
    "seasonal_growth_1y": ("last value grown by each calendar month's growth a year earlier", _seasonal_growth),
    "seasonal_growth_2y": ("last value grown by each calendar month's average growth over the last 2 years",
                           lambda s, o, h: _seasonal_growth(s, o, h, years=2)),
    "seasonal_growth_3y": ("last value grown by each calendar month's average growth over the last 3 years",
                           lambda s, o, h: _seasonal_growth(s, o, h, years=3)),
    "holt_damped": ("Holt's damped trend on log volume, no season", _holt_damped),
    "ar_growth": ("monthly growth predicted from last month's growth and month-of-year, last 36 months",
                  _ar_growth),
}


def forecast_from(
    s: pd.DataFrame, origin: int, horizon: int = HORIZON, approach: str = "trend_season",
) -> np.ndarray:
    """Fit on months 0..origin only, forecast the next `horizon` months with one candidate approach."""
    return CANDIDATES[approach][1](s, origin, horizon)


def backtest_origins(n: int) -> list[int]:
    return list(range(n - HORIZON - N_ORIGINS, n - HORIZON))


def selection_origins(n: int) -> list[int]:
    """The 12 origins before the test window whose targets all fall on or before the first test origin."""
    first_test = n - HORIZON - N_ORIGINS
    return list(range(first_test - HORIZON - N_ORIGINS + 1, first_test - HORIZON + 1))


def _mean_mape(s: pd.DataFrame, approach: str, origins: list[int]) -> float:
    y = s["volume_mn"].to_numpy()
    errors = []
    for o in origins:
        fc = forecast_from(s, o, approach=approach)
        errors += [abs(y[o + h] - fc[h - 1]) / y[o + h] for h in range(1, HORIZON + 1)]
    return round(float(np.mean(errors)), 4)


def select_approach(s: pd.DataFrame) -> ApproachSelection:
    """Choose on the validation origins only; report every candidate on the test origins as well."""
    n, months = len(s), s["month"].tolist()
    val, test = selection_origins(n), backtest_origins(n)
    val_mape = {name: _mean_mape(s, name, val) for name in CANDIDATES}
    return ApproachSelection(
        window=f"validation origins {months[val[0]]} to {months[val[-1]]}, targets to {months[val[-1] + HORIZON]}",
        chosen=min(val_mape, key=val_mape.__getitem__),
        validation_mape=val_mape,
        test_mape={name: _mean_mape(s, name, test) for name in CANDIDATES},
    )


def _problem(s: pd.DataFrame) -> str | None:
    need = MIN_TRAIN_MONTHS + 2 * N_ORIGINS + 2 * HORIZON - 1
    if len(s) < need:
        return (f"{len(s)} months; need at least {need} ({MIN_TRAIN_MONTHS} to train, then {N_ORIGINS} "
                f"validation and {N_ORIGINS} test origins, {HORIZON} months ahead).")
    if s["volume_mn"].isna().any() or (s["volume_mn"] <= 0).any():
        return "Volume has blanks or non-positive values; they are not filled in."
    if (s["t"].diff().dropna() != 1).any():
        return "Months are not consecutive; gaps are not filled in."
    return None


def _mape(actual: np.ndarray, fc: np.ndarray) -> float:
    return round(float(np.mean(np.abs(actual - fc) / actual)), 4)


def _mae(actual: np.ndarray, fc: np.ndarray) -> float:
    return round(float(np.mean(np.abs(actual - fc))), 2)


def _evaluate(s: pd.DataFrame, approach: str):
    y = s["volume_mn"].to_numpy()
    months = s["month"].tolist()
    n = len(s)
    origins = backtest_origins(n)
    rows: list[BacktestRow] = []
    for o in origins:
        fc = forecast_from(s, o, approach=approach)
        for h in range(1, HORIZON + 1):
            tgt = o + h
            rows.append(BacktestRow(
                origin=months[o], target=months[tgt], horizon=h, actual_mn=round(float(y[tgt]), 2),
                approach_mn=round(float(fc[h - 1]), 2), seasonal_naive_mn=round(float(y[tgt - 12]), 2),
                last_value_mn=round(float(y[o]), 2),
            ))
    scores, errors = [], {}
    for h in range(1, HORIZON + 1):
        hr = [r for r in rows if r.horizon == h]
        a = np.array([r.actual_mn for r in hr])
        fm = np.array([r.approach_mn for r in hr])
        fs = np.array([r.seasonal_naive_mn for r in hr])
        fl = np.array([r.last_value_mn for r in hr])
        m_approach, m_sn, m_lv = _mape(a, fm), _mape(a, fs), _mape(a, fl)
        scores.append(HorizonScore(
            horizon=h, mape_approach=m_approach, mape_seasonal_naive=m_sn, mape_last_value=m_lv,
            mae_approach_mn=_mae(a, fm), mae_seasonal_naive_mn=_mae(a, fs), mae_last_value_mn=_mae(a, fl),
            beats_baseline=m_approach < min(m_sn, m_lv),
        ))
        errors[h] = a / fm - 1
    last = n - 1
    fc = forecast_from(s, last, approach=approach)
    points = []
    for h in range(1, HORIZON + 1):
        lo, hi = np.percentile(errors[h], [10, 90])
        points.append(ForecastPoint(
            month=shift_month(months[last], h), horizon=h, volume_mn=round(float(fc[h - 1]), 2),
            low_mn=round(float(fc[h - 1] * (1 + lo)), 2), high_mn=round(float(fc[h - 1] * (1 + hi)), 2),
        ))
    window = f"backtest origins {months[origins[0]]} to {months[origins[-1]]}, targets to {months[-1]}"
    return rows, scores, points, window


WALK_FORWARD_RUNS = 6


def walk_forward(s: pd.DataFrame, runs: int = WALK_FORWARD_RUNS) -> list[WalkForwardRun]:
    """Repeat select-then-test as if run in each of the last `runs` months (the series cut k months earlier)."""
    out = []
    for k in range(runs - 1, -1, -1):
        sub = s.iloc[: len(s) - k].reset_index(drop=True)
        if _problem(sub) is not None:
            continue
        chosen = select_approach(sub).chosen
        _, scores, _, _ = _evaluate(sub, chosen)
        err, lv, sn = (round(float(np.mean([getattr(h, f) for h in scores])), 4)
                         for f in ("mape_approach", "mape_last_value", "mape_seasonal_naive"))
        out.append(WalkForwardRun(as_of=str(sub["month"].iloc[-1]), chosen=chosen, mape_approach=err,
                                  mape_last_value=lv, mape_seasonal_naive=sn,
                                  beats_baseline=err < min(lv, sn)))
    return out


def fit_volume_forecast(nat_df: pd.DataFrame) -> VolumeForecastReport:
    s = prepare_series(nat_df)
    problem = _problem(s)
    if problem:
        return VolumeForecastReport(fitted=False, reason=problem)
    selection = select_approach(s)
    rows, scores, points, window = _evaluate(s, selection.chosen)
    sens = s[s["month"] >= SENSITIVITY_START].reset_index(drop=True)
    sens_approach, sens_scores, sens_points = None, [], []
    if _problem(sens) is None:
        sens_approach = select_approach(sens).chosen
        _, sens_scores, sens_points, _ = _evaluate(sens, sens_approach)
    return VolumeForecastReport(
        fitted=True, series_start=months_first(s), series_end=str(s["month"].iloc[-1]), n_months=len(s),
        backtest_window=window, approach=selection.chosen, approach_selection=selection,
        backtest=rows, horizons=scores, forecast=points,
        sensitivity_start=SENSITIVITY_START, sensitivity_approach=sens_approach,
        sensitivity_horizons=sens_scores, sensitivity_forecast=sens_points, walk_forward=walk_forward(s),
        beats_baseline=all(h.beats_baseline for h in scores), caveat=caveat_for(len(s)),
    )


def months_first(s: pd.DataFrame) -> str:
    return str(s["month"].iloc[0])


def backtest_uses_only_past(nat_df: pd.DataFrame) -> bool:
    """Multiply every month after each origin by 10: no candidate's forecast from that origin may change."""
    s = prepare_series(nat_df)
    n = len(s)
    for o in [o for o in selection_origins(n) + backtest_origins(n) if o >= 0]:
        changed = s.copy()
        changed.loc[o + 1:, "volume_mn"] *= 10
        for approach in CANDIDATES:
            if not np.allclose(forecast_from(s, o, approach=approach), forecast_from(changed, o, approach=approach)):
                return False
    return True


def forecast_recommendation(report: VolumeForecastReport) -> Recommendation:
    k = len(report.horizons)
    mape = round(sum(h.mape_approach for h in report.horizons) / k, 4)
    sn = round(sum(h.mape_seasonal_naive for h in report.horizons) / k, 4)
    lv = round(sum(h.mape_last_value for h in report.horizons) / k, 4)
    backtest = (f"over {N_ORIGINS} backtest origins it missed by {mape:.1%} on average 1 to {HORIZON} months "
                f"ahead, against {sn:.1%} for same month last year and {lv:.1%} for last value carried forward")
    sel = report.approach_selection
    label = CANDIDATES[report.approach][0] if report.approach in CANDIDATES else "a trend-plus-season regression"
    chosen = ""
    if sel is not None:
        chosen = (f" It was chosen among {len(sel.validation_mape)} approaches on earlier months only; the first approach "
                  f"(one trend over all months) missed by {sel.test_mape['trend_season']:.1%} because growth slowed.")
    if report.beats_baseline:
        nxt = report.forecast[0]
        finding = (f"The forecast ({label}) puts {nxt.month} national UPI volume at {nxt.volume_mn:,.0f} mn "
                   f"(range {nxt.low_mn:,.0f} to {nxt.high_mn:,.0f} mn); {backtest}.{chosen}")
        action = ("Plan merchant capacity and festive budgets on the forecast range, not the single number, "
                  "and recheck it each month when NPCI publishes.")
    else:
        finding = (f"The forecast ({label}) did not beat simple baselines on national UPI volume: "
                   f"{backtest}, so its forecast is not used.{chosen}")
        action = ("Do not plan on this approach's forecast; use the latest NPCI monthly volume as the short-term "
                  "reference and recheck each month.")
    return Recommendation(
        finding=finding, source="npci", track="market", period=report.backtest_window,
        metric="volume_forecast_mape", value=mape, unit="ratio", action=action,
        confidence="medium" if report.beats_baseline else "low",
        kpi="monthly_forecast_error_against_npci_actuals",
        caveat=report.caveat,
    )