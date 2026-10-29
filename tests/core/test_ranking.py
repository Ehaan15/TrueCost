from decimal import Decimal as D

from truecost.core.cashflow import CashFlowStream
from truecost.core.metrics import Metric
from truecost.core.ranking import ScoredOption, rank


def _opt(option_id, value, lower_is_better=True):
    return ScoredOption(
        option_id=option_id,
        label=option_id,
        stream=CashFlowStream(label=option_id, periods_per_year=12),
        metrics={"cost": Metric(name="cost", value=value, unit="$", lower_is_better=lower_is_better)},
    )


def test_lower_is_better_orders_ascending():
    result = rank([_opt("A", D("100")), _opt("B", D("50")), _opt("C", D("75"))], "cost")
    assert [r.scored.option_id for r in result.ranked] == ["B", "C", "A"]


def test_gap_to_best_and_gap_to_next():
    result = rank([_opt("A", D("100")), _opt("B", D("50"))], "cost")
    best, second = result.ranked
    assert best.rank == 1 and second.rank == 2
    assert best.gap_to_best == D("0")
    assert best.gap_to_next is None
    assert second.gap_to_best == D("50")
    assert second.gap_to_next == D("50")


def test_unavailable_metric_is_excluded_not_dropped_or_zeroed():
    unavailable = ScoredOption(
        option_id="U",
        label="U",
        stream=CashFlowStream(label="U", periods_per_year=12),
        metrics={"cost": Metric(name="cost", value=None, unit="$", unavailable_reason="no data")},
    )
    result = rank([_opt("A", D("100")), unavailable], "cost")
    assert [r.scored.option_id for r in result.ranked] == ["A"]
    assert [o.option_id for o in result.unranked] == ["U"]


def test_higher_is_better_orders_descending():
    result = rank(
        [_opt("A", D("100"), lower_is_better=False), _opt("B", D("50"), lower_is_better=False)], "cost"
    )
    assert [r.scored.option_id for r in result.ranked] == ["A", "B"]


def test_all_unavailable_returns_empty_ranking():
    unavailable = ScoredOption(
        option_id="U",
        label="U",
        stream=CashFlowStream(label="U", periods_per_year=12),
        metrics={"cost": Metric(name="cost", value=None, unit="$", unavailable_reason="no data")},
    )
    result = rank([unavailable], "cost")
    assert result.ranked == ()
    assert len(result.unranked) == 1
