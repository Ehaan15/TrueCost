from decimal import Decimal as D

from truecost.leases.effective_rent import (
    average_effective_net_rent,
    average_effective_net_rent_per_usable,
    npv_total_occupancy_cost,
)
from truecost.leases.terms import AdditionalRent, FixedPercentEscalation, LeaseStructure, SecurityDeposit


def test_average_effective_net_rent_worked_example(net_lease_a):
    """
    Anchor test. The expected value is computed here independently of the
    production helper functions: sum 30*(1.03)^year for year=0..9 (10
    years), subtract 6 months of year-1 rent (the free rent) and the
    $50/sqft TI allowance, divide by 10 years. Hand-checked to $27.89/sqft/yr.
    """
    face, rate = D("30"), D("0.03")
    total_per_sqft = sum((face * (1 + rate) ** year for year in range(10)), D("0"))
    free_rent_per_sqft = face / 12 * 6
    ti_per_sqft = D("50")
    expected = (total_per_sqft - free_rent_per_sqft - ti_per_sqft) / 10

    metric = average_effective_net_rent(net_lease_a)
    assert metric.value == expected
    assert round(metric.value, 2) == D("27.89")
    assert metric.unit == "CAD/sqft/yr"


def test_average_effective_net_rent_per_usable_reflects_loss_factor(net_lease_a):
    net_metric = average_effective_net_rent(net_lease_a)
    usable_metric = average_effective_net_rent_per_usable(net_lease_a)
    assert usable_metric.value > net_metric.value  # 8,500 usable < 10,000 rentable
    assert usable_metric.value == net_metric.value * D("10000") / D("8500")
    assert usable_metric.unit == "CAD/usable sqft/yr"


def test_gross_lease_without_opex_returns_unavailable_not_a_guess(lease_factory):
    option = lease_factory(
        additional_rent=AdditionalRent(
            structure=LeaseStructure.FULL_SERVICE_GROSS,
            initial_per_sqft=D("0"),
            escalation=FixedPercentEscalation(annual_rate=D("0.05")),
        )
    )
    metric = average_effective_net_rent(option)
    assert metric.value is None
    assert "operating cost" in metric.unavailable_reason


def test_gross_lease_with_opex_computes_net_equivalent(lease_factory):
    option = lease_factory(
        term_months=24,
        face_rent_per_sqft_yr=D("40"),
        escalation=FixedPercentEscalation(annual_rate=D("0.05")),  # face rent's own escalation
        additional_rent=AdditionalRent(
            structure=LeaseStructure.FULL_SERVICE_GROSS,
            initial_per_sqft=D("0"),
            escalation=FixedPercentEscalation(annual_rate=D("0.05")),  # opex's own escalation - a separate rate
            base_year_opex_per_sqft=D("10"),
        ),
    )
    # net-equivalent face rent: year 1 = 40-10 = 30, year 2 = 40*1.05-10 = 32.
    # Average over the 2-year term, no free rent or TI: (30+32)/2 = 31.
    metric = average_effective_net_rent(option)
    assert metric.value == D("31")


def test_npv_is_always_computable_even_when_the_broker_number_is_not(lease_factory):
    option = lease_factory(
        additional_rent=AdditionalRent(
            structure=LeaseStructure.FULL_SERVICE_GROSS,
            initial_per_sqft=D("0"),
            escalation=FixedPercentEscalation(annual_rate=D("0.05")),
        )
    )
    broker_metric = average_effective_net_rent(option)
    npv_metric = npv_total_occupancy_cost(option, D("0.07"))
    assert broker_metric.value is None
    assert npv_metric.value is not None


def test_security_deposit_pv_cost_matches_hand_computation(lease_factory):
    option = lease_factory(
        term_months=12,
        face_rent_per_sqft_yr=D("0"),
        security_deposit=SecurityDeposit(amount=D("100000"), refundable=True, months_held=12),
    )
    metric = npv_total_occupancy_cost(option, D("0.12"))
    monthly_rate = D("0.12") / 12
    expected = D("100000") - D("100000") / (1 + monthly_rate) ** 12
    assert abs(metric.value - expected) < D("0.01")


def test_currency_and_area_unit_pass_through_with_no_numeric_conversion(lease_factory):
    """A GBP/sqm option's metrics must carry GBP/sqm units - no FX, no
    unit conversion, anywhere in the pipeline."""
    from truecost.leases.terms import Area

    option = lease_factory(currency="GBP", area=Area(rentable=D("1000"), usable=D("850"), unit="sqm"))
    net_metric = average_effective_net_rent(option)
    usable_metric = average_effective_net_rent_per_usable(option)
    npv_metric = npv_total_occupancy_cost(option, D("0.08"))

    assert net_metric.unit == "GBP/sqm/yr"
    assert usable_metric.unit == "GBP/usable sqm/yr"
    assert npv_metric.unit == "GBP PV"
    # same rentable-area $/sqm rent as the CAD/sqft default fixture would
    # give for the same face rent - no unit conversion applied
    assert net_metric.value == D("20")
