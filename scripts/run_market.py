"""Run Garima's Market Track pipeline and emit reports/ artifacts."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.upi.market import run_market_pipeline  # noqa: E402


def main() -> int:
    res = run_market_pipeline(write_reports=True)
    print(f"[ok] Market data quality: rejected={res['quality_report']['total_rejected_rows']}")
    print("[ok] District summary:", json.dumps(res["district_summary"]))
    print("[ok] National summary:", json.dumps(res["national_summary"]))
    print("[ok] MCC summary:", json.dumps(res["mcc_summary"]))
    print("[ok] Statewise summary:", json.dumps(res["statewise_summary"]))
    print(f"[ok] Wrote {len(res['recommendations'])} market Recommendations -> reports/market_recommendations.json")
    forecast = res["volume_forecast"]
    (ROOT / "reports" / "volume_forecast.json").write_text(forecast.model_dump_json(indent=2), encoding="utf-8")
    print(f"[ok] Volume forecast fitted={forecast.fitted} beats_baseline={forecast.beats_baseline} "
          "-> reports/volume_forecast.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
