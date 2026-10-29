"""
Turns a LeaseOption's terms into a CashFlowStream: the only place lease
semantics become cash. Everything downstream (ranking, sensitivity,
discounting) only ever sees the CashFlowStream this file produces.
"""
from decimal import Decimal
from typing import Optional

from ..core.cashflow import CashFlow, CashFlowStream
from ..core.money import ZERO
from .terms import LeaseOption, LeaseStructure


def build_stream(
    option: LeaseOption,
    *,
    horizon_months: Optional[int] = None,
    mitigation_recovery_rate: Decimal = Decimal("0"),
) -> CashFlowStream:
    """Build the full cash-flow stream for `option`.

    `horizon_months`, if given and less than the full term, means "the
    tenant leaves at this month" - a sensitivity scenario, not a lease
    term. What that costs depends on which exit mechanism the lease
    actually has; see _exit_liability_flows below.

    `mitigation_recovery_rate` (0 to 1) is how much of any HOLDOVER
    liability the tenant is assumed to recover by subletting or assigning
    the space. It defaults to 0 (no recovery - the conservative case) and
    is a scenario input, not a lease term: it reflects an analyst's market
    assumption applied uniformly, not a fact stated in any one lease.
    """
    if option.term_months <= 0:
        raise ValueError("term_months must be positive")
    months_per_period = _months_per_period(option.periods_per_year)

    occupied_through = option.term_months if horizon_months is None else min(horizon_months, option.term_months)

    monthly_rent = {m: _monthly_rent(option, m) for m in range(occupied_through)}
    flows: list[CashFlow] = _bucket(monthly_rent, months_per_period, "base_and_additional_rent")

    if horizon_months is not None and horizon_months < option.term_months:
        flows += _exit_liability_flows(option, horizon_months, mitigation_recovery_rate, months_per_period)

    if option.ti is not None:
        draw_amount = -(option.ti.amount_per_sqft * option.area.rentable)  # inflow to the tenant
        flows.append(
            CashFlow(period=option.ti.draw_month // months_per_period, amount=draw_amount, category="ti_draw")
        )

    if option.security_deposit is not None:
        dep = option.security_deposit
        flows.append(CashFlow(period=0, amount=dep.amount, category="security_deposit_paid"))
        if dep.refundable:
            flows.append(
                CashFlow(
                    period=dep.months_held // months_per_period,
                    amount=-dep.amount,
                    category="security_deposit_refund",
                )
            )

    for cost in option.other_costs:
        flows.append(CashFlow(period=cost.month // months_per_period, amount=cost.amount, category="other_one_time"))

    return CashFlowStream(label=option.label, periods_per_year=option.periods_per_year, flows=tuple(flows))


# ---------------------------------------------------------------------------
# Monthly rent accrual (always computed monthly, regardless of payment
# cadence - see _bucket for how that becomes quarterly/annual payments)
# ---------------------------------------------------------------------------


def _monthly_rent(option: LeaseOption, month: int) -> Decimal:
    """Net cash the tenant owes for base + additional rent in one month,
    after any free-rent abatement. Positive = tenant pays."""
    lease_year = month // 12 + 1
    free = _free_rent_period_covering(option, month)

    base = option.escalation.rent_for_year(lease_year, option.face_rent_per_sqft_yr) * option.area.rentable / 12
    additional = _additional_rent_per_sqft_for_year(option.additional_rent, lease_year) * option.area.rentable / 12

    if free is not None:
        base = ZERO  # "base" abatement always covers base rent
        if free.abates == "gross":
            additional = ZERO

    return base + additional


def _free_rent_period_covering(option: LeaseOption, month: int):
    for period in option.free_rent:
        if period.covers(month):
            return period
    return None


def _additional_rent_per_sqft_for_year(additional_rent, lease_year: int) -> Decimal:
    if additional_rent.structure is LeaseStructure.NET:
        return additional_rent.escalation.rent_for_year(lease_year, additional_rent.initial_per_sqft)

    # FULL_SERVICE_GROSS: base year is a stop. The tenant pays only opex
    # growth above the year-1 estimate. If that estimate wasn't supplied,
    # we can't know the growth, so this conservatively charges nothing
    # extra - the NPV will then understate true cost, which is exactly why
    # average_effective_net_rent refuses to report a number in that case
    # rather than silently treating the gap as zero-cost.
    base_opex = additional_rent.base_year_opex_per_sqft
    if base_opex is None or lease_year <= 1:
        return ZERO
    escalated_opex = additional_rent.escalation.rent_for_year(lease_year, base_opex)
    return escalated_opex - base_opex


# ---------------------------------------------------------------------------
# Payment-period bucketing (monthly accrual -> monthly/quarterly/... payments)
# ---------------------------------------------------------------------------


def _months_per_period(periods_per_year: int) -> int:
    if periods_per_year not in (1, 2, 3, 4, 6, 12):
        raise ValueError(
            f"periods_per_year={periods_per_year} doesn't divide evenly into 12 months "
            "(use 12=monthly, 4=quarterly, 2=semi-annual, or 1=annual)"
        )
    return 12 // periods_per_year


def _bucket(monthly: dict[int, Decimal], months_per_period: int, category: str) -> list[CashFlow]:
    """Sum consecutive months into one payment-period flow each, dated at
    the start of the period (rent paid in advance) - e.g. 3 months of
    accrual become 1 quarterly flow."""
    totals: dict[int, Decimal] = {}
    for month, amount in monthly.items():
        period = month // months_per_period
        totals[period] = totals.get(period, ZERO) + amount
    return [CashFlow(period=p, amount=amt, category=category) for p, amt in sorted(totals.items())]


# ---------------------------------------------------------------------------
# Exit liability - three cases, per the Phase 1 plan
# ---------------------------------------------------------------------------


def _exit_liability_flows(
    option: LeaseOption, exit_month: int, mitigation_recovery_rate: Decimal, months_per_period: int
) -> list[CashFlow]:
    et = option.early_termination
    lock_in = option.lock_in

    if et is not None:
        return _case_a_break_clause(option, et, lock_in, exit_month, mitigation_recovery_rate, months_per_period)
    if lock_in is not None:
        return _case_b_lock_in_only(option, lock_in, exit_month, mitigation_recovery_rate, months_per_period)
    return _case_c_no_exit_mechanism(option, exit_month, mitigation_recovery_rate, months_per_period)


def _case_a_break_clause(option, et, lock_in, exit_month, mitigation_recovery_rate, months_per_period):
    """A stated break clause, possibly delayed by a lock-in. If the break
    isn't exercisable yet, the tenant is held over (mitigable) until it is,
    then the penalty is paid and the lease ends there."""
    effective_earliest = min(max(et.earliest_month, lock_in.months if lock_in else 0), option.term_months)

    if exit_month >= effective_earliest:
        penalty_flow = CashFlow(period=exit_month // months_per_period, amount=et.penalty, category="termination_penalty")
        return [penalty_flow]

    holdover = _liability_flows(
        option, exit_month, effective_earliest, mitigation_recovery_rate, months_per_period, "holdover_liability"
    )
    penalty_flow = CashFlow(
        period=effective_earliest // months_per_period, amount=et.penalty, category="termination_penalty"
    )
    return holdover + [penalty_flow]


def _case_b_lock_in_only(option, lock_in, exit_month, mitigation_recovery_rate, months_per_period):
    """No break clause - lock-in plus notice IS the exit mechanism (see
    LockInPeriod's docstring). No termination penalty in either branch: a
    lock-in exit is contractual, not a breach."""
    if exit_month >= lock_in.months:
        notice_end = min(exit_month + lock_in.notice_months, option.term_months)
        return _liability_flows(option, exit_month, notice_end, Decimal("0"), months_per_period, "notice_liability")

    holdover_end = min(lock_in.months, option.term_months)
    return _liability_flows(
        option, exit_month, holdover_end, mitigation_recovery_rate, months_per_period, "holdover_liability"
    )


def _case_c_no_exit_mechanism(option, exit_month, mitigation_recovery_rate, months_per_period):
    """No break clause, no lock-in: the tenant is contractually liable for
    the entire remaining term, subject only to mitigation."""
    return _liability_flows(
        option, exit_month, option.term_months, mitigation_recovery_rate, months_per_period, "holdover_liability"
    )


def _liability_flows(option, start_month, end_month, recovery_rate, months_per_period, category) -> list[CashFlow]:
    monthly = {m: _monthly_rent(option, m) * (1 - recovery_rate) for m in range(start_month, end_month)}
    return _bucket(monthly, months_per_period, category)
