#!/usr/bin/env bash
# Download PhonePe Pulse (district-level map data only, ~20 MB) and flatten it.
# Usage: bash scripts/download_phonepe.sh [pulse_dir]
# TIP: keep pulse_dir OUTSIDE OneDrive (e.g. ~/pulse_raw): the repo has thousands of tiny files.
set -euo pipefail
PULSE_DIR="${1:-${PULSE_DIR:-$HOME/pulse_raw}}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ ! -d "$PULSE_DIR/.git" ]; then
  git clone --depth 1 --filter=blob:none --sparse https://github.com/PhonePe/pulse.git "$PULSE_DIR"
fi
git -C "$PULSE_DIR" sparse-checkout set data/map
git -C "$PULSE_DIR" pull --ff-only || true
python3 "$HERE/src/upi/flatten_phonepe.py" "$PULSE_DIR" "$HERE/data/processed/phonepe_district_quarter.csv"
