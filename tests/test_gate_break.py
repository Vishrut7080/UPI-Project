"""The gate catches two different kinds of deliberate failure, each with the check meant for it."""
import pytest

from eval.run_gate import break_modes, run_gate


def _failed(summary):
    return {r["id"] for r in summary["results"] if not r["passed"]}


def test_currency_break_fails_only_the_no_join_rule():
    assert _failed(run_gate(break_gate="currency")) == {"RULE-01"}


def test_overclaim_break_fails_only_the_forecast_honesty_check():
    assert _failed(run_gate(break_gate="overclaim")) == {"FCST-01"}


def test_all_breaks_fail_both_checks_and_nothing_else():
    summary = run_gate(break_gate="all")
    assert _failed(summary) == {"RULE-01", "FCST-01"}
    assert summary["all_passed"] is False


def test_break_mode_names():
    assert break_modes(False) == set()
    assert break_modes(True) == {"currency"}           # the original --break-gate demo
    assert break_modes("all") == {"currency", "overclaim"}
    with pytest.raises(ValueError):
        break_modes("nonsense")
