"""Shared fixtures for the truecost test suite."""
from decimal import Decimal as D

import pytest

from truecost.leases.terms import (
    AdditionalRent,
    Area,
    FixedPercentEscalation,
    FreeRentPeriod,
    LeaseOption,
    LeaseStructure,
    TenantImprovementAllowance,
)


def make_lease_option(**overrides) -> LeaseOption:
    """A plain, no-frills NET lease with sensible defaults: flat rent (no
    escalation), no free rent, no TI, no exit rights, monthly-in-advance
    CAD. Tests override only the fields they care about, so an individual
    test isn't drowned in unrelated setup."""
    defaults = dict(
        option_id="X",
        label="Option X",
        currency="CAD",
        area=Area(rentable=D("10000"), usable=D("8500")),
        term_months=60,
        face_rent_per_sqft_yr=D("20"),
        escalation=FixedPercentEscalation(annual_rate=D("0")),
        additional_rent=AdditionalRent(
            structure=LeaseStructure.NET,
            initial_per_sqft=D("0"),
            escalation=FixedPercentEscalation(annual_rate=D("0")),
        ),
    )
    defaults.update(overrides)
    return LeaseOption(**defaults)


@pytest.fixture
def lease_factory():
    return make_lease_option


@pytest.fixture
def net_lease_a():
    """The worked-example anchor lease used across several tests: 10-year
    NET lease, $30/sqft face rent escalating 3%/yr, 6 months upfront free
    rent, $50/sqft TI, $18/sqft TMI escalating 2.5%/yr, 10,000 sqft
    rentable / 8,500 usable. The discount rate is supplied by each test,
    not stored on the option."""
    return make_lease_option(
        option_id="A",
        label="Option A",
        term_months=120,
        face_rent_per_sqft_yr=D("30"),
        escalation=FixedPercentEscalation(annual_rate=D("0.03")),
        additional_rent=AdditionalRent(
            structure=LeaseStructure.NET,
            initial_per_sqft=D("18"),
            escalation=FixedPercentEscalation(annual_rate=D("0.025")),
        ),
        free_rent=(FreeRentPeriod(start_month=0, duration_months=6),),
        ti=TenantImprovementAllowance(amount_per_sqft=D("50")),
    )
