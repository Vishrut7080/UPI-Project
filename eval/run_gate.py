"""Evaluation gate runner for UPI Merchant Intelligence.

Executes all fixed checks in eval/cases.jsonl and exits non-zero on any failure.
Supports --break-gate (or GATE_BREAK=1) to demonstrate deliberate failure catching (AIP2 L12).

Usage:
    python -m eval.run_gate
    python -m eval.run_gate --break-gate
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


def run_gate(cases_path: Path = CASES_PATH, break_gate: bool = False) -> dict[str, Any]:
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
            ok, detail = _run_rule_case(case, client, break_gate=break_gate)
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
        else:
            ok, detail = False, f"unknown case kind {kind}"

        if ok:
            passed += 1
        results.append({"id": case["id"], "kind": kind, "passed": ok, "detail": detail})

    summary = {
        "break_gate_mode": break_gate,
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
        action="store_true",
        help="Inject a deliberate rule violation to verify the gate fails non-zero.",
    )
    args = parser.parse_args()
    break_mode = args.break_gate or os.environ.get("GATE_BREAK") == "1"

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
