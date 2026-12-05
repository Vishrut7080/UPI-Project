"""Repeat-purchase model: who buys again in the 90 days after a cutoff.

Method demo on UCI (UK online retailer, GBP), not Indian customer behaviour. The model ranks
customers; it does not show what a campaign causes. It is fitted only on the data it is given:
no weights are saved or reused on other data.
"""
from __future__ import annotations

from datetime import date
from typing import Self

import numpy as np
import pandas as pd
from pydantic import BaseModel, model_validator
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

from src.upi.customer.metrics import REPEAT_WINDOW_DAYS, default_cutoff, rfm_table
from src.upi.customer.segments import assign_segments

MIN_CUSTOMERS = 100
MIN_PER_CLASS = 10
N_BOOTSTRAP = 200
FEATURES = ["recency_days", "log_frequency", "log_monetary"]
CAVEAT = ("UCI is a UK online retailer (2009-2011), in GBP: method demo, not Indian customer behaviour. "
          "The model ranks customers by likelihood to buy again; it shows no campaign effect.")
METRICS = ("auc", "baseline_auc_champions", "baseline_auc_recency", "precision_top10",
           "base_rate", "brier", "auc_ci_low", "auc_ci_high", "n_train", "n_test")


class ModelReport(BaseModel):
    fitted: bool
    reason: str = ""
    auc: float | None = None
    baseline_auc_champions: float | None = None
    baseline_auc_recency: float | None = None
    precision_top10: float | None = None
    base_rate: float | None = None
    brier: float | None = None
    auc_ci_low: float | None = None
    auc_ci_high: float | None = None
    n_train: int | None = None
    n_test: int | None = None
    cutoff_train: date | None = None
    cutoff_test: date | None = None
    beats_baseline: bool | None = None
    caveat: str = CAVEAT

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if not self.fitted:
            if not self.reason:
                raise ValueError("An unfitted report must say why.")
            if self.beats_baseline is not None or any(getattr(self, m) is not None for m in METRICS):
                raise ValueError("An unfitted report must not carry any numbers.")
        else:
            expected = self.auc > self.baseline_auc_champions and self.auc > self.baseline_auc_recency
            if self.beats_baseline != expected:
                raise ValueError("beats_baseline must follow from the AUCs.")
        return self


