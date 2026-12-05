"""More customer challengers with repeated seeds, and the rule that picks among them. Fake data only."""
from src.upi.customer.metrics import default_cutoff
from src.upi.customer.model import (
    BASELINE_NAMES, CHALLENGERS, EVAL_OFFSETS_DAYS, N_SEEDS, evaluate_cutoff, recommend_model,
)
from tests.test_model_eval import _synthetic


def test_twelve_cutoffs_by_default():
    assert len(EVAL_OFFSETS_DAYS) == 12 and EVAL_OFFSETS_DAYS[0] == 0


def test_every_challenger_is_scored_with_its_seed_runs():
    df = _synthetic()
    c = evaluate_cutoff(df, default_cutoff(df))
    assert set(c["models"]) == {"logistic_regression", *CHALLENGERS, *BASELINE_NAMES}
    for name, (_, seeded, _) in CHALLENGERS.items():
        m = c["models"][name]
        assert m["runs"] == (N_SEEDS if seeded else 1)
        assert m["auc_min"] <= m["auc"] <= m["auc_max"]
        assert m["auc_sd"] >= 0 and 0 <= m["brier"] <= 1


def _cut(**aucs):
    return {"evaluated": True, "models": {name: {"auc": auc} for name, auc in aucs.items()}}


def test_rule_needs_a_lead_on_every_cutoff_and_prefers_the_best_mean():
    lr = 0.70
    # random forest leads everywhere, but gradient boosting leads by more on average
    cuts = [_cut(logistic_regression=lr, random_forest=0.72, hist_gradient_boosting=0.75),
            _cut(logistic_regression=lr, random_forest=0.715, hist_gradient_boosting=0.74)]
    assert recommend_model(cuts) == "hist_gradient_boosting"
    # gradient boosting misses the margin once, so only random forest qualifies
    cuts[1]["models"]["hist_gradient_boosting"]["auc"] = 0.705
    assert recommend_model(cuts) == "random_forest"
    # nobody leads by 0.01 everywhere: keep logistic regression
    cuts[1]["models"]["random_forest"]["auc"] = 0.70
    assert recommend_model(cuts) == "logistic_regression"


def test_baselines_are_never_recommended():
    cuts = [_cut(logistic_regression=0.6, champions_rule=0.9, recency_only=0.9)]
    assert recommend_model(cuts) == "logistic_regression"
