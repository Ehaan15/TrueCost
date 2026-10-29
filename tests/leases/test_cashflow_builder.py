from decimal import Decimal as D

from truecost.leases.cashflow_builder import build_stream
from truecost.leases.terms import (
    AdditionalRent,
    EarlyTermination,
    FixedPercentEscalation,
    LeaseStructure,
    LockInPeriod,
    SecurityDeposit,
)


def test_monthly_lease_produces_one_flow_per_month(lease_factory):
    option = lease_factory(term_months=3, face_rent_per_sqft_yr=D("12"))
    stream = build_stream(option)
    rent_flows = stream.by_category("base_and_additional_rent")
    assert len(rent_flows) == 3
    assert rent_flows[0].amount == D("12") * D("10000") / 12


def test_quarterly_lease_buckets_three_months_per_flow(lease_factory):
    option = lease_factory(term_months=12, face_rent_per_sqft_yr=D("12"), periods_per_year=4)
    stream = build_stream(option)
    rent_flows = sorted(stream.by_category("base_and_additional_rent"), key=lambda f: f.period)
    assert [f.period for f in rent_flows] == [0, 1, 2, 3]
    monthly = D("12") * D("10000") / 12
    for f in rent_flows:
        assert f.amount == monthly * 3
    assert stream.periods_per_year == 4


def test_escalation_still_steps_annually_under_quarterly_cadence(lease_factory):
    option = lease_factory(
        term_months=24,
        face_rent_per_sqft_yr=D("12"),
        escalation=FixedPercentEscalation(annual_rate=D("0.10")),
        periods_per_year=4,
    )
    stream = build_stream(option)
    rent_flows = sorted(stream.by_category("base_and_additional_rent"), key=lambda f: f.period)
    year1_quarter = rent_flows[0].amount
    year2_quarter = rent_flows[4].amount  # first quarter of year 2
    assert year2_quarter == year1_quarter * D("1.10")


def test_refundable_deposit_produces_outflow_and_matching_inflow(lease_factory):
    option = lease_factory(
        term_months=12, security_deposit=SecurityDeposit(amount=D("50000"), refundable=True, months_held=12)
    )
    stream = build_stream(option)
    paid = stream.by_category("security_deposit_paid")
    refund = stream.by_category("security_deposit_refund")
    assert paid[0].amount == D("50000")
    assert refund[0].amount == D("-50000")
    assert refund[0].period == 12


def test_non_refundable_deposit_has_no_inflow(lease_factory):
    option = lease_factory(term_months=12, security_deposit=SecurityDeposit(amount=D("50000"), refundable=False))
    stream = build_stream(option)
    assert len(stream.by_category("security_deposit_refund")) == 0
    assert stream.by_category("security_deposit_paid")[0].amount == D("50000")


# --- Exit liability: Case A (stated break clause) --------------------------


def test_case_a_break_clause_exercisable_immediately(lease_factory):
    option = lease_factory(term_months=60, early_termination=EarlyTermination(earliest_month=24, penalty=D("100000")))
    stream = build_stream(option, horizon_months=30)
    penalties = stream.by_category("termination_penalty")
    assert len(penalties) == 1
    assert penalties[0].amount == D("100000")
    assert penalties[0].period == 30
    assert stream.by_category("holdover_liability") == ()


def test_case_a_break_clause_delayed_by_lock_in(lease_factory):
    option = lease_factory(
        term_months=60,
        early_termination=EarlyTermination(earliest_month=24, penalty=D("100000")),
        lock_in=LockInPeriod(months=36),
    )
    stream = build_stream(option, horizon_months=30)
    holdover = stream.by_category("holdover_liability")
    penalties = stream.by_category("termination_penalty")
    assert [f.period for f in holdover] == list(range(30, 36))
    assert len(penalties) == 1
    assert penalties[0].period == 36
    assert penalties[0].amount == D("100000")


# --- Exit liability: Case B (lock-in only - your correction) ---------------


def test_case_b_lock_in_only_exit_before_lock_in_end_is_liable_to_lock_in_end_only(lease_factory):
    option = lease_factory(term_months=60, lock_in=LockInPeriod(months=36, notice_months=3))
    stream = build_stream(option, horizon_months=30)
    holdover = stream.by_category("holdover_liability")
    assert [f.period for f in holdover] == list(range(30, 36))
    assert stream.by_category("termination_penalty") == ()
    assert stream.by_category("notice_liability") == ()
    months_to_lease_end = 60 - 30
    assert len(holdover) < months_to_lease_end  # stops at lock-in end, not lease end


def test_case_b_lock_in_only_exit_after_lock_in_end_costs_only_notice(lease_factory):
    option = lease_factory(term_months=60, lock_in=LockInPeriod(months=36, notice_months=3))
    stream = build_stream(option, horizon_months=40)
    notice = stream.by_category("notice_liability")
    assert [f.period for f in notice] == [40, 41, 42]
    assert stream.by_category("termination_penalty") == ()
    assert stream.by_category("holdover_liability") == ()


# --- Exit liability: Case C (no exit mechanism) -----------------------------


def test_case_c_no_exit_mechanism_is_liable_to_full_term(lease_factory):
    option = lease_factory(term_months=60)
    stream = build_stream(option, horizon_months=30)
    holdover = stream.by_category("holdover_liability")
    assert [f.period for f in holdover] == list(range(30, 60))


def test_mitigation_recovery_rate_reduces_holdover_liability(lease_factory):
    option = lease_factory(term_months=60, face_rent_per_sqft_yr=D("12"))
    full = build_stream(option, horizon_months=30, mitigation_recovery_rate=D("0"))
    reduced = build_stream(option, horizon_months=30, mitigation_recovery_rate=D("0.5"))
    full_total = sum(f.amount for f in full.by_category("holdover_liability"))
    reduced_total = sum(f.amount for f in reduced.by_category("holdover_liability"))
    assert reduced_total == full_total / 2


# --- Gross lease additional rent --------------------------------------------


def test_gross_lease_charges_no_incremental_opex_in_the_base_year(lease_factory):
    option = lease_factory(
        term_months=24,
        additional_rent=AdditionalRent(
            structure=LeaseStructure.FULL_SERVICE_GROSS,
            initial_per_sqft=D("0"),
            escalation=FixedPercentEscalation(annual_rate=D("0.05")),
            base_year_opex_per_sqft=D("10"),
        ),
    )
    stream = build_stream(option)
    rent_flows = stream.by_category("base_and_additional_rent")
    base_rent_only = option.face_rent_per_sqft_yr * option.area.rentable / 12
    assert rent_flows[0].amount == base_rent_only
    assert rent_flows[12].amount > base_rent_only  # opex growth charged from year 2


def test_gross_lease_without_disclosed_opex_charges_nothing_extra(lease_factory):
    option = lease_factory(
        term_months=24,
        additional_rent=AdditionalRent(
            structure=LeaseStructure.FULL_SERVICE_GROSS,
            initial_per_sqft=D("0"),
            escalation=FixedPercentEscalation(annual_rate=D("0.05")),
            # base_year_opex_per_sqft intentionally omitted
        ),
    )
    stream = build_stream(option)
    rent_flows = stream.by_category("base_and_additional_rent")
    base_rent_only = option.face_rent_per_sqft_yr * option.area.rentable / 12
    assert rent_flows[12].amount == base_rent_only