def label_window(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.Index:
    """Customers who bought in [cutoff, cutoff + 90 days): the same window as repeat_by_segment."""
    end = cutoff + pd.Timedelta(days=REPEAT_WINDOW_DAYS)
    hit = df[(df["invoice_date"] >= cutoff) & (df["invoice_date"] < end)]
    return pd.Index(hit["customer_id"].unique())


def build_features(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """Recency, log frequency and log spend per customer, from purchases BEFORE the cutoff only."""
    rfm = rfm_table(df, cutoff)
    out = pd.DataFrame(index=rfm.index)
    out["recency_days"] = rfm["recency_days"].astype(float)
    out["log_frequency"] = np.log1p(rfm["frequency"].astype(float))
    out["log_monetary"] = np.log1p(rfm["monetary"].clip(lower=0).astype(float))
    return out


def _too_small(y: np.ndarray, name: str) -> str | None:
    if len(y) < MIN_CUSTOMERS:
        return f"{name}: {len(y)} customers, need at least {MIN_CUSTOMERS}."
    returned = int(y.sum())
    did_not = len(y) - returned
    if min(returned, did_not) < MIN_PER_CLASS:
        return f"{name}: {returned} bought again and {did_not} did not; need at least {MIN_PER_CLASS} of each."
    return None


def fit_repeat_model(df: pd.DataFrame, seed: int = 0) -> ModelReport:
    if df.empty:
        return ModelReport(fitted=False, reason="No transactions.")
    t2 = default_cutoff(df)                                   # test cutoff
    t1 = t2 - pd.Timedelta(days=REPEAT_WINDOW_DAYS)           # train cutoff: train labels end exactly at t2
    if df["invoice_date"].min() >= t1:
        return ModelReport(fitted=False, reason=(
            f"Not enough history: need purchases before {t1:%Y-%m-%d} to train, "
            f"then 90 days to {t2:%Y-%m-%d} for labels and 90 more days to test."))

    x_train = build_features(df, t1)
    y_train = x_train.index.isin(label_window(df, t1)).astype(int)
    x_test = build_features(df, t2)
    y_test = x_test.index.isin(label_window(df, t2)).astype(int)
    for y, name in ((y_train, "Training rows"), (y_test, "Test rows")):
        reason = _too_small(y, name)
        if reason:
            return ModelReport(fitted=False, reason=reason)

    scaler = StandardScaler().fit(x_train[FEATURES].to_numpy())
    model = LogisticRegression(random_state=seed, max_iter=1000)
    model.fit(scaler.transform(x_train[FEATURES].to_numpy()), y_train)
    prob = model.predict_proba(scaler.transform(x_test[FEATURES].to_numpy()))[:, 1]

    segments = assign_segments(rfm_table(df, t2)).loc[x_test.index, "segment"]
    champions = (segments == "Champions").astype(int).to_numpy()
    recency = -x_test["recency_days"].to_numpy()              # more recent = higher score

    k = max(1, int(np.ceil(0.10 * len(prob))))
    top = np.argsort(-prob, kind="stable")[:k]

    rng = np.random.default_rng(seed)
    boot = []
    for _ in range(N_BOOTSTRAP):
        idx = rng.integers(0, len(y_test), len(y_test))
        if y_test[idx].min() != y_test[idx].max():
            boot.append(roc_auc_score(y_test[idx], prob[idx]))
    low, high = np.percentile(boot, [2.5, 97.5])

    auc = round(float(roc_auc_score(y_test, prob)), 4)
    auc_champ = round(float(roc_auc_score(y_test, champions)), 4)
    auc_rec = round(float(roc_auc_score(y_test, recency)), 4)
    return ModelReport(
        fitted=True,
        auc=auc,
        baseline_auc_champions=auc_champ,
        baseline_auc_recency=auc_rec,
        precision_top10=round(float(y_test[top].mean()), 4),
        base_rate=round(float(y_test.mean()), 4),
        brier=round(float(brier_score_loss(y_test, prob)), 4),
        auc_ci_low=round(float(low), 4),
        auc_ci_high=round(float(high), 4),
        n_train=len(y_train),
        n_test=len(y_test),
        cutoff_train=t1.date(),
        cutoff_test=t2.date(),
        beats_baseline=auc > auc_champ and auc > auc_rec,
    )

# ---------------------------------------------------------------------------
# Challenger and evaluation harness (several time-split cutoffs).
# ---------------------------------------------------------------------------
EVAL_OFFSETS_DAYS = tuple(range(0, 360, 30))      # 12 monthly test cutoffs
N_SEEDS = 5                                         # runs per cutoff for models with randomness
CHALLENGER_MARGIN = 0.01
BASELINE_NAMES = ("champions_rule", "recency_only")
HARNESS_RULE = (f"Recommend a challenger only if it beats logistic_regression by at least {CHALLENGER_MARGIN} "
                f"AUC on every evaluated cutoff (if several do, the highest mean AUC); otherwise "
                f"logistic_regression.")

# Challengers: (needs scaled features, uses a random seed, builder). Logistic regression is the incumbent.
CHALLENGERS = {
    "hist_gradient_boosting": (False, True,
                               lambda seed: HistGradientBoostingClassifier(random_state=seed, early_stopping=False)),
    "random_forest": (False, True, lambda seed: RandomForestClassifier(
        n_estimators=200, min_samples_leaf=20, random_state=seed, n_jobs=-1)),
    "gaussian_naive_bayes": (True, False, lambda seed: GaussianNB()),
    "k_nearest_neighbours": (True, False, lambda seed: KNeighborsClassifier(n_neighbors=50)),
}


def _precision_top10(y: np.ndarray, score: np.ndarray) -> float:
    k = max(1, int(np.ceil(0.10 * len(score))))
    top = np.argsort(-score, kind="stable")[:k]
    return round(float(y[top].mean()), 4)


def evaluate_cutoff(df: pd.DataFrame, test_cutoff: pd.Timestamp, seed: int = 0) -> dict:
    """Score both models and both baselines at one test cutoff. Train cutoff = test cutoff - 90 days,
    so training labels end exactly at the test cutoff. Nothing after this cutoff's own 90-day test
    window is even visible."""
    train_cutoff = test_cutoff - pd.Timedelta(days=REPEAT_WINDOW_DAYS)
    label_end = test_cutoff + pd.Timedelta(days=REPEAT_WINDOW_DAYS)
    head = {"test_cutoff": f"{test_cutoff:%Y-%m-%d}", "train_cutoff": f"{train_cutoff:%Y-%m-%d}"}
    visible = df[df["invoice_date"] < label_end]
    if visible.empty or visible["invoice_date"].min() >= train_cutoff:
        return {**head, "evaluated": False, "reason": f"Not enough history before {train_cutoff:%Y-%m-%d}."}
    if df["invoice_date"].max() < label_end - pd.Timedelta(days=1):
        return {**head, "evaluated": False, "reason": "The 90-day test window is not fully observed."}

    x_train = build_features(visible, train_cutoff)
    y_train = x_train.index.isin(label_window(visible, train_cutoff)).astype(int)
    x_test = build_features(visible, test_cutoff)
    y_test = x_test.index.isin(label_window(visible, test_cutoff)).astype(int)
    for y, name in ((y_train, "Training rows"), (y_test, "Test rows")):
        reason = _too_small(y, name)
        if reason:
            return {**head, "evaluated": False, "reason": reason}

    x_tr, x_te = x_train[FEATURES].to_numpy(), x_test[FEATURES].to_numpy()
    scaler = StandardScaler().fit(x_tr)
    xs_tr, xs_te = scaler.transform(x_tr), scaler.transform(x_te)
    logistic = LogisticRegression(random_state=seed, max_iter=1000).fit(xs_tr, y_train)
    p_logistic = logistic.predict_proba(xs_te)[:, 1]
    segments = assign_segments(rfm_table(visible, test_cutoff)).loc[x_test.index, "segment"]
    champions = (segments == "Champions").astype(int).to_numpy()
    recency = -x_test["recency_days"].to_numpy()

    def score(s: np.ndarray, is_probability: bool) -> dict:
        return {
            "auc": round(float(roc_auc_score(y_test, s)), 4),
            "precision_top10": _precision_top10(y_test, s),
            "brier": round(float(brier_score_loss(y_test, s)), 4) if is_probability else None,
        }

    def challenger_score(scaled: bool, seeded: bool, build) -> dict:
        tr, te = (xs_tr, xs_te) if scaled else (x_tr, x_te)
        runs = [score(build(seed + k).fit(tr, y_train).predict_proba(te)[:, 1], True)
                for k in range(N_SEEDS if seeded else 1)]
        aucs = [r["auc"] for r in runs]
        return {
            "auc": round(float(np.mean(aucs)), 4),
            "precision_top10": round(float(np.mean([r["precision_top10"] for r in runs])), 4),
            "brier": round(float(np.mean([r["brier"] for r in runs])), 4),
            "runs": len(runs), "auc_sd": round(float(np.std(aucs)), 4),
            "auc_min": min(aucs), "auc_max": max(aucs),
        }

    return {
        **head, "evaluated": True, "reason": "",
        "n_train": len(y_train), "n_test": len(y_test), "base_rate": round(float(y_test.mean()), 4),
        "models": {
            "logistic_regression": score(p_logistic, True),
            **{name: challenger_score(*spec) for name, spec in CHALLENGERS.items()},
            "champions_rule": score(champions, False),
            "recency_only": score(recency, False),
        },
    }


def recommend_model(cutoffs: list[dict]) -> str | None:
    done = [c for c in cutoffs if c["evaluated"]]
    if not done:
        return None
    winners = []
    for name in done[0]["models"]:
        if name == "logistic_regression" or name in BASELINE_NAMES:
            continue
        gaps = [round(c["models"][name]["auc"] - c["models"]["logistic_regression"]["auc"], 4) for c in done]
        if all(g >= CHALLENGER_MARGIN for g in gaps):
            winners.append((float(np.mean([c["models"][name]["auc"] for c in done])), name))
    return max(winners)[1] if winners else "logistic_regression"


def beats_baselines(cutoff: dict, model: str) -> bool:
    m = cutoff["models"]
    return m[model]["auc"] > m["champions_rule"]["auc"] and m[model]["auc"] > m["recency_only"]["auc"]


def run_harness(df: pd.DataFrame, offsets: tuple[int, ...] = EVAL_OFFSETS_DAYS, seed: int = 0) -> dict:
    base = default_cutoff(df)
    cutoffs = [{"offset_days": o, **evaluate_cutoff(df, base - pd.Timedelta(days=o), seed)} for o in offsets]
    recommended = recommend_model(cutoffs)
    return {
        "seed": seed,
        "seeds_per_random_model": N_SEEDS,
        "rule": HARNESS_RULE,
        "recommended_model": recommended,
        "beats_baseline_by_cutoff": {c["test_cutoff"]: beats_baselines(c, recommended)
                                     for c in cutoffs if c["evaluated"] and recommended},
        "cutoffs": cutoffs,
        "caveat": CAVEAT,
    }