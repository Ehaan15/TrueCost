from decimal import Decimal as D

from truecost.core.cashflow import CashFlow, CashFlowStream


def test_total_sums_all_flows():
    stream = CashFlowStream(
        label="s",
        periods_per_year=12,
        flows=(
            CashFlow(period=0, amount=D("100"), category="rent"),
            CashFlow(period=1, amount=D("100"), category="rent"),
            CashFlow(period=0, amount=D("-20"), category="ti_draw"),
        ),
    )
    assert stream.total() == D("180")


def test_net_by_period_collapses_same_period_flows():
    stream = CashFlowStream(
        label="s",
        periods_per_year=12,
        flows=(
            CashFlow(period=0, amount=D("100"), category="rent"),
            CashFlow(period=0, amount=D("-20"), category="ti_draw"),
            CashFlow(period=1, amount=D("100"), category="rent"),
        ),
    )
    assert stream.net_by_period() == {0: D("80"), 1: D("100")}


def test_horizon_periods_is_one_past_the_last_flow():
    stream = CashFlowStream(
        label="s",
        periods_per_year=12,
        flows=(
            CashFlow(period=0, amount=D("1"), category="rent"),
            CashFlow(period=11, amount=D("1"), category="rent"),
        ),
    )
    assert stream.horizon_periods() == 12


def test_horizon_periods_of_empty_stream_is_zero():
    assert CashFlowStream(label="s", periods_per_year=12).horizon_periods() == 0


def test_by_category_filters():
    stream = CashFlowStream(
        label="s",
        periods_per_year=12,
        flows=(
            CashFlow(period=0, amount=D("1"), category="rent"),
            CashFlow(period=0, amount=D("-2"), category="ti_draw"),
        ),
    )
    assert [f.category for f in stream.by_category("ti_draw")] == ["ti_draw"]
