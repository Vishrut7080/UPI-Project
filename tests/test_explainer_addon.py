from src.upi.rag.guard import pre_check


def test_campaign_effect_and_guarantee_questions_are_refused():
    assert pre_check("Will this campaign increase sales?")
    assert pre_check("Can you guarantee next month's UPI volume?")
    assert pre_check("Will UPI volume keep growing?") is None