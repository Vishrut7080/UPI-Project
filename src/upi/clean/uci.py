"""Clean and validate a transactions table: UCI Online Retail II or a merchant's own upload.

Rules:
  1. Rename source columns to snake_case; fail early if any are missing.
  2. Drop rows with no customer ID or an unreadable date.
  3. Move cancelled invoices (Invoice starting with 'C') into a separate returns table.
  4. Drop sales rows with price <= 0 or quantity <= 0.
  5. Check the invariants on the whole table and validate sample rows with Pydantic.
Every dropped row is counted in the report.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd
from pydantic import BaseModel, Field

COLUMN_MAP = {
    "Invoice": "invoice",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_date",
    "Price": "price",
    "Customer ID": "customer_id",
    "Country": "country",
}


class CleanTransaction(BaseModel):
    invoice: str = Field(min_length=1)
    stock_code: str = Field(min_length=1)
    description: str
    quantity: int = Field(gt=0)
    invoice_date: datetime
    price: float = Field(gt=0)
    customer_id: int = Field(gt=0)
    country: str
    amount: float = Field(gt=0)


def clean_transactions(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Return (clean sales, returns, data-quality report)."""
    df = raw.rename(columns=COLUMN_MAP)
    missing = [c for c in COLUMN_MAP.values() if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    df = df[list(COLUMN_MAP.values())].copy()
    raw_rows = len(df)

    for col in ("invoice", "stock_code", "description", "country"):
        df[col] = df[col].fillna("").astype(str).str.strip()
    df["invoice_date"] = pd.to_datetime(df["invoice_date"], errors="coerce")
    for col in ("quantity", "price", "customer_id"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    is_cancelled = df["invoice"].str.upper().str.startswith("C", na=False)
    all_cancelled_rows = int(is_cancelled.sum())

    no_customer = df["customer_id"].isna()
    bad_date = ~no_customer & df["invoice_date"].isna()
    df = df[~no_customer & ~bad_date].copy()
    df["customer_id"] = df["customer_id"].astype("int64")

    cancelled = df["invoice"].str.upper().str.startswith("C", na=False)
    returns = df[cancelled].copy()
    returns["amount"] = (returns["quantity"] * returns["price"]).round(4)

    sales = df[~cancelled]
    bad_price = sales["price"].isna() | (sales["price"] <= 0)
    bad_qty = sales["quantity"].isna() | (sales["quantity"] <= 0)
    clean = sales[~bad_price & ~bad_qty].copy()
    if clean.empty:
        raise ValueError("No valid sales rows left after cleaning.")
    clean["quantity"] = clean["quantity"].astype("int64")
    clean["price"] = clean["price"].astype("float64")
    clean["amount"] = (clean["quantity"] * clean["price"]).round(4)

    # Invariants on the whole table, then a typed check on sample rows.
    assert (clean["price"] > 0).all() and (clean["quantity"] > 0).all()
    assert not clean["invoice"].str.upper().str.startswith("C").any()
    for rec in pd.concat([clean.head(50), clean.tail(50)]).to_dict(orient="records"):
        CleanTransaction(**rec)

    report = {
        "raw_rows": raw_rows,
        "dropped_missing_customer_id_rows": int(no_customer.sum()),
        "dropped_bad_date_rows": int(bad_date.sum()),
        "all_cancelled_invoice_rows": all_cancelled_rows,
        "returns_with_customer_id_rows": len(returns),
        "dropped_nonpositive_price_rows": int(bad_price.sum()),
        "dropped_nonpositive_quantity_rows": int((~bad_price & bad_qty).sum()),
        "clean_sales_rows": len(clean),
        "clean_unique_customers": int(clean["customer_id"].nunique()),
        "clean_unique_invoices": int(clean["invoice"].nunique()),
        "clean_unique_stock_codes": int(clean["stock_code"].nunique()),
        "clean_date_min": clean["invoice_date"].min().isoformat(),
        "clean_date_max": clean["invoice_date"].max().isoformat(),
        "clean_total_amount": round(float(clean["amount"].sum()), 2),
    }
    return clean, returns, report