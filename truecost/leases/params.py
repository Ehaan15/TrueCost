"""
Named SensitivityParam instances for leases - the concrete knobs the
generic sensitivity engine (truecost.core.sensitivity) can turn. Each
apply() function is the only place that knows what, say, "discount rate"
means for a lease; the engine itself never sees a LeaseOption field name.
"""
from dataclasses import replace
from decimal import Decimal

from ..core.sensitivity import ScoringContext, SensitivityParam
from .terms import FixedPercentEscalation


def _apply_discount_rate(ctx: ScoringContext, value: Decimal) -> ScoringContext:
    return replace(ctx, discount_rate=value)


DISCOUNT_RATE = SensitivityParam(name="discount_rate", unit="annual rate", apply=_apply_discount_rate)


def _apply_exit_month(ctx: ScoringContext, value: Decimal) -> ScoringContext:
    return replace(ctx, horizon_months=int(value))


# Valid domain is simply [0, term_months] for every option - holdover
# liability (see cashflow_builder.py) means every exit month is costed,
# whether or not the option has a stated break clause.
EXIT_MONTH = SensitivityParam(name="exit_month", unit="months", apply=_apply_exit_month)


def _apply_mitigation_recovery_rate(ctx: ScoringContext, value: Decimal) -> ScoringContext:
    extra = dict(ctx.extra)
    extra["mitigation_recovery_rate"] = value
    return replace(ctx, extra=extra)


MITIGATION_RECOVERY_RATE = SensitivityParam(
    name="mitigation_recovery_rate", unit="recovery rate (0-1)", apply=_apply_mitigation_recovery_rate
)


def _apply_face_rent(ctx: ScoringContext, value: Decimal) -> ScoringContext:
    return replace(ctx, option=replace(ctx.option, face_rent_per_sqft_yr=value))


FACE_RENT_PER_SQFT = SensitivityParam(name="face_rent_per_sqft", unit="$/sqft/yr", apply=_apply_face_rent)


def _apply_ti_allowance(ctx: ScoringContext, value: Decimal) -> ScoringContext:
    new_ti = replace(ctx.option.ti, amount_per_sqft=value)
    return replace(ctx, option=replace(ctx.option, ti=new_ti))


TI_ALLOWANCE_PER_SQFT = SensitivityParam(name="ti_allowance_per_sqft", unit="$/sqft", apply=_apply_ti_allowance)


def _apply_free_rent_months(ctx: ScoringContext, value: Decimal) -> ScoringContext:
    scaled = tuple(replace(p, duration_months=int(value)) for p in ctx.option.free_rent)
    return replace(ctx, option=replace(ctx.option, free_rent=scaled))


FREE_RENT_MONTHS = SensitivityParam(name="free_rent_months", unit="months", apply=_apply_free_rent_months)


def _apply_tmi_escalation_rate(ctx: ScoringContext, value: Decimal) -> ScoringContext:
    new_additional = replace(ctx.option.additional_rent, escalation=FixedPercentEscalation(annual_rate=value))
    return replace(ctx, option=replace(ctx.option, additional_rent=new_additional))


TMI_ESCALATION_RATE = SensitivityParam(
    name="tmi_escalation_rate", unit="annual rate", apply=_apply_tmi_escalation_rate
)
