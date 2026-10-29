"""
Wires the lease adapter's pieces together: build the cash flow, attach
every metric, work out the flexibility signal, and hand back the generic
ScoredOption the ranking/sensitivity engine expects. This is the only file
that needs to know about every other file in this package.
"""
from decimal import Decimal
from typing import Optional

from ..core.flexibility import FlexibilitySignal
from ..core.ranking import ScoredOption
from ..core.sensitivity import ScoringContext
from .cashflow_builder import build_stream
from .effective_rent import (
    average_effective_net_rent,
    average_effective_net_rent_per_usable,
    levelized_occupancy_cost,
    levelized_occupancy_cost_per_usable,
    npv_total_occupancy_cost,
)
from .terms import LeaseOption


def score_option(
    option: LeaseOption,
    annual_discount_rate: Decimal,
    *,
    horizon_months: Optional[int] = None,
    mitigation_recovery_rate: Decimal = Decimal("0"),
) -> ScoredOption:
    stream = build_stream(option, horizon_months=horizon_months, mitigation_recovery_rate=mitigation_recovery_rate)

    common_kwargs = dict(horizon_months=horizon_months, mitigation_recovery_rate=mitigation_recovery_rate)
    metrics = {
        "average_effective_net_rent": average_effective_net_rent(option),
        "average_effective_net_rent_per_usable": average_effective_net_rent_per_usable(option),
        "npv_total_occupancy_cost": npv_total_occupancy_cost(option, annual_discount_rate, **common_kwargs),
        "levelized_occupancy_cost": levelized_occupancy_cost(option, annual_discount_rate, **common_kwargs),
        "levelized_occupancy_cost_per_usable": levelized_occupancy_cost_per_usable(
            option, annual_discount_rate, **common_kwargs
        ),
    }

    return ScoredOption(
        option_id=option.option_id,
        label=option.label,
        stream=stream,
        metrics=metrics,
        flexibility=_flexibility_signal_for(option),
    )


def score_all(options: list[LeaseOption], annual_discount_rate: Decimal, **kwargs) -> list[ScoredOption]:
    return [score_option(o, annual_discount_rate, **kwargs) for o in options]


def score_from_context(ctx: ScoringContext) -> ScoredOption:
    """Adapter for the generic sensitivity engine: unpacks a ScoringContext
    (which knows nothing about leases) into the arguments score_option
    needs. This is the only function core.sensitivity ever calls."""
    mitigation = ctx.extra.get("mitigation_recovery_rate", Decimal("0"))
    return score_option(
        ctx.option,
        ctx.discount_rate,
        horizon_months=ctx.horizon_months,
        mitigation_recovery_rate=mitigation,
    )


def _flexibility_signal_for(option: LeaseOption) -> FlexibilitySignal:
    """Translates the three exit cases in cashflow_builder.py into the
    generic FlexibilitySignal the core ranking engine compares."""
    et = option.early_termination
    lock_in = option.lock_in

    if et is not None:
        effective_earliest = min(max(et.earliest_month, lock_in.months if lock_in else 0), option.term_months)
        label = f"can exit from month {effective_earliest} (penalty {et.penalty} {option.currency})"
        if lock_in is not None and lock_in.months > et.earliest_month:
            label += f", extended by a {lock_in.months}-month lock-in"
        return FlexibilitySignal(has_exit_right=True, earliest_exit_month=effective_earliest, label=label)

    if lock_in is not None:
        label = f"can exit from month {lock_in.months} with {lock_in.notice_months} months' notice"
        return FlexibilitySignal(has_exit_right=True, earliest_exit_month=lock_in.months, label=label)

    return FlexibilitySignal(has_exit_right=False, earliest_exit_month=None, label="no exit right")
