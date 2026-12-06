"""Graphs comparing the forecast approaches and the customer models, drawn from the saved reports (nothing is refitted).

Usage: python scripts/make_plots.py          (needs the dev dependencies: uv sync)
Writes PNGs to plots/ (git-ignored). Run scripts/run_market.py and eval/run_model_eval.py first.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")                                   # files only, no window
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
PLOTS = ROOT / "plots"
BASELINE_STYLE = {"linestyle": "--", "linewidth": 1.5}
FILES = ("forecast_candidates.png", "forecast_backtest.png", "forecast_walk_forward.png",
         "customer_auc_by_cutoff.png", "customer_models_summary.png")


def _load(name: str) -> dict:
    return json.loads((REPORTS / name).read_text(encoding="utf-8"))


def _save(fig, out: Path) -> None:
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def _percent_log_axis(ax) -> None:
    ax.set_yscale("log")
    fmt = FuncFormatter(lambda v, _: f"{v:g}%")
    ax.yaxis.set_major_formatter(fmt)
    ax.yaxis.set_minor_formatter(fmt)
    ax.tick_params(axis="y", which="minor", labelsize=7)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def forecast_candidates(fc: dict, out: Path) -> None:
    sel = fc["approach_selection"]
    names = list(sel["validation_mape"])
    x = range(len(names))
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.bar([i - 0.2 for i in x], [sel["validation_mape"][n] * 100 for n in names], 0.4, label="validation (chooses)")
    ax.bar([i + 0.2 for i in x], [sel["test_mape"][n] * 100 for n in names], 0.4, label="test (never seen)")
    lv = _mean([h["mape_last_value"] for h in fc["horizons"]]) * 100
    sn = _mean([h["mape_seasonal_naive"] for h in fc["horizons"]]) * 100
    ax.axhline(lv, color="black", label=f"baseline: last value (test {lv:.1f}%)", **BASELINE_STYLE)
    ax.axhline(sn, color="grey", label=f"baseline: same month last year (test {sn:.1f}%)", **BASELINE_STYLE)
    _percent_log_axis(ax)
    ax.set_xticks(list(x), [n + (" *" if n == sel["chosen"] else "") for n in names], rotation=25, ha="right")
    ax.set_ylabel("MAPE, mean of 1-3 months ahead (log scale)")
    ax.set_title("Volume forecast candidates: chosen on validation months (*), then tested on later months")
    ax.legend(fontsize=8)
    _save(fig, out)


def forecast_backtest(fc: dict, out: Path) -> None:
    rows = [r for r in fc["backtest"] if r["horizon"] == 1]
    months = [r["target"] for r in rows]
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.plot(months, [r["actual_mn"] for r in rows], "o-", color="black", linewidth=2, label="actual (NPCI)")
    ax.plot(months, [r["approach_mn"] for r in rows], "o-", label=f"approach: {fc['approach']}")
    ax.plot(months, [r["last_value_mn"] for r in rows], color="tab:orange", label="baseline: last value",
            **BASELINE_STYLE)
    ax.plot(months, [r["seasonal_naive_mn"] for r in rows], color="grey", label="baseline: same month last year",
            **BASELINE_STYLE)
    ax.set_ylabel("UPI volume (mn transactions)")
    ax.set_title("One month ahead on the 12 test origins")
    ax.tick_params(axis="x", rotation=45)
    ax.legend(fontsize=8)
    _save(fig, out)


def forecast_walk_forward(fc: dict, out: Path) -> None:
    runs = fc.get("walk_forward") or []
    as_of = [r["as_of"] for r in runs]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(as_of, [r["mape_approach"] * 100 for r in runs], "o-", linewidth=2, label="chosen approach")
    ax.plot(as_of, [r["mape_last_value"] * 100 for r in runs], color="tab:orange", label="baseline: last value",
            **BASELINE_STYLE)
    ax.plot(as_of, [r["mape_seasonal_naive"] * 100 for r in runs], color="grey",
            label="baseline: same month last year", **BASELINE_STYLE)
    for r in runs:
        ax.annotate(r["chosen"], (r["as_of"], r["mape_approach"] * 100), textcoords="offset points", xytext=(0, 8),
                    ha="center", fontsize=7)
    _percent_log_axis(ax)
    ax.set_ylabel("test MAPE, mean of 1-3 months ahead (log scale)")
    ax.set_title("Walk-forward: select-then-test repeated as if run in each of the last 6 months")
    ax.legend(fontsize=8)
    _save(fig, out)


def _evaluated(comp: dict) -> list[dict]:
    return sorted((c for c in comp["cutoffs"] if c["evaluated"]), key=lambda c: c["test_cutoff"])


def customer_auc_by_cutoff(comp: dict, out: Path) -> None:
    cuts = _evaluated(comp)
    dates = [c["test_cutoff"] for c in cuts]
    fig, ax = plt.subplots(figsize=(11, 5))
    for name in cuts[0]["models"]:
        aucs = [c["models"][name]["auc"] for c in cuts]
        if name in ("champions_rule", "recency_only"):
            ax.plot(dates, aucs, label=f"baseline: {name}", **BASELINE_STYLE)
            continue
        line, = ax.plot(dates, aucs, "o-", linewidth=2.5 if name == comp["recommended_model"] else 1.2,
                        label=name + (" (recommended)" if name == comp["recommended_model"] else ""))
        if "auc_min" in cuts[0]["models"][name]:
            ax.fill_between(dates, [c["models"][name]["auc_min"] for c in cuts],
                            [c["models"][name]["auc_max"] for c in cuts], color=line.get_color(), alpha=0.15)
    ax.set_ylabel("test AUC")
    ax.set_title("Repeat-purchase models on 12 monthly cutoffs (bands: min-max over seeds; UCI method demo)")
    ax.tick_params(axis="x", rotation=45)
    ax.legend(fontsize=8, ncol=2)
    _save(fig, out)


def customer_models_summary(comp: dict, out: Path) -> None:
    cuts = _evaluated(comp)
    names = list(cuts[0]["models"])
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    for ax, metric, label in zip(axes, ("auc", "precision_top10", "brier"),
                                 ("AUC (higher better)", "precision in top 10% (higher better)",
                                  "Brier score (lower better)")):
        shown = [n for n in names if cuts[0]["models"][n][metric] is not None]
        vals = [[c["models"][n][metric] for c in cuts] for n in shown]
        means = [_mean(v) for v in vals]
        err = [[m - min(v) for m, v in zip(means, vals)], [max(v) - m for m, v in zip(means, vals)]]
        colors = ["tab:grey" if n in ("champions_rule", "recency_only") else
                  ("tab:green" if n == comp["recommended_model"] else "tab:blue") for n in shown]
        ax.bar(range(len(shown)), means, yerr=err, color=colors, capsize=4)
        ax.set_xticks(range(len(shown)), shown, rotation=35, ha="right", fontsize=8)
        ax.set_title(label, fontsize=10)
        lo = min(min(v) for v in vals)
        ax.set_ylim(lo * 0.9, None)
    fig.suptitle(f"Repeat-purchase models: mean over {len(cuts)} cutoffs, bars show min-max "
                 f"(green: recommended, grey: baselines)")
    _save(fig, out)


def main(out_dir: Path | None = None) -> int:
    out_dir = out_dir or PLOTS
    out_dir.mkdir(parents=True, exist_ok=True)
    fc, comp = _load("volume_forecast.json"), _load("model_comparison.json")
    forecast_candidates(fc, out_dir / FILES[0])
    forecast_backtest(fc, out_dir / FILES[1])
    forecast_walk_forward(fc, out_dir / FILES[2])
    customer_auc_by_cutoff(comp, out_dir / FILES[3])
    customer_models_summary(comp, out_dir / FILES[4])
    for f in FILES:
        print(f"[ok] {out_dir / f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
