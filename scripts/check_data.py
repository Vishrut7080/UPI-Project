"""Report which datasets are in place and what they look like. Standard library only."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
checks = {
    "PhonePe district-quarter (processed)": ROOT / "data/processed/phonepe_district_quarter.csv",
    "UCI Online Retail II (manual drop)": None,
    "NPCI MCC monthly (manual drop)": None,
}
manual = ROOT / "data/raw/manual"
uci = [p for p in manual.glob("*") if "retail" in p.name.lower()]
npci = [p for p in manual.glob("*") if p.suffix.lower() in (".csv", ".xlsx", ".parquet") and "retail" not in p.name.lower()]
nat = ROOT / "data/processed/npci_upi_national_monthly.csv"
print(("[ok]      " if nat.exists() else "[MISSING] ") + "NPCI national monthly totals (no categories): " + str(nat.name))

p = checks["PhonePe district-quarter (processed)"]
if p.exists():
    rows = list(csv.DictReader(open(p, encoding="utf-8")))
    last = max((int(r["year"]), int(r["quarter"])) for r in rows)
    print(f"[ok]      PhonePe: {len(rows)} rows, latest quarter {last[0]} Q{last[1]}")
else:
    print("[MISSING] PhonePe: run  bash scripts/download_phonepe.sh")
print(f"[ok]      UCI file(s): {[x.name for x in uci]}" if uci else
      "[MISSING] UCI Online Retail II: see data/raw/manual/README.md")
print(f"[ok]      NPCI file(s): {[x.name for x in npci]}" if npci else
      "[MISSING] NPCI MCC (category) monthly: see data/raw/manual/README.md")
