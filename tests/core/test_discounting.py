from decimal import Decimal as D

from truecost.core.cashflow import CashFlow, CashFlowStream
from truecost.core.discounting import equivalent_annual_amount, npv


def test_npv_at_zero_rate_equals_undiscounted_total():
    stream = CashFlowStream(
        label="s",
        periods_per_year=12,
        flows=(CashFlow(period=0, amount=D("100"), category="rent"), CashFlow(period=5, amount=D("100"), category="rent")),
    )
    assert npv(D("0"), stream) == stream.total()


def test_npv_advance_does_not_discount_period_zero():
    stream = CashFlowStream(label="s", periods_per_year=12, flows=(CashFlow(period=0, amount=D("1200"), category="rent"),))
    assert npv(D("0.12"), stream, timing="advance") == D("1200")


def test_npv_arrears_discounts_period_zero_by_one_period():
    stream = CashFlowStream(label="s", periods_per_year=12, flows=(CashFlow(period=0, amount=D("1200"), category="rent"),))
    monthly_rate = D("0.12") / 12
    expected = D("1200") / (1 + monthly_rate)
    assert npv(D("0.12"), stream, timing="arrears") == expected


def test_npv_discounts_later_periods_more():
    stream_now = CashFlowStream(label="s", periods_per_year=12, flows=(CashFlow(0, D("100"), "rent"),))
    stream_later = CashFlowStream(label="s", periods_per_year=12, flows=(CashFlow(12, D("100"), "rent"),))
    assert npv(D("0.10"), stream_later) < npv(D("0.10"), stream_now)


def test_equivalent_annual_amount_at_zero_rate_is_simple_division():
    # PV of a flat annuity at 0% rate is just n_periods * level payment per
    # period - a sanity check that the zero-rate case needs no special
    # branch in the formula (see discounting.py's docstring).
    level = equivalent_annual_amount(D("1200"), D("0"), 12, 12)
    assert level == D("1200")


def test_equivalent_annual_amount_roundtrips_through_npv():
    stream = CashFlowStream(
        label="s", periods_per_year=12, flows=tuple(CashFlow(period=m, amount=D("1000"), category="rent") for m in range(24))
    )
    pv = npv(D("0.08"), stream)
    level = equivalent_annual_amount(pv, D("0.08"), 24, 12)
    flat_stream = CashFlowStream(
        label="flat", periods_per_year=12, flows=tuple(CashFlow(period=m, amount=level / 12, category="rent") for m in range(24))
    )
    assert abs(npv(D("0.08"), flat_stream) - pv) < D("0.01")
