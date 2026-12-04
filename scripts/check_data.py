"""Report which datasets are in place and verify basic row counts/coverage. Standard library only."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
MANUAL = ROOT / "data" / "raw" / "manual"


def check_csv(name: str, path: Path, detail_fn) -> None:
    if not path.exists():
        print(f"[MISSING] {name}: expected {path.relative_to(ROOT)}")
        return
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    print(f"[ok]      {name}: {detail_fn(rows)}")


def main() -> None:
    check_csv(
        "PhonePe district-quarter",
        PROC / "phonepe_district_quarter.csv",
        lambda rows: (
            f"{len(rows):,} rows, "
            f"{len({(r['state'], r['district']) for r in rows})} districts, "
            f"quarters {min((int(r['year']), int(r['quarter'])) for r in rows)}.."
            f"{max((int(r['year']), int(r['quarter'])) for r in rows)}"
        ),
    )
    check_csv(
        "NPCI national monthly totals",
        PROC / "npci_upi_national_monthly.csv",
        lambda rows: f"{len(rows)} months ({rows[0]['month']}..{rows[-1]['month']})",
    )
    check_csv(
        "NPCI MCC monthly",
        PROC / "npci_mcc_monthly.csv",
        lambda rows: (
            f"{len(rows):,} rows across {len({r['month'] for r in rows})} months "
            f"({min(r['month'] for r in rows)}..{max(r['month'] for r in rows)})"
        ),
    )
    check_csv(
        "NPCI Other Prominent Categories",
        PROC / "npci_other_categories_monthly.csv",
        lambda rows: (
            f"{len(rows):,} rows across {len({r['month'] for r in rows})} months "
            f"({min(r['month'] for r in rows)}..{max(r['month'] for r in rows)})"
        ),
    )
    check_csv(
        "NPCI P2P vs P2M monthly",
        PROC / "npci_p2p_p2m_monthly.csv",
        lambda rows: f"{len(rows)} months ({rows[0]['month']}..{rows[-1]['month']})",
    )
    check_csv(
        "NPCI Statewise district snapshot",
        PROC / "npci_statewise_oct_2026.csv",
        lambda rows: (
            f"{len(rows)} rows (Oct 2026: "
            f"{sum(1 for r in rows if r['row_type'] == 'district')} districts, "
            f"{sum(1 for r in rows if r['row_type'] == 'state_total')} state totals)"
        ),
    )

    uci_raw = MANUAL / "online_retail_II.xlsx"
    print(
        f"[ok]      UCI raw workbook: {uci_raw.name} ({uci_raw.stat().st_size:,} bytes)"
        if uci_raw.exists()
        else "[MISSING] UCI raw workbook: run  python scripts/download_uci.py"
    )
    uci_clean = PROC / "uci_clean.parquet"
    uci_dq = PROC / "uci_data_quality.json"
    if uci_clean.exists() and uci_dq.exists():
        dq = json.loads(uci_dq.read_text(encoding="utf-8"))
        print(
            f"[ok]      UCI cleaned parquet: {dq['clean_sales_rows']:,} sales rows, "
            f"{dq['returns_with_customer_id_rows']:,} return rows, "
            f"{dq['clean_unique_customers']:,} customers ({dq['clean_date_min'][:10]}..{dq['clean_date_max'][:10]})"
        )
    else:
        print("[MISSING] UCI cleaned parquet: run  python scripts/prepare_uci.py")


if __name__ == "__main__":
    main()
