"""Build and validate all processed NPCI CSV datasets from raw snapshots in data/raw/manual/.

Produces:
  - data/processed/npci_upi_national_monthly.csv   (2020-06 to 2026-11, 78 complete months)
  - data/processed/npci_mcc_monthly.csv            (2022-01 to 2026-11, 59 months, 1,829 rows)
  - data/processed/npci_other_categories_monthly.csv (2024-04 to 2026-11, 32 months, 254 rows)
  - data/processed/npci_p2p_p2m_monthly.csv        (2022-01 to 2026-11, 59 months, 59 rows)
  - data/processed/npci_statewise_oct_2026.csv     (2026-10, 817 rows)

Usage:
    python scripts/build_npci_datasets.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "manual"
PROC = ROOT / "data" / "processed"

MONTH_ABBR = {
    "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
    "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
    "Sep": "09", "Sept": "09", "Oct": "10", "Nov": "11", "Dec": "12",
}
MONTH_FULL = {
    "January": "01", "February": "02", "March": "03", "April": "04",
    "May": "05", "June": "06", "July": "07", "August": "08",
    "September": "09", "October": "10", "November": "11", "December": "12",
}
RANK_GROUP_MAP = {
    "H": "High Transacting Categories",
    "M": "Medium Transacting Categories",
    "A": "All Other Categories",
}


def num(val: object) -> float:
    if val is None:
        raise ValueError("Unexpected None numeric value")
    s = str(val).replace(",", "").strip()
    return float(s)


def parse_ym(label: str) -> str:
    label = label.strip().replace("\u2019", "'")
    if "'" in label:
        m_str, y_str = label.split("'")
        yr = y_str.strip()
        yr = f"20{yr}" if len(yr) == 2 else yr
        return f"{yr}-{MONTH_ABBR[m_str.strip()]}"
    if "-" in label:
        parts = [p.strip() for p in label.split("-")]
        if parts[0].isdigit() and len(parts[0]) == 4:  # e.g. 2026-Jan
            return f"{parts[0]}-{MONTH_ABBR[parts[1]]}"
        if parts[0] in MONTH_FULL:  # e.g. May-2021 or June-2023
            yr = f"20{parts[1]}" if len(parts[1]) == 2 else parts[1]
            return f"{yr}-{MONTH_FULL[parts[0]]}"
        if parts[0] in MONTH_ABBR:  # e.g. Jan-26 or May-2021
            yr = f"20{parts[1]}" if len(parts[1]) == 2 else parts[1]
            return f"{yr}-{MONTH_ABBR[parts[0]]}"
    raise ValueError(f"Unrecognized month label: {label!r}")


def build_national_monthly() -> None:
    nat_path = PROC / "npci_upi_national_monthly.csv"
    existing: dict[str, dict[str, str]] = {}
    with nat_path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            existing[row["month"]] = row

    raw_mt = json.loads((RAW / "npci_monthly_totals_2021_2026_raw.json").read_text(encoding="utf-8"))
    added = []
    for fy, rows in raw_mt.items():
        for r in rows:
            ym = parse_ym(r[0])
            # Exclude incomplete month-to-date Dec 2026 (only partial month published on Dec 4)
            if ym == "2026-12":
                continue
            vol_mn = round(num(r[1]), 2)
            val_cr = round(num(r[3]), 2)
            avg_ticket = round((val_cr * 1e7) / (vol_mn * 1e6), 2)  # 1 Cr = 10 Mn -> (val_cr / vol_mn) * 10
            if ym not in existing:
                existing[ym] = {
                    "month": ym,
                    "volume_mn": str(vol_mn),
                    "value_cr": str(val_cr),
                    "avg_ticket_inr": str(avg_ticket),
                }
                added.append(ym)

    ordered = [existing[k] for k in sorted(existing)]
    with nat_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["month", "volume_mn", "value_cr", "avg_ticket_inr"])
        w.writeheader()
        w.writerows(ordered)
    print(f"[ok] npci_upi_national_monthly.csv: {len(ordered)} rows ({ordered[0]['month']}..{ordered[-1]['month']}), added {sorted(added)}")


def build_mcc_monthly() -> None:
    raw_mcc = json.loads((RAW / "npci_mcc_top_2022_2026_raw.json").read_text(encoding="utf-8"))
    out_rows = []
    for raw_ym, payload in raw_mcc.items():
        ym = parse_ym(raw_ym)
        year, month_num = ym.split("-")
        month_name = raw_ym.split("-")[1]
        file_url = payload.get("fileUrl") or ""
        if file_url and not file_url.startswith("http"):
            file_url = f"https://www.npci.org.in{file_url}"

        mcc_sum_vol = 0.0
        mcc_sum_val = 0.0
        total_vol = None
        total_val = None

        for r in payload["rows"]:
            grp_code = (r[0] or "").strip()
            mcc = (r[1] or "").strip() if r[1] is not None else ""
            desc = " ".join((r[2] or "").split())
            vol = round(num(r[3]), 2)
            val = round(num(r[4]), 2)
            avg_ticket = round((val / vol) * 10.0, 2) if vol > 0 else 0.0

            if desc.lower() == "total":
                row_type = "total"
                total_vol, total_val = vol, val
            elif desc.lower() == "others" or mcc.lower() == "others":
                row_type = "others"
                mcc = "Others"
                mcc_sum_vol += vol
                mcc_sum_val += val
            else:
                row_type = "mcc"
                mcc_sum_vol += vol
                mcc_sum_val += val

            out_rows.append({
                "month": ym,
                "year": year,
                "month_name": month_name,
                "rank_group": "" if row_type == "total" else RANK_GROUP_MAP.get(grp_code, grp_code),
                "mcc": mcc,
                "description": desc,
                "volume_mn": vol,
                "value_cr": val,
                "avg_ticket_inr": avg_ticket,
                "row_type": row_type,
                "source_file_url": file_url,
            })

        if total_vol is None or abs(mcc_sum_vol - total_vol) > 0.5:
            raise AssertionError(f"MCC volume sum mismatch in {ym}: sum={mcc_sum_vol:.2f}, total={total_vol}")
        if total_val is None or abs(mcc_sum_val - total_val) > 5.0:
            raise AssertionError(f"MCC value sum mismatch in {ym}: sum={mcc_sum_val:.2f}, total={total_val}")

    out_rows.sort(key=lambda x: (x["month"], {"mcc": 0, "others": 1, "total": 2}[x["row_type"]], -x["volume_mn"]))
    out_path = PROC / "npci_mcc_monthly.csv"
    fields = [
        "month", "year", "month_name", "rank_group", "mcc", "description",
        "volume_mn", "value_cr", "avg_ticket_inr", "row_type", "source_file_url",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)
    months_count = len({r["month"] for r in out_rows})
    print(f"[ok] npci_mcc_monthly.csv: {len(out_rows)} rows across {months_count} months ({out_rows[0]['month']}..{out_rows[-1]['month']})")


def build_other_categories() -> None:
    raw_oc = json.loads((RAW / "npci_other_categories_2024_2026_raw.json").read_text(encoding="utf-8"))
    out_rows = []
    for raw_ym, payload in raw_oc.items():
        ym = parse_ym(raw_ym)
        file_url = payload.get("fileUrl") or ""
        if file_url and not file_url.startswith("http"):
            file_url = f"https://www.npci.org.in{file_url}"
        for r in payload["rows"]:
            seg = " ".join((r[0] or "").split())
            if seg == "Public Transaport":
                seg = "Public Transport"  # normalize Oct 2026 NPCI typo
            cov = " ".join((r[1] or "").split())
            vol = round(num(r[2]), 4)
            val = round(num(r[3]), 4)
            avg_ticket = round((val / vol) * 10.0, 2) if vol > 0 else 0.0
            if seg.lower() in ("grand total", "total"):
                row_type = "total"
            elif seg.lower() == "all other segments":
                row_type = "all_other_segments"
            else:
                row_type = "segment"
            out_rows.append({
                "month": ym,
                "segment": seg,
                "coverage": cov,
                "volume_mn": vol,
                "value_cr": val,
                "avg_ticket_inr": avg_ticket,
                "row_type": row_type,
                "source_file_url": file_url,
            })

    out_rows.sort(key=lambda x: (x["month"], {"segment": 0, "all_other_segments": 1, "total": 2}[x["row_type"]], -x["volume_mn"]))
    out_path = PROC / "npci_other_categories_monthly.csv"
    fields = ["month", "segment", "coverage", "volume_mn", "value_cr", "avg_ticket_inr", "row_type", "source_file_url"]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)
    months_count = len({r["month"] for r in out_rows})
    print(f"[ok] npci_other_categories_monthly.csv: {len(out_rows)} rows across {months_count} months ({out_rows[0]['month']}..{out_rows[-1]['month']})")


def build_p2p_p2m() -> None:
    raw_p2p = json.loads((RAW / "npci_p2p_p2m_2022_2026_raw.json").read_text(encoding="utf-8"))
    by_ym = {}
    for r in raw_p2p:
        ym = parse_ym(r[0])
        tot_vol, tot_val = round(num(r[1]), 2), round(num(r[2]), 2)
        p2p_vol, p2p_val = round(num(r[3]), 2), round(num(r[4]), 2)
        p2m_vol, p2m_val = round(num(r[5]), 2), round(num(r[6]), 2)
        if abs((p2p_vol + p2m_vol) - tot_vol) > 0.1 or abs((p2p_val + p2m_val) - tot_val) > 1.0:
            raise AssertionError(f"P2P+P2M mismatch in {ym}")
        by_ym[ym] = {
            "month": ym,
            "total_volume_mn": tot_vol,
            "total_value_cr": tot_val,
            "p2p_volume_mn": p2p_vol,
            "p2p_value_cr": p2p_val,
            "p2m_volume_mn": p2m_vol,
            "p2m_value_cr": p2m_val,
            "p2p_avg_ticket_inr": round((p2p_val / p2p_vol) * 10.0, 2),
            "p2m_avg_ticket_inr": round((p2m_val / p2m_vol) * 10.0, 2),
            "p2m_volume_share_pct": round((p2m_vol / tot_vol) * 100.0, 2),
            "p2m_value_share_pct": round((p2m_val / tot_val) * 100.0, 2),
        }
    ordered = [by_ym[k] for k in sorted(by_ym)]
    out_path = PROC / "npci_p2p_p2m_monthly.csv"
    fields = list(ordered[0].keys())
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(ordered)
    print(f"[ok] npci_p2p_p2m_monthly.csv: {len(ordered)} rows ({ordered[0]['month']}..{ordered[-1]['month']})")


def build_statewise_oct_2026() -> None:
    wb = openpyxl.load_workbook(RAW / "npci_statewise_oct_2026.xlsx", data_only=True)
    ws = wb.active
    out_rows = []
    for row in list(ws.iter_rows(values_only=True))[2:]:
        sr_no, state_ut, district, vol_mn, vol_pct, val_cr, val_pct = row[:7]
        if sr_no is None and state_ut is None:
            continue
        state_str = " ".join(str(state_ut or "").split())
        dist_str = " ".join(str(district or "").split())
        if state_str.startswith("Unclassified"):
            row_type = "unclassified"
            state_clean = "Unclassified"
        elif state_str.endswith(" Total"):
            row_type = "state_total"
            state_clean = state_str[:-6].strip()
        else:
            row_type = "district"
            state_clean = state_str

        vol = round(float(vol_mn), 6)
        val = round(float(val_cr), 6)
        v_share = round(float(str(vol_pct).replace("%", "").strip()), 2)
        val_share = round(float(str(val_pct).replace("%", "").strip()), 2)
        avg_ticket = round((val / vol) * 10.0, 2) if vol > 0 else 0.0
        out_rows.append({
            "month": "2026-10",
            "sr_no": int(sr_no),
            "state_ut": state_clean,
            "district": dist_str,
            "row_type": row_type,
            "volume_mn": vol,
            "volume_share_pct": v_share,
            "value_cr": val,
            "value_share_pct": val_share,
            "avg_ticket_inr": avg_ticket,
        })

    out_path = PROC / "npci_statewise_oct_2026.csv"
    fields = list(out_rows[0].keys())
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)
    n_dist = sum(1 for r in out_rows if r["row_type"] == "district")
    n_states = sum(1 for r in out_rows if r["row_type"] == "state_total")
    print(f"[ok] npci_statewise_oct_2026.csv: {len(out_rows)} rows ({n_dist} district rows, {n_states} state totals, 1 unclassified)")


def main() -> int:
    PROC.mkdir(parents=True, exist_ok=True)
    build_national_monthly()
    build_mcc_monthly()
    build_other_categories()
    build_p2p_p2m()
    build_statewise_oct_2026()
    return 0


if __name__ == "__main__":
    sys.exit(main())
