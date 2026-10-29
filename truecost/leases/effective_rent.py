"""
The two headline metrics the spec requires, plus their per-usable-sqft
twins:

- average_effective_net_rent: the number brokers quote. Undiscounted.
- npv_total_occupancy_cost / levelized_occupancy_cost: the number that is
  actually correct. Discounted, structure-agnostic, always computable.

Show both. Never silently pick one - see CLAUDE.md.
"""
from dataclasses import replace
from decimal import Decimal
from typing import Callable, Optional

from ..core.discounting import equivalent_annual_amount, npv
from ..core.metrics import Metric
from .cashflow_builder import build_stream
from .terms import LeaseOption, LeaseStructure


def average_effective_net_rent(option: LeaseOption) -> Metric:
    """Total NET base rent paid over the term, minus free rent, minus the
    TI allowance amortised STRAIGHT-LINE WITH NO INTEREST over the full
    term, divided by term years and rentable area. Always undiscounted -
    this is deliberately NOT the NPV number.

    For a FULL_SERVICE_GROSS lease this requires base_year_opex_per_sqft to
    separate the "true" net rent from the operating costs baked into the
    quoted gross figure. Without it, a gross face rent is never reported as
    if it were a net figure - this returns an unavailable Metric instead.

    Assumption to flag: when base_year_opex_per_sqft IS supplied, this
    applies the lease's escalation schedule to the FULL gross face rent
    (net component plus the embedded opex), not to the net component
    alone. Real leases vary - some escalate only the net portion and let
    opex growth flow entirely through the separate operating-cost
    mechanism (additional_rent), which would make this figure slightly too
    high. That is a modelling approximation, not a bug.
    """
    unit = f"{option.currency}/{option.area.unit}/yr"

    net_face_for_year, unavailable_reason = _net_face_rent_fn(option)
    if unavailable_reason is not None:
        return Metric(name="average_effective_net_rent", value=None, unit=unit, unavailable_reason=unavailable_reason)

    total_net_rent_per_sqft = _sum_per_sqft_over_term(option.term_months, net_face_for_year)
    total_net_rent = total_net_rent_per_sqft * option.area.rentable

    free_rent_value = _free_rent_value(option, net_face_for_year)
    ti_value = (option.ti.amount_per_sqft * option.area.rentable) if option.ti else Decimal("0")

    years = Decimal(option.term_months) / 12
    value = (total_net_rent - free_rent_value - ti_value) / years / option.area.rentable

    return Metric(name="average_effective_net_rent", value=value, unit=unit)


def npv_total_occupancy_cost(
    option: LeaseOption,
    annual_discount_rate: Decimal,
    *,
    horizon_months: Optional[int] = None,
    mitigation_recovery_rate: Decimal = Decimal("0"),
) -> Metric:
    """Present value of every dollar the tenant actually pays or receives -
    base rent, additional rent/TMI, TI draw, security deposit, one-time
    costs, and any exit liability - discounted at annual_discount_rate.
    Always computable regardless of lease structure, unlike the broker
    number above."""
    stream = build_stream(option, horizon_months=horizon_months, mitigation_recovery_rate=mitigation_recovery_rate)
    value = npv(annual_discount_rate, stream)
    return Metric(name="npv_total_occupancy_cost", value=value, unit=f"{option.currency} PV")


def levelized_occupancy_cost(
    option: LeaseOption,
    annual_discount_rate: Decimal,
    *,
    horizon_months: Optional[int] = None,
    mitigation_recovery_rate: Decimal = Decimal("0"),
) -> Metric:
    """NPV expressed as a level $/sqft/yr figure, so options of different
    size and term compare fairly. This is the metric ranking uses by
    default."""
    stream = build_stream(option, horizon_months=horizon_months, mitigation_recovery_rate=mitigation_recovery_rate)
    present_value = npv(annual_discount_rate, stream)
    n_periods = stream.horizon_periods()
    level_annual = equivalent_annual_amount(present_value, annual_discount_rate, n_periods, option.periods_per_year)
    value = level_annual / option.area.rentable
    return Metric(name="levelized_occupancy_cost", value=value, unit=f"{option.currency}/{option.area.unit}/yr PV")


def average_effective_net_rent_per_usable(option: LeaseOption) -> Metric:
    return _rebased_to_usable(average_effective_net_rent(option), option, "average_effective_net_rent_per_usable")


def levelized_occupancy_cost_per_usable(option: LeaseOption, annual_discount_rate: Decimal, **kwargs) -> Metric:
    base = levelized_occupancy_cost(option, annual_discount_rate, **kwargs)
    return _rebased_to_usable(base, option, "levelized_occupancy_cost_per_usable")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _net_face_rent_fn(option: LeaseOption) -> tuple[Optional[Callable[[int], Decimal]], Optional[str]]:
    """Returns (function(lease_year) -> $/sqft net face rent, unavailable_reason).
    Exactly one of the two return values is None."""
    if option.additional_rent.structure is LeaseStructure.NET:
        return (lambda year: option.escalation.rent_for_year(year, option.face_rent_per_sqft_yr)), None

    base_opex = option.additional_rent.base_year_opex_per_sqft
    if base_opex is None:
        return None, (
            "Gross lease: base-year operating cost not supplied, so a net-equivalent "
            "rent cannot be derived from the quoted gross face rent."
        )
    return (
        lambda year: option.escalation.rent_for_year(year, option.face_rent_per_sqft_yr) - base_opex
    ), None


def _sum_per_sqft_over_term(term_months: int, per_sqft_for_year: Callable[[int], Decimal]) -> Decimal:
    """Sum a $/sqft/yr figure across every year of the term, pro-rating a
    partial final year."""
    full_years = term_months // 12
    total = sum((per_sqft_for_year(y) for y in range(1, full_years + 1)), Decimal("0"))
    remaining_months = term_months % 12
    if remaining_months:
        total += per_sqft_for_year(full_years + 1) * Decimal(remaining_months) / 12
    return total


def _free_rent_value(option: LeaseOption, net_face_for_year: Callable[[int], Decimal]) -> Decimal:
    """Total dollar value of BASE rent abated by free-rent periods, valued
    at the same net-equivalent face rent those months would otherwise have
    cost. (The additional-rent portion of a "gross" free-rent period
    affects the NPV number, not this one.)"""
    total_per_sqft = Decimal("0")
    for period in option.free_rent:
        for month in range(period.start_month, min(period.start_month + period.duration_months, option.term_months)):
            lease_year = month // 12 + 1
            total_per_sqft += net_face_for_year(lease_year) / 12
    return total_per_sqft * option.area.rentable


def _rebased_to_usable(metric: Metric, option: LeaseOption, name: str) -> Metric:
    if metric.value is None:
        return replace(metric, name=name)
    rebased_value = metric.value * option.area.rentable / option.area.usable
    rebased_unit = metric.unit.replace(option.area.unit, f"usable {option.area.unit}", 1)
    return replace(metric, name=name, value=rebased_value, unit=rebased_unit)
