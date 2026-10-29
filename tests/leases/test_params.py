"""Each SensitivityParam.apply must change exactly the field it claims to
and leave everything else on the context/option untouched."""
from decimal import Decimal as D

from truecost.core.sensitivity import ScoringContext
from truecost.leases import params
from truecost.leases.terms import FreeRentPeriod, TenantImprovementAllowance


def _context(option):
    return ScoringContext(option=option, discount_rate=D("0.08"), horizon_months=None)


def test_discount_rate_param_changes_only_the_rate(lease_factory):
    ctx = _context(lease_factory())
    new_ctx = params.DISCOUNT_RATE.apply(ctx, D("0.15"))
    assert new_ctx.discount_rate == D("0.15")
    assert new_ctx.option is ctx.option  # untouched


def test_exit_month_param_sets_horizon_months(lease_factory):
    ctx = _context(lease_factory())
    new_ctx = params.EXIT_MONTH.apply(ctx, D("24"))
    assert new_ctx.horizon_months == 24


def test_mitigation_recovery_rate_param_lands_in_extra(lease_factory):
    ctx = _context(lease_factory())
    new_ctx = params.MITIGATION_RECOVERY_RATE.apply(ctx, D("0.5"))
    assert new_ctx.extra["mitigation_recovery_rate"] == D("0.5")


def test_face_rent_param_changes_only_face_rent(lease_factory):
    ctx = _context(lease_factory(face_rent_per_sqft_yr=D("20")))
    new_ctx = params.FACE_RENT_PER_SQFT.apply(ctx, D("25"))
    assert new_ctx.option.face_rent_per_sqft_yr == D("25")
    assert new_ctx.option.term_months == ctx.option.term_months


def test_ti_allowance_param_changes_only_the_ti_amount(lease_factory):
    ctx = _context(lease_factory(ti=TenantImprovementAllowance(amount_per_sqft=D("40"))))
    new_ctx = params.TI_ALLOWANCE_PER_SQFT.apply(ctx, D("60"))
    assert new_ctx.option.ti.amount_per_sqft == D("60")


def test_free_rent_months_param_scales_duration_of_every_period(lease_factory):
    ctx = _context(lease_factory(free_rent=(FreeRentPeriod(start_month=0, duration_months=6),)))
    new_ctx = params.FREE_RENT_MONTHS.apply(ctx, D("3"))
    assert [p.duration_months for p in new_ctx.option.free_rent] == [3]
    assert new_ctx.option.free_rent[0].start_month == 0


def test_tmi_escalation_rate_param_changes_only_additional_rent_escalation(lease_factory):
    ctx = _context(lease_factory())
    new_ctx = params.TMI_ESCALATION_RATE.apply(ctx, D("0.04"))
    assert new_ctx.option.additional_rent.escalation.rent_for_year(2, D("10")) == D("10.40")
    assert new_ctx.option.additional_rent.structure == ctx.option.additional_rent.structure
