"""Shared metric formulas for both offline market analysis and live FastAPI serving.

Keeping these calculations in one module prevents training-serving skew (AIP2 L11).
All percentage-like outputs are expressed as ratios (e.g. 0.38 = 38%).
Missing or zero-denominator inputs return None rather than filling zeros.
"""
from __future__ import annotations

import math
from typing import Literal


def _is_valid_positive(val: float | int | None) -> bool:
    if val is None:
        return False
    f = float(val)
    return not math.isnan(f) and not math.isinf(f) and f > 0.0


def _is_valid_nonneg(val: float | int | None) -> bool:
    if val is None:
        return False
    f = float(val)
    return not math.isnan(f) and not math.isinf(f) and f >= 0.0


def compute_atv(txn_value_inr: float | None, txn_count: float | int | None) -> float | None:
    """Average transaction value in INR (txn_value_inr / txn_count)."""
    if not (_is_valid_nonneg(txn_value_inr) and _is_valid_positive(txn_count)):
        return None
    return float(txn_value_inr) / float(txn_count)


def compute_tpm(txn_count: float | int | None, registered_merchants: float | int | None) -> float | None:
    """Transactions per cumulative registered merchant."""
    if not (_is_valid_nonneg(txn_count) and _is_valid_positive(registered_merchants)):
        return None
    return float(txn_count) / float(registered_merchants)


def compute_upm(registered_users: float | int | None, registered_merchants: float | int | None) -> float | None:
    """Cumulative registered users per cumulative registered merchant."""
    if not (_is_valid_nonneg(registered_users) and _is_valid_positive(registered_merchants)):
        return None
    return float(registered_users) / float(registered_merchants)


def compute_growth_ratio(current: float | int | None, prior: float | int | None) -> float | None:
    """Relative change as a ratio: (current - prior) / prior (0.38 = +38%)."""
    if not (_is_valid_nonneg(current) and _is_valid_positive(prior)):
        return None
    return (float(current) - float(prior)) / float(prior)


def classify_district_opportunity(
    txn_growth_yoy: float | None,
    merchant_growth_yoy: float | None,
    upm: float | None,
    tpm: float | None,
    upm_median: float,
    tpm_median: float,
) -> tuple[bool, bool, Literal["both", "acquisition_gap", "activation_gap", "none"]]:
    """Apply transparent rule-based opportunity flags with no hidden weights.

    - acquisition_gap: transaction volume is growing (> 0) faster than merchant onboarding.
    - activation_gap: district has above-median users per merchant (UPM) but below-median
      transactions per merchant (TPM).
    """
    acq_gap = (
        txn_growth_yoy is not None
        and merchant_growth_yoy is not None
        and txn_growth_yoy > 0.0
        and txn_growth_yoy > merchant_growth_yoy
    )
    act_gap = (
        upm is not None
        and tpm is not None
        and upm >= upm_median
        and tpm < tpm_median
    )
    if acq_gap and act_gap:
        flag: Literal["both", "acquisition_gap", "activation_gap", "none"] = "both"
    elif acq_gap:
        flag = "acquisition_gap"
    elif act_gap:
        flag = "activation_gap"
    else:
        flag = "none"
    return acq_gap, act_gap, flag
