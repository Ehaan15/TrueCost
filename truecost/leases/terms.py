"""
The commercial-lease domain model: every field the spec's "effective rent
must account for" list requires, plus currency/area-unit/payment-cadence so
the model isn't hardcoded to North American monthly-in-advance CAD leases,
plus SecurityDeposit and LockInPeriod for markets where those are the real
carrying cost and exit mechanism (see CLAUDE.md-adjacent plan notes).

Every class here is a frozen (immutable) dataclass. That matters for
sensitivity analysis: turning a knob means building a NEW LeaseOption with
one field changed, never mutating the original - so the same base option
can be safely reused across a whole sweep of values.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Optional


# ---------------------------------------------------------------------------
# Escalation
# ---------------------------------------------------------------------------


class EscalationSchedule(ABC):
    """How a per-sqft rent figure grows year over year.

    This is Python's version of a Java interface: an abstract base class
    with an abstract method that every concrete escalation type below must
    implement. Anything that has a rent_for_year() method can be used as an
    escalation schedule, including one written later for a condo's
    maintenance-fee inflation.
    """

    @abstractmethod
    def rent_for_year(self, lease_year: int, base_rent_per_sqft: Decimal) -> Decimal:
        """lease_year is 1-based (1 = the lease's first 12 months). Returns
        that year's rent per sqft, given the ORIGINAL (year-1) rent."""
        raise NotImplementedError


@dataclass(frozen=True)
class FixedPercentEscalation(EscalationSchedule):
    """Compounding percentage growth, e.g. 3%/yr."""

    annual_rate: Decimal

    def rent_for_year(self, lease_year: int, base_rent_per_sqft: Decimal) -> Decimal:
        return base_rent_per_sqft * (1 + self.annual_rate) ** (lease_year - 1)


@dataclass(frozen=True)
class FixedStepEscalation(EscalationSchedule):
    """Additive $/sqft growth each year, e.g. +$1.00/sqft/yr."""

    annual_increase_per_sqft: Decimal

    def rent_for_year(self, lease_year: int, base_rent_per_sqft: Decimal) -> Decimal:
        return base_rent_per_sqft + self.annual_increase_per_sqft * (lease_year - 1)


@dataclass(frozen=True)
class ExplicitEscalation(EscalationSchedule):
    """A stated growth rate for each year individually, e.g. a lease that
    escalates 2%, then 3%, then 3% for the rest of the term.

    rate_per_year[0] is the growth applied going from year 1 into year 2,
    and so on. If the term runs longer than the list, the rent holds flat
    at whatever it reached in the last year a rate was given.
    """

    rate_per_year: tuple[Decimal, ...]

    def rent_for_year(self, lease_year: int, base_rent_per_sqft: Decimal) -> Decimal:
        rent = base_rent_per_sqft
        for i in range(lease_year - 1):
            if i < len(self.rate_per_year):
                rent *= 1 + self.rate_per_year[i]
        return rent


# ---------------------------------------------------------------------------
# Area
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Area:
    """`unit` (e.g. "sqft", "sqm") is display-only - no unit conversion is
    performed anywhere in this project. rentable and usable must already be
    expressed in the same unit."""

    rentable: Decimal
    usable: Decimal
    unit: str = "sqft"

    @property
    def loss_factor(self) -> Decimal:
        """The fraction of rentable area the tenant pays for but can't
        actually use (common areas, structure, etc.). Doesn't change what
        the tenant pays - they pay on rentable area - but it's the reason a
        cheap rentable rate can still lose on a per-usable-sqft basis."""
        return 1 - (self.usable / self.rentable)


# ---------------------------------------------------------------------------
# Free rent
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FreeRentPeriod:
    """A window (in months from lease start) where rent is abated - upfront
    or mid-term, both expressed the same way."""

    start_month: int  # 0-based
    duration_months: int
    abates: str = "base"  # "base" = base rent only; "gross" = base + additional rent too

    def covers(self, month: int) -> bool:
        return self.start_month <= month < self.start_month + self.duration_months


# ---------------------------------------------------------------------------
# Tenant improvement allowance
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TenantImprovementAllowance:
    """The landlord's contribution to the tenant's fit-out, per sqft of
    rentable area. Treated as a lump-sum cash inflow to the tenant at
    draw_month for the NPV calculation, and amortised straight-line with NO
    interest over the full term for the "average effective net rent"
    figure - see effective_rent.py for why those two treatments differ."""

    amount_per_sqft: Decimal
    draw_month: int = 0


# ---------------------------------------------------------------------------
# Additional rent / TMI
# ---------------------------------------------------------------------------


class LeaseStructure(Enum):
    NET = "net"
    FULL_SERVICE_GROSS = "full_service_gross"


@dataclass(frozen=True)
class AdditionalRent:
    """Whether, and how much, the tenant pays on top of base rent.

    NET: `initial_per_sqft` is the tenant's year-1 TMI, growing per
    `escalation` - added straight on top of base rent.

    FULL_SERVICE_GROSS: the quoted face rent already includes operating
    costs. `initial_per_sqft` is not used. `base_year_opex_per_sqft` is the
    landlord's estimated year-1 operating cost embedded in that face rent -
    the tenant then pays only the GROWTH in opex above this base-year stop,
    per `escalation`. This field is optional because it's a required INPUT,
    not something the model can derive: if it isn't supplied, the net
    lease-equivalent rent and the opex-growth cash flow both fall back to
    "not available" rather than guessing (see effective_rent.py and
    cashflow_builder.py).
    """

    structure: LeaseStructure
    initial_per_sqft: Decimal
    escalation: EscalationSchedule
    base_year_opex_per_sqft: Optional[Decimal] = None


# ---------------------------------------------------------------------------
# Exit mechanisms
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EarlyTermination:
    """A stated break clause: from `earliest_month`, the tenant can end the
    lease by paying `penalty` (a user-supplied lump sum - Phase 1 doesn't
    auto-derive "unamortised TI + N months' rent")."""

    earliest_month: int
    penalty: Decimal


@dataclass(frozen=True)
class LockInPeriod:
    """A minimum committed period, common in Indian and other commercial
    leases.

    When EarlyTermination is also present, lock-in is just a floor on when
    that break clause can be exercised.

    When EarlyTermination is ABSENT, lock-in plus notice_months IS the
    lease's only exit mechanism: after `months`, the tenant may leave by
    serving `notice_months` of notice, owing that much rent and nothing
    more - no penalty, because it's a contractual exit, not a breach.
    Before `months`, the tenant is bound for the rest of the lock-in only,
    not the rest of the lease. See cashflow_builder.py's three exit cases.
    """

    months: int
    notice_months: int = 0


# ---------------------------------------------------------------------------
# One-time costs, deposit
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OneTimeCost:
    """A one-off cost outside TI and the deposit - moving costs, extra
    fit-out, legal fees."""

    month: int
    amount: Decimal
    label: str


@dataclass(frozen=True)
class SecurityDeposit:
    """An interest-free deposit's real cost is exactly the time value lost
    by paying `amount` now and getting it back later (or never) - so it
    needs no special interest-rate input of its own. cashflow_builder.py
    turns this into two ordinary cash flows (an outflow now, an inflow at
    months_held if refundable) and lets the discount rate do the rest.
    """

    amount: Decimal
    refundable: bool
    months_held: int = 0


# ---------------------------------------------------------------------------
# The option itself
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LeaseOption:
    option_id: str
    label: str
    currency: str  # ISO 4217 code, e.g. "CAD", "GBP", "INR" - display-only, no FX
    area: Area
    term_months: int
    face_rent_per_sqft_yr: Decimal
    escalation: EscalationSchedule
    additional_rent: AdditionalRent
    free_rent: tuple[FreeRentPeriod, ...] = ()
    ti: Optional[TenantImprovementAllowance] = None
    early_termination: Optional[EarlyTermination] = None
    lock_in: Optional[LockInPeriod] = None
    security_deposit: Optional[SecurityDeposit] = None
    other_costs: tuple[OneTimeCost, ...] = ()
    # 12 = North American monthly-in-advance (default). 4 = UK quarterly-in-
    # advance. Escalation always steps annually regardless of this value -
    # only the payment/discounting bucket size changes.
    periods_per_year: int = 12
