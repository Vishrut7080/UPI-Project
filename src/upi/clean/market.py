"""Load, validate, and summarize all India market-track datasets (PhonePe + NPCI).

Key invariants:
  - PhonePe districts are keyed strictly on (state, district), never district alone.
  - Early missing PhonePe values (e.g. registered_merchants) remain NaN/None; never 0-filled.
  - Any invalid or negative values are rejected via Pydantic and counted in the quality report.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parents[3]
PROCESSED_DIR = ROOT / "data" / "processed"


class PhonePeDistrictRow(BaseModel):
    state: str = Field(min_length=1)
    district: str = Field(min_length=1)
    year: int = Field(ge=2018, le=2030)
    quarter: int = Field(ge=1, le=4)
    txn_count: float | None = Field(default=None, ge=0)
    txn_value_inr: float | None = Field(default=None, ge=0)
    registered_users: float | None = Field(default=None, ge=0)
    registered_merchants: float | None = Field(default=None, ge=0)


class NpciNationalRow(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    volume_mn: float = Field(gt=0)
    value_cr: float = Field(gt=0)
    avg_ticket_inr: float = Field(gt=0)


class NpciMccRow(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    year: int = Field(ge=2022, le=2030)
    month_name: str = Field(min_length=1)
    rank_group: str = ""
    mcc: str = ""
    description: str = Field(min_length=1)
    volume_mn: float = Field(ge=0)
    value_cr: float = Field(ge=0)
    avg_ticket_inr: float = Field(ge=0)
    row_type: str = Field(pattern=r"^(mcc|others|total)$")
    source_file_url: str = ""


class NpciP2pP2mRow(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    total_volume_mn: float = Field(gt=0)
    total_value_cr: float = Field(gt=0)
    p2p_volume_mn: float = Field(ge=0)
    p2p_value_cr: float = Field(ge=0)
    p2m_volume_mn: float = Field(ge=0)
    p2m_value_cr: float = Field(ge=0)
    p2p_avg_ticket_inr: float = Field(ge=0)
    p2m_avg_ticket_inr: float = Field(ge=0)
    p2m_volume_share_pct: float = Field(ge=0, le=100)
    p2m_value_share_pct: float = Field(ge=0, le=100)


class NpciOtherCategoryRow(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    segment: str = Field(min_length=1)
    coverage: str = ""
    volume_mn: float = Field(ge=0)
    value_cr: float = Field(ge=0)
    avg_ticket_inr: float = Field(ge=0)
    row_type: str = Field(pattern=r"^(segment|all_other_segments|total)$")
    source_file_url: str = ""


class NpciStatewiseRow(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    sr_no: int = Field(ge=1)
    state_ut: str = Field(min_length=1)
    district: str = ""
    row_type: str = Field(pattern=r"^(district|state_total|unclassified)$")
    volume_mn: float = Field(ge=0)
    volume_share_pct: float = Field(ge=0, le=100)
    value_cr: float = Field(ge=0)
    value_share_pct: float = Field(ge=0, le=100)
    avg_ticket_inr: float = Field(ge=0)


@dataclass
class MarketDatasets:
    phonepe: pd.DataFrame
    npci_national: pd.DataFrame
    npci_mcc: pd.DataFrame
    npci_p2p_p2m: pd.DataFrame
    npci_other_categories: pd.DataFrame
    npci_statewise: pd.DataFrame
    quality_report: dict[str, Any]


def _nan_to_none(val: Any) -> Any:
    return None if pd.isna(val) else val


def _validate_dataframe(
    df: pd.DataFrame,
    model_cls: type[BaseModel],
    required_cols: list[str],
    string_fill_cols: tuple[str, ...] = (),
) -> tuple[pd.DataFrame, dict[str, Any]]:
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns {missing} for {model_cls.__name__}")

    clean_df = df.copy()
    for col in string_fill_cols:
        if col in clean_df.columns:
            clean_df[col] = clean_df[col].fillna("")

    valid_indices: list[int] = []
    rejected_reasons: list[str] = []

    for idx, rec in zip(clean_df.index, clean_df.to_dict(orient="records")):
        normalized = {k: _nan_to_none(v) for k, v in rec.items()}
        try:
            model_cls.model_validate(normalized)
            valid_indices.append(idx)
        except ValidationError as exc:
            rejected_reasons.append(f"row {idx}: {exc.errors()[0]['msg']}")

    validated = clean_df.loc[valid_indices].reset_index(drop=True)
    summary = {
        "raw_rows": int(len(df)),
        "valid_rows": int(len(validated)),
        "rejected_rows": int(len(df) - len(validated)),
        "sample_rejections": rejected_reasons[:5],
    }
    return validated, summary


def load_and_validate_market(data_dir: Path | None = None) -> MarketDatasets:
    """Load all 6 market CSVs, validate every row, and preserve legitimate PhonePe blanks."""
    base = data_dir or PROCESSED_DIR

    pp_raw = pd.read_csv(base / "phonepe_district_quarter.csv")
    pp_df, pp_summary = _validate_dataframe(
        pp_raw,
        PhonePeDistrictRow,
        [
            "state",
            "district",
            "year",
            "quarter",
            "txn_count",
            "txn_value_inr",
            "registered_users",
            "registered_merchants",
        ],
    )
    dup_pp = int(pp_df.duplicated(subset=["state", "district", "year", "quarter"]).sum())
    if dup_pp:
        raise ValueError(f"Found {dup_pp} duplicate PhonePe (state, district, year, quarter) rows")
    pp_summary["preserved_blank_txn_rows"] = int(pp_df["txn_count"].isna().sum())
    pp_summary["preserved_blank_merchant_rows"] = int(pp_df["registered_merchants"].isna().sum())
    pp_summary["unique_state_district_pairs"] = int(
        pp_df[["state", "district"]].drop_duplicates().shape[0]
    )

    nat_df, nat_summary = _validate_dataframe(
        pd.read_csv(base / "npci_upi_national_monthly.csv"),
        NpciNationalRow,
        ["month", "volume_mn", "value_cr", "avg_ticket_inr"],
    )
    mcc_df, mcc_summary = _validate_dataframe(
        pd.read_csv(base / "npci_mcc_monthly.csv", dtype={"mcc": str}),
        NpciMccRow,
        [
            "month",
            "year",
            "month_name",
            "rank_group",
            "mcc",
            "description",
            "volume_mn",
            "value_cr",
            "avg_ticket_inr",
            "row_type",
            "source_file_url",
        ],
        string_fill_cols=("rank_group", "mcc", "source_file_url"),
    )
    p2p_df, p2p_summary = _validate_dataframe(
        pd.read_csv(base / "npci_p2p_p2m_monthly.csv"),
        NpciP2pP2mRow,
        [
            "month",
            "total_volume_mn",
            "total_value_cr",
            "p2p_volume_mn",
            "p2p_value_cr",
            "p2m_volume_mn",
            "p2m_value_cr",
            "p2p_avg_ticket_inr",
            "p2m_avg_ticket_inr",
            "p2m_volume_share_pct",
            "p2m_value_share_pct",
        ],
    )
    other_df, other_summary = _validate_dataframe(
        pd.read_csv(base / "npci_other_categories_monthly.csv"),
        NpciOtherCategoryRow,
        [
            "month",
            "segment",
            "coverage",
            "volume_mn",
            "value_cr",
            "avg_ticket_inr",
            "row_type",
            "source_file_url",
        ],
        string_fill_cols=("coverage", "source_file_url"),
    )
    sw_df, sw_summary = _validate_dataframe(
        pd.read_csv(base / "npci_statewise_oct_2026.csv"),
        NpciStatewiseRow,
        [
            "month",
            "sr_no",
            "state_ut",
            "district",
            "row_type",
            "volume_mn",
            "volume_share_pct",
            "value_cr",
            "value_share_pct",
            "avg_ticket_inr",
        ],
        string_fill_cols=("district",),
    )

    quality_report = {
        "phonepe_district_quarter": pp_summary,
        "npci_upi_national_monthly": nat_summary,
        "npci_mcc_monthly": mcc_summary,
        "npci_p2p_p2m_monthly": p2p_summary,
        "npci_other_categories_monthly": other_summary,
        "npci_statewise_oct_2026": sw_summary,
        "total_rejected_rows": (
            pp_summary["rejected_rows"]
            + nat_summary["rejected_rows"]
            + mcc_summary["rejected_rows"]
            + p2p_summary["rejected_rows"]
            + other_summary["rejected_rows"]
            + sw_summary["rejected_rows"]
        ),
    }

    return MarketDatasets(
        phonepe=pp_df,
        npci_national=nat_df,
        npci_mcc=mcc_df,
        npci_p2p_p2m=p2p_df,
        npci_other_categories=other_df,
        npci_statewise=sw_df,
        quality_report=quality_report,
    )
