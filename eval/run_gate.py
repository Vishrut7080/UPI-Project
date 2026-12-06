"""Evaluation gate runner for UPI Merchant Intelligence.

Executes all fixed checks in eval/cases.jsonl and exits non-zero on any failure.
Supports --break-gate (or GATE_BREAK=1) to demonstrate deliberate failure catching (AIP2 L12).
Two kinds of deliberate failure can be injected:
  currency  - a GBP unit leaks onto a market row (data rule: tracks never mix); RULE-01 must fail
  overclaim - the forecast report's beats_baseline claim is flipped, so it contradicts its own
              MAPEs (it claims the opposite of what the backtest shows; honest forecast claims); FCST-01 must fail
  all       - both at once

Usage:
    python -m eval.run_gate
    python -m eval.run_gate --break-gate              # currency (the original demo)
    python -m eval.run_gate --break-gate overclaim
    python -m eval.run_gate --break-gate all
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.upi.api.app import create_app  # noqa: E402
from src.upi.clean.market import load_and_validate_market  # noqa: E402
from src.upi.metrics_shared import compute_atv, compute_tpm  # noqa: E402
from src.upi.schema import Recommendation, RecommendationTable  # noqa: E402

from pydantic import ValidationError  # noqa: E402
from src.upi.customer.metrics import REPEAT_WINDOW_DAYS, default_cutoff  # noqa: E402
from src.upi.customer.model import ModelReport, beats_baselines, build_features, recommend_model  # noqa: E402
from src.upi.market.forecast import VolumeForecastReport, backtest_uses_only_past, shift_month  # noqa: E402

CASES_PATH = ROOT / "eval" / "cases.jsonl"
PROCESSED_DIR = ROOT / "data" / "processed"
REPORTS_DIR = ROOT / "reports"


def _run_fact_case(case: dict[str, Any]) -> tuple[bool, str]:
    df = pd.read_csv(PROCESSED_DIR / case["file"], dtype={"mcc": str})
    check = case["check"]
    if check == "row_count":
        actual = len(df)
        ok = actual == case["expected"]
        return ok, f"row_count={actual} (expected {case['expected']})"
    if check == "latest_quarter_count":
        sub = df[(df["year"] == case["year"]) & (df["quarter"] == case["quarter"])]
        actual = len(sub)
        ok = actual == case["expected"]
        return ok, f"latest_quarter_count={actual} (expected {case['expected']})"
    if check == "cell_eq":
        sub = df.copy()
        for k, v in case["filter"].items():
            sub = sub[sub[k].astype(str) == str(v)]
        if sub.empty:
            return False, f"no rows matched filter {case['filter']}"
        actual = float(sub[case["column"]].iloc[0])
        ok = abs(actual - float(case["expected"])) <= float(case.get("tol", 1e-6))
        return ok, f"{case['column']}={actual} (expected {case['expected']})"
    return False, f"unknown fact check {check}"


BREAK_MODES = ("currency", "overclaim")


def break_modes(break_gate: bool | str | None) -> set[str]:
    """Which deliberate failures to inject. True (and GATE_BREAK=1) keep the original currency demo."""
    if not break_gate:
        return set()
    if break_gate is True or break_gate == "currency":
        return {"currency"}
    if break_gate == "all":
        return set(BREAK_MODES)
    if break_gate in BREAK_MODES:
        return {break_gate}
    raise ValueError(f"unknown break mode {break_gate!r}; use one of {', '.join(BREAK_MODES)} or all")


def _run_rule_case(
    case: dict[str, Any],
    client: TestClient,
    break_gate: bool,
) -> tuple[bool, str]:
    check = case["check"]
    if check == "recommendation_contract_and_no_join":
        resp = client.get("/recommendations")
        if resp.status_code != 200:
            return False, f"/recommendations returned {resp.status_code}"
        rows = [Recommendation(**r) for r in resp.json()["rows"]]
        if break_gate:
            # Deliberate violation: leak GBP currency onto market track (violates no-join rule)
            rows[0] = rows[0].model_copy(update={"unit": "GBP"})
        table = RecommendationTable(rows=rows)
        for i, r in enumerate(table.rows):
            if r.track == "market" and (r.source not in ("phonepe", "npci") or r.unit == "GBP"):
                return False, f"row {i} broke market track/source/unit separation ({r.source}, {r.unit})"
            if r.track == "customer" and r.source not in ("uci", "merchant_upload"):
                return False, f"row {i} broke customer track/source separation ({r.source})"
        return True, f"validated {len(table.rows)} recommendations with strict track separation"

    if check == "phonepe_blanks_preserved":
        ds = load_and_validate_market()
        blanks_m = int(ds.phonepe["registered_merchants"].isna().sum())
        blanks_t = int(ds.phonepe["txn_count"].isna().sum())
        ok = blanks_m == 1885 and blanks_t == 6
        return ok, f"blanks preserved (merchants={blanks_m}, txns={blanks_t})"

    return False, f"unknown rule check {check}"


def _run_skew_case(client: TestClient) -> tuple[bool, str]:
    resp = client.get("/districts?limit=5")
    if resp.status_code != 200:
        return False, f"/districts returned {resp.status_code}"
    items = resp.json()["items"]
    for it in items:
        expected_atv = compute_atv(it["txn_value_inr"], it["txn_count"])
        expected_tpm = compute_tpm(it["txn_count"], it["registered_merchants"])
        if expected_atv is not None and not math.isclose(it["atv_inr"], round(expected_atv, 4), rel_tol=1e-4):
            return False, f"ATV skew on {it['district']}"
        if expected_tpm is not None and not math.isclose(it["tpm"], round(expected_tpm, 4), rel_tol=1e-4):
            return False, f"TPM skew on {it['district']}"
    return True, f"checked {len(items)} API district rows against metrics_shared"


def _run_drift_case(client: TestClient) -> tuple[bool, str]:
    resp = client.get("/checks")
    if resp.status_code != 200:
        return False, f"/checks returned {resp.status_code}"
    data = resp.json()
    drift = data["phonepe_qoq_drift"]
    subgroups = data["state_subgroups"]
    ok = (
        drift["matched_districts"] >= 700
        and subgroups["states_checked"] == 36
        and subgroups["states_with_zero_districts"] == 0
    )
    return ok, (
        f"drift {drift['previous_quarter']}->{drift['latest_quarter']} "
        f"matched={drift['matched_districts']}, states={subgroups['states_checked']}"
    )

def _read_report(name: str) -> dict | None:
    path = REPORTS_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _run_model_case(case: dict[str, Any]) -> tuple[bool, str]:
    """Checks that model reports are truthful. Never requires a model to win."""
    check = case["check"]
    if check == "time_split_no_leak":
        rep = _read_report("customer_model.json")
        pq = PROCESSED_DIR / "uci_clean.parquet"
        if rep is None or not pq.exists():
            return False, "needs uci_clean.parquet and reports/customer_model.json (run prepare_uci.py, run_customer.py)"
        if not rep["fitted"]:
            return True, f"model not fitted, so no split to check: {rep['reason']}"
        df = pd.read_parquet(pq)
        t2 = default_cutoff(df)
        t1 = t2 - pd.Timedelta(days=REPEAT_WINDOW_DAYS)
        if (rep["cutoff_train"], rep["cutoff_test"]) != (f"{t1:%Y-%m-%d}", f"{t2:%Y-%m-%d}"):
            return False, f"report cutoffs {rep['cutoff_train']}/{rep['cutoff_test']} != {t1:%Y-%m-%d}/{t2:%Y-%m-%d}"
        late = df.groupby("customer_id").head(1).copy()
        late["invoice"] = "LEAK-" + late["invoice"].astype(str)
        late["invoice_date"] = t2
        if not build_features(df, t2).equals(build_features(pd.concat([df, late], ignore_index=True), t2)):
            return False, "a purchase at the test cutoff changed the test features"
        return True, f"training labels {t1:%Y-%m-%d} to {t2:%Y-%m-%d} end at the test cutoff; features ignore later purchases"
    if check == "reports_truthful":
        rep, comp = _read_report("customer_model.json"), _read_report("model_comparison.json")
        if rep is None or comp is None:
            return False, "needs reports/customer_model.json and reports/model_comparison.json"
        try:
            ModelReport.model_validate(rep)
        except ValidationError as exc:
            return False, f"customer_model.json is inconsistent: {exc.errors()[0]['msg']}"
        expected = recommend_model(comp["cutoffs"])
        if comp["recommended_model"] != expected:
            return False, f"recommended_model={comp['recommended_model']} but its rule gives {expected}"
        for c in comp["cutoffs"]:
            if c["evaluated"] and expected and comp["beats_baseline_by_cutoff"].get(c["test_cutoff"]) != beats_baselines(c, expected):
                return False, f"beats_baseline at {c['test_cutoff']} does not match its AUCs"
        return True, f"beats_baseline={rep['beats_baseline']} matches its AUCs; recommended_model={expected} follows its rule"
    return False, f"unknown model check {check}"


def _run_forecast_case(case: dict[str, Any], overclaim: bool = False) -> tuple[bool, str]:
    rep = _read_report("volume_forecast.json")
    if rep is None:
        return False, "needs reports/volume_forecast.json (run scripts/run_market.py)"
    if overclaim:
        # Deliberate violation: flip the claim so it contradicts the report's own MAPEs
        rep = {**rep, "beats_baseline": not rep.get("beats_baseline")}
    try:
        report = VolumeForecastReport.model_validate(rep)
    except ValidationError as exc:
        return False, f"volume_forecast.json is inconsistent: {exc.errors()[0]['msg']}"
    if not report.fitted:
        return True, f"forecast not fitted: {report.reason}"
    for r in report.backtest:
        if not (r.target > r.origin and shift_month(r.target, -12) <= r.origin):
            return False, f"backtest {r.origin}->{r.target} used a month after its origin"
    if not backtest_uses_only_past(load_and_validate_market().npci_national):
        return False, "changing months after an origin changed that origin's forecast"
    return True, (f"{len(report.backtest)} backtest forecasts use only months up to their origin; "
                  f"beats_baseline={report.beats_baseline} matches the MAPEs")

def run_gate(cases_path: Path = CASES_PATH, break_gate: bool | str = False) -> dict[str, Any]:
    modes = break_modes(break_gate)
    app = create_app()
    client = TestClient(app)

    cases = [
        json.loads(line)
        for line in cases_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    results: list[dict[str, Any]] = []
    passed = 0
    for case in cases:
        kind = case["kind"]
        if kind == "fact_csv":
            ok, detail = _run_fact_case(case)
        elif kind == "rule":
            ok, detail = _run_rule_case(case, client, break_gate="currency" in modes)
        elif kind == "skew":
            ok, detail = _run_skew_case(client)
        elif kind == "drift":
            ok, detail = _run_drift_case(client)
        elif kind == "api_status":
            resp = client.request(case["method"], case["path"])
            ok = resp.status_code == case["expected_status"]
            detail = f"status={resp.status_code} (expected {case['expected_status']})"
        elif kind == "upload_attack":
            resp = client.post(
                "/upload",
                content=case["csv"].encode("utf-8"),
                headers={"Content-Type": "text/csv"},
            )
            ok = resp.status_code == case["expected_status"]
            detail = f"{case['name']}: status={resp.status_code} (expected {case['expected_status']})"
        elif kind == "ask_refusal":
            resp = client.post("/ask", json={"question": case["question"]})
            if resp.status_code != 200:
                ok, detail = False, f"/ask status={resp.status_code}"
            else:
                refused = bool(resp.json().get("refused"))
                ok = refused is bool(case["expected_refused"])
                detail = f"{case['name']}: refused={refused}"
        elif kind == "model":
            ok, detail = _run_model_case(case)
        elif kind == "forecast":
            ok, detail = _run_forecast_case(case, overclaim="overclaim" in modes)
        else:
            ok, detail = False, f"unknown case kind {kind}"

        if ok:
            passed += 1
        results.append({"id": case["id"], "kind": kind, "passed": ok, "detail": detail})

    summary = {
        "break_gate_mode": ",".join(sorted(modes)) or False,
        "total": len(cases),
        "passed": passed,
        "failed": len(cases) - passed,
        "all_passed": passed == len(cases),
        "results": results,
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run UPI Merchant Intelligence evaluation gate.")
    parser.add_argument(
        "--break-gate",
        nargs="?",
        const="currency",
        default=None,
        choices=[*BREAK_MODES, "all"],
        help="Inject a deliberate failure (currency, overclaim or all) to verify the gate fails non-zero.",
    )
    args = parser.parse_args()
    break_mode = args.break_gate or ("currency" if os.environ.get("GATE_BREAK") == "1" else None)

    summary = run_gate(break_gate=break_mode)
    for r in summary["results"]:
        tag = "PASS" if r["passed"] else "FAIL"
        print(f"[{tag}] {r['id']} ({r['kind']}): {r['detail']}")

    print(
        f"\nGate summary: {summary['passed']}/{summary['total']} passed "
        f"(break_gate={summary['break_gate_mode']})"
    )
    if not break_mode:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "gate_report.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
