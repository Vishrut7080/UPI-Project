"""Clean and validate UCI Online Retail II into parquet tables and a data-quality report.

Rules (per build plan Step 2):
  1. Combine both sheets ('Year 2009-2010' and 'Year 2010-2011').
  2. Drop rows missing Customer ID.
  3. Separate cancelled invoices (Invoice starting with 'C') into returns.
  4. Drop rows with Price <= 0 or Quantity <= 0 from clean sales.
  5. Validate typed output contract with Pydantic and emit data-quality counts.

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
from datetime import datetime
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
RAW_XLSX = ROOT / "data" / "raw" / "manual" / "online_retail_II.xlsx"
PROC = ROOT / "data" / "processed"


class CleanTransactionSample(BaseModel):
    invoice: str = Field(min_length=1)
    stock_code: str = Field(min_length=1)
    description: str
    quantity: int = Field(gt=0)
    invoice_date: datetime
    price: float = Field(gt=0)
    customer_id: int = Field(gt=0)
    country: str = Field(min_length=1)
    amount: float = Field(gt=0)


def main() -> int:
    if not RAW_XLSX.exists():
        raise SystemExit(f"Missing {RAW_XLSX}. Run: python scripts/download_uci.py")

    print(f"Reading {RAW_XLSX} (2 sheets)...")
    sheets = pd.read_excel(RAW_XLSX, sheet_name=None, engine="openpyxl")
    raw_df = pd.concat(
        [df.assign(source_sheet=name) for name, df in sheets.items()],
        ignore_index=True,
    )
    raw_rows = len(raw_df)

    df = raw_df.rename(columns={
        "Invoice": "invoice",
        "StockCode": "stock_code",
        "Description": "description",
        "Quantity": "quantity",
        "InvoiceDate": "invoice_date",
        "Price": "price",
        "Customer ID": "customer_id",
        "Country": "country",
    }).copy()

    df["invoice"] = df["invoice"].astype(str).str.strip()
    df["stock_code"] = df["stock_code"].astype(str).str.strip()
    df["description"] = df["description"].fillna("").astype(str).str.strip()
    df["country"] = df["country"].fillna("").astype(str).str.strip()
    df["invoice_date"] = pd.to_datetime(df["invoice_date"])

    missing_customer_mask = df["customer_id"].isna()
    missing_customer_rows = int(missing_customer_mask.sum())

    # All cancelled rows (even before customer filter, for exact reconciliation)
    all_cancelled_mask = df["invoice"].str.upper().str.startswith("C")
    all_cancelled_rows = int(all_cancelled_mask.sum())

    df_with_cust = df[~missing_customer_mask].copy()
    df_with_cust["customer_id"] = df_with_cust["customer_id"].astype("int64")

    cancelled_with_cust_mask = df_with_cust["invoice"].str.upper().str.startswith("C")
    returns_df = df_with_cust[cancelled_with_cust_mask].copy()
    returns_df["amount"] = (returns_df["quantity"] * returns_df["price"]).round(4)

    sales_candidates = df_with_cust[~cancelled_with_cust_mask].copy()
    bad_price_mask = sales_candidates["price"].isna() | (sales_candidates["price"] <= 0)
    bad_qty_mask = sales_candidates["quantity"].isna() | (sales_candidates["quantity"] <= 0)
    nonpositive_price_rows = int(bad_price_mask.sum())
    nonpositive_qty_rows = int((~bad_price_mask & bad_qty_mask).sum())

    clean_df = sales_candidates[~bad_price_mask & ~bad_qty_mask].copy()
    clean_df["quantity"] = clean_df["quantity"].astype("int64")
    clean_df["price"] = clean_df["price"].astype("float64")
    clean_df["amount"] = (clean_df["quantity"] * clean_df["price"]).round(4)

    # Validate schema invariants across full table and Pydantic sample rows
    assert clean_df["customer_id"].isna().sum() == 0
    assert (clean_df["price"] > 0).all()
    assert (clean_df["quantity"] > 0).all()
    assert (clean_df["amount"] > 0).all()
    assert not clean_df["invoice"].str.upper().str.startswith("C").any()

    for rec in clean_df.head(50).to_dict(orient="records"):
        CleanTransactionSample(**rec)
    for rec in clean_df.tail(50).to_dict(orient="records"):
        CleanTransactionSample(**rec)

    PROC.mkdir(parents=True, exist_ok=True)
    clean_path = PROC / "uci_clean.parquet"
    returns_path = PROC / "uci_returns.parquet"
    report_path = PROC / "uci_data_quality.json"

    clean_df.to_parquet(clean_path, index=False)
    returns_df.to_parquet(returns_path, index=False)

    report = {
        "source_file": str(RAW_XLSX.relative_to(ROOT)).replace("\\", "/"),
        "sheets": {name: int(len(s)) for name, s in sheets.items()},
        "raw_rows": raw_rows,
        "dropped_missing_customer_id_rows": missing_customer_rows,
        "all_cancelled_invoice_rows": all_cancelled_rows,
        "returns_with_customer_id_rows": int(len(returns_df)),
        "dropped_nonpositive_price_rows": nonpositive_price_rows,
        "dropped_nonpositive_quantity_rows": nonpositive_qty_rows,
        "clean_sales_rows": int(len(clean_df)),
        "clean_unique_customers": int(clean_df["customer_id"].nunique()),
        "clean_unique_invoices": int(clean_df["invoice"].nunique()),
        "clean_unique_stock_codes": int(clean_df["stock_code"].nunique()),
        "clean_date_min": clean_df["invoice_date"].min().isoformat(),
        "clean_date_max": clean_df["invoice_date"].max().isoformat(),
        "clean_total_revenue_gbp": round(float(clean_df["amount"].sum()), 2),
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"[ok] wrote {clean_path.name}, {returns_path.name}, and {report_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
