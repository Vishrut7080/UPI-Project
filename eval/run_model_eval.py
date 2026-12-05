"""Compare repeat-purchase models on several time-split cutoffs (UCI customer data only).

Usage: python eval/run_model_eval.py
Writes reports/model_comparison.json. Method demo, not Indian customer behaviour.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.upi.customer.model import run_harness  # noqa: E402

CLEAN = ROOT / "data" / "processed" / "uci_clean.parquet"


def main() -> int:
    if not CLEAN.exists():
        print("Missing uci_clean.parquet. Run: python scripts/prepare_uci.py")
        return 1
    result = run_harness(pd.read_parquet(CLEAN))
    for c in result["cutoffs"]:
        if not c["evaluated"]:
            print(f"\nTest cutoff {c['test_cutoff']}: skipped. {c['reason']}")
            continue
        print(f"\nTest cutoff {c['test_cutoff']} (train {c['train_cutoff']}): "
              f"n_train={c['n_train']}, n_test={c['n_test']}, base rate {c['base_rate']:.1%}")
        print(f"  {'model':<24}{'AUC':>8}{'top 10%':>9}{'Brier':>8}")
        for name, m in c["models"].items():
            brier = f"{m['brier']:.4f}" if m["brier"] is not None else "-"
            print(f"  {name:<24}{m['auc']:>8.4f}{m['precision_top10']:>9.1%}{brier:>8}")
    print(f"\nRecommended: {result['recommended_model']}\nRule: {result['rule']}")
    print("Best model beats both baselines:", result["beats_baseline_by_cutoff"])
    out = ROOT / "reports" / "model_comparison.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"[ok] wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())