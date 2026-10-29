from decimal import Decimal as D

from truecost.core.cashflow import CashFlowStream
from truecost.core.flexibility import FlexibilitySignal, annotate_flexibility
from truecost.core.metrics import Metric
from truecost.core.ranking import ScoredOption, rank


def _opt(option_id, cost, flexibility):
    return ScoredOption(
        option_id=option_id,
        label=option_id,
        stream=CashFlowStream(label=option_id, periods_per_year=12),
        metrics={"cost": Metric(name="cost", value=cost, unit="$")},
        flexibility=flexibility,
    )


def test_flags_winner_with_no_exit_right_when_challenger_has_one():
    winner = _opt("A", D("100"), FlexibilitySignal(has_exit_right=False, earliest_exit_month=None, label="no exit right"))
    challenger = _opt(
        "B", D("110"), FlexibilitySignal(has_exit_right=True, earliest_exit_month=36, label="can exit from month 36")
    )
    result = rank([winner, challenger], "cost")
    annotated = annotate_flexibility(result.ranked)
    assert annotated[0].flexibility_note is not None
    assert "B" in annotated[0].flexibility_note
    assert annotated[1].flexibility_note is None  # only the winner gets annotated


def test_no_flag_when_exit_rights_are_comparable():
    winner = _opt("A", D("100"), FlexibilitySignal(True, 24, "can exit from month 24"))
    challenger = _opt("B", D("110"), FlexibilitySignal(True, 26, "can exit from month 26"))
    result = rank([winner, challenger], "cost")
    annotated = annotate_flexibility(result.ranked)
    assert annotated[0].flexibility_note is None


def test_flags_when_winners_exit_right_opens_materially_later():
    winner = _opt("A", D("100"), FlexibilitySignal(True, 48, "can exit from month 48"))
    challenger = _opt("B", D("110"), FlexibilitySignal(True, 12, "can exit from month 12"))
    result = rank([winner, challenger], "cost")
    annotated = annotate_flexibility(result.ranked)
    assert annotated[0].flexibility_note is not None


def test_single_option_is_untouched():
    result = rank([_opt("A", D("100"), None)], "cost")
    annotated = annotate_flexibility(result.ranked)
    assert annotated[0].flexibility_note is None
