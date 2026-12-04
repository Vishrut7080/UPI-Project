"""Build the cleaned UCI tables and data-quality report.

The cleaning rules live in src/upi/clean/uci.py, so /upload uses the same rules.

Outputs:
  - data/processed/uci_clean.parquet
  - data/processed/uci_returns.parquet
  - data/processed/uci_data_quality.json

Usage:
    python scripts/prepare_uci.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.upi.clean.uci import clean_transactions  # noqa: E402

RAW_XLSX = ROOT / "data" / "raw" / "manual" / "online_retail_II.xlsx"
PROC = ROOT / "data" / "processed"


def main() -> int:
    if not RAW_XLSX.exists():
        raise SystemExit(f"Missing {RAW_XLSX}. Run: python scripts/download_uci.py")

    print(f"Reading {RAW_XLSX} (2 sheets)...")
    sheets = pd.read_excel(RAW_XLSX, sheet_name=None, engine="openpyxl")
    raw = pd.concat(sheets.values(), ignore_index=True)

    clean, returns, report = clean_transactions(raw)
    report = {
        "source_file": str(RAW_XLSX.relative_to(ROOT)).replace("\\", "/"),
        "sheets": {name: int(len(s)) for name, s in sheets.items()},
        **report,
    }

    PROC.mkdir(parents=True, exist_ok=True)
    clean.to_parquet(PROC / "uci_clean.parquet", index=False)
    returns.to_parquet(PROC / "uci_returns.parquet", index=False)
    (PROC / "uci_data_quality.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print("[ok] wrote uci_clean.parquet, uci_returns.parquet and uci_data_quality.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())