"""Flatten PhonePe Pulse district-level JSON into one tidy CSV (standard library only).

Reads  <pulse>/data/map/{transaction,user,merchant}/hover/country/india/state/<state>/<year>/<q>.json
Writes <out> with one row per (state, district, year, quarter):

    state, district, year, quarter, txn_count, txn_value_inr, registered_users, registered_merchants

Notes (read before using the numbers):
  * txn_count / txn_value_inr are for that quarter. registered_users and registered_merchants
    are CUMULATIVE platform registrations, not active users or merchants.
  * The three files for a district-quarter are outer-joined on (state, district, year, quarter);
    a missing metric is left blank rather than filled with 0.
  * PhonePe data is one payment app, not all of UPI.

Usage:  python flatten_phonepe.py <pulse_repo_dir> <out_csv>
"""
import csv
import json
import sys
from pathlib import Path

KINDS = ("transaction", "user", "merchant")


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["data"]


def clean(name):
    name = name.strip().lower()
    return name[:-9].strip() if name.endswith(" district") else name


def read_kind(root, kind):
    base = Path(root) / "data" / "map" / kind / "hover" / "country" / "india" / "state"
    out = {}
    if not base.is_dir():
        raise SystemExit(f"missing folder: {base}")
    for state_dir in sorted(p for p in base.iterdir() if p.is_dir()):
        for year_dir in sorted(p for p in state_dir.iterdir() if p.is_dir()):
            for qfile in sorted(year_dir.glob("*.json")):
                data = load(qfile)
                key = (state_dir.name, int(year_dir.name), int(qfile.stem))
                if kind == "transaction":
                    for item in data.get("hoverDataList", []):
                        total = next((m for m in item["metric"] if m.get("type") == "TOTAL"), None)
                        if total:
                            out[key + (clean(item["name"]),)] = (total["count"], total["amount"])
                else:
                    for name, vals in (data.get("hoverData") or {}).items():
                        out[key + (clean(name),)] = vals
    return out


def main(pulse_dir, out_csv):
    txn = read_kind(pulse_dir, "transaction")
    usr = read_kind(pulse_dir, "user")
    mer = read_kind(pulse_dir, "merchant")
    keys = sorted(set(txn) | set(usr) | set(mer))
    Path(out_csv).parent.mkdir(parents=True, exist_ok=True)
    cols = ["state", "district", "year", "quarter", "txn_count", "txn_value_inr",
            "registered_users", "registered_merchants"]
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for k in keys:
            state, year, q, dist = k
            t = txn.get(k, (None, None))
            u = usr.get(k, {})
            m = mer.get(k, {})
            w.writerow([state, dist, year, q, t[0], t[1],
                        u.get("registeredUsers", u.get("registeredCount")),
                        m.get("registeredCount")])
    print(f"wrote {len(keys)} rows to {out_csv} "
          f"(txn {len(txn)}, users {len(usr)}, merchants {len(mer)})")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
