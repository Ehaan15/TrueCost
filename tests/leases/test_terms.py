from decimal import Decimal as D

from truecost.leases.terms import Area, ExplicitEscalation, FixedPercentEscalation, FixedStepEscalation


def test_fixed_percent_escalation_compounds():
    esc = FixedPercentEscalation(annual_rate=D("0.10"))
    assert esc.rent_for_year(1, D("100")) == D("100")
    assert esc.rent_for_year(2, D("100")) == D("110.0")
    assert esc.rent_for_year(3, D("100")) == D("121.00")


def test_fixed_step_escalation_is_additive():
    esc = FixedStepEscalation(annual_increase_per_sqft=D("2"))
    assert esc.rent_for_year(1, D("20")) == D("20")
    assert esc.rent_for_year(3, D("20")) == D("24")


def test_explicit_escalation_uses_stated_rates_then_holds_flat():
    esc = ExplicitEscalation(rate_per_year=(D("0.05"), D("0.10")))
    assert esc.rent_for_year(1, D("100")) == D("100")
    assert esc.rent_for_year(2, D("100")) == D("105.00")
    year3 = esc.rent_for_year(3, D("100"))
    assert year3 == D("105.00") * D("1.10")
    # ran out of explicit rates after year 3 - holds flat, doesn't error
    assert esc.rent_for_year(4, D("100")) == year3


def test_area_loss_factor():
    area = Area(rentable=D("10000"), usable=D("8500"))
    assert area.loss_factor == D("0.15")
