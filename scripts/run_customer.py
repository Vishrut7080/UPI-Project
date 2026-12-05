"""Print the customer-track tables and recommendation rows for the UCI data.
Usage: python scripts/run_customer.py
"""
import sys
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.upi.customer.cohorts import cohort_retention  # noqa: E402
from src.upi.customer.metrics import default_cutoff, rfm_table  # noqa: E402
from src.upi.customer.pairs import top_pairs  # noqa: E402
from src.upi.customer.pipeline import run_customer_pipeline  # noqa: E402
from src.upi.customer.repeat import repeat_by_segment  # noqa: E402
from src.upi.customer.segments import assign_segments  # noqa: E402
from src.upi.customer.model import fit_repeat_model  # noqa: E402

df = pd.read_parquet(ROOT / "data" / "processed" / "uci_clean.parquet")
cutoff = default_cutoff(df)
print(f"Cutoff: {cutoff:%Y-%m-%d}\n")
print(repeat_by_segment(df, assign_segments(rfm_table(df, cutoff)), cutoff), "\n")
print(cohort_retention(df).round(2).head(6), "\n")
print(top_pairs(df, n=5)[["description_a", "description_b", "together", "lift"]], "\n")
for row in run_customer_pipeline(df):
    print(row.model_dump(), "\n")

report = fit_repeat_model(df)
out = ROOT / "reports" / "customer_model.json"
out.write_text(json.dumps(report.model_dump(mode="json"), indent=2), encoding="utf-8")
print(report.model_dump_json(indent=2))
print(f"[ok] wrote {out.relative_to(ROOT)}")