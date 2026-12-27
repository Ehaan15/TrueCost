"""The conversion is a calculation, so it is tested value by value (hard
rule 3). The strongest test: each sample document, once reviewed, must
build EXACTLY the LeaseOption a person would have typed in by hand."""
from decimal import Decimal as D

import pytest

from truecost.extraction.convert import ConversionError, UnconfirmedFieldError, build_lease_option
from truecost.extraction.extract import parse_tool_input
from truecost.leases.terms import (
    AdditionalRent, Area, EarlyTermination, ExplicitEscalation, FixedPercentEscalation,
    FixedStepEscalation, FreeRentPeriod, LeaseOption, LeaseStructure, LockInPeriod,
    SecurityDeposit, TenantImprovementAllowance,
)

from .conftest import ideal_answer, reviewed


def _build(result):
    return build_lease_option(result, option_id="X", label="Test")


def test_nothing_is_built_until_every_field_is_reviewed():
    with pytest.raises(UnconfirmedFieldError) as err:
        _build(parse_tool_input(ideal_answer("king-st-net-offer.pdf")))
    assert "face_rent" in err.value.names and "free_rent_periods" in err.value.names


def test_king_street_builds_the_expected_lease():
    converted = _build(reviewed(ideal_answer("king-st-net-offer.pdf")))
    assert converted.option == LeaseOption(
        option_id="X", label="Test", currency="CAD",
        area=Area(rentable=D("10000"), usable=D("8500"), unit="sqft"),
        term_months=120,  # "10 years" x 12, done in Python
        face_rent_per_sqft_yr=D("30.00"),
        escalation=FixedPercentEscalation(annual_rate=D("0.03")),  # "3 percent" / 100
        additional_rent=AdditionalRent(structure=LeaseStructure.NET, initial_per_sqft=D("18.00"),
                                       escalation=FixedPercentEscalation(annual_rate=D("0.025"))),
        free_rent=(FreeRentPeriod(start_month=0, duration_months=4, abates="base"),
                   FreeRentPeriod(start_month=60, duration_months=2, abates="gross")),  # "month 61" -> index 60
        ti=TenantImprovementAllowance(amount_per_sqft=D("50.00"), draw_month=0),
        early_termination=EarlyTermination(earliest_month=60, penalty=D("150000")),
    )
    assert "TI allowance assumed paid at the start of the lease." in converted.assumptions


def test_gurugram_converts_monthly_rent_periodic_steps_and_months_of_rent_deposit():
    option = _build(reviewed(ideal_answer("gurugram-term-sheet.pdf"))).option
    assert option.face_rent_per_sqft_yr == D("1500")  # Rs 125/month x 12
    assert option.additional_rent.initial_per_sqft == D("240")  # Rs 20/month x 12
    assert option.term_months == 108 and option.periods_per_year == 4
    # "15% every 3 years" over a 9-year lease: growth into years 4 and 7 only
    assert option.escalation == ExplicitEscalation(
        rate_per_year=(D("0"), D("0"), D("0.15"), D("0"), D("0"), D("0.15"), D("0"), D("0")))
    assert option.lock_in == LockInPeriod(months=36, notice_months=3)
    # 6 months x Rs 125 x 20,000 sq ft = Rs 1.5 crore
    assert option.security_deposit == SecurityDeposit(amount=D("15000000"), refundable=True, months_held=108)


def test_scanned_copy_converts_the_same_as_the_original():
    a = _build(reviewed(ideal_answer("gurugram-term-sheet.pdf"))).option
    b = _build(reviewed(ideal_answer("gurugram-term-sheet-scanned.pdf"))).option
    assert a == b


def test_bay_street_needs_an_opex_growth_rate_the_document_never_states():
    answer = ideal_answer("bay-st-gross-term-sheet.pdf")
    with pytest.raises(ConversionError, match="Additional rent growth is required"):
        _build(reviewed(answer))
    option = _build(reviewed(answer, additional_rent_escalation=("3", "percent"))).option
    assert option.ti.amount_per_sqft == D("25")  # $200,000 lump sum / 8,000 sq ft
    assert option.escalation == FixedStepEscalation(annual_increase_per_sqft=D("1.00"))
    assert option.additional_rent.structure is LeaseStructure.FULL_SERVICE_GROSS
    assert option.additional_rent.base_year_opex_per_sqft == D("19.50")
    assert option.term_months == 60


def test_a_reviewer_edit_replaces_the_ai_value():
    option = _build(reviewed(ideal_answer("king-st-net-offer.pdf"), face_rent=("31", "per_year"))).option
    assert option.face_rent_per_sqft_yr == D("31")


def test_penalty_in_months_of_rent_uses_the_escalated_rent_at_the_break_date():
    answer = ideal_answer("king-st-net-offer.pdf")
    option = _build(reviewed(answer, early_termination_penalty=("3", "months_of_base_rent"))).option
    # break at month 60 = start of lease year 6: $30 x 1.03^5 per sq ft per year
    monthly_rent_year_6 = D("30.00") * D("1.03") ** 5 * D("10000") / 12
    assert option.early_termination.penalty == 3 * monthly_rent_year_6


def test_monthly_step_escalation_and_monthly_tmi_are_annualised():
    answer = ideal_answer("king-st-net-offer.pdf")
    option = _build(reviewed(answer, base_rent_escalation_type=("fixed_step", None),
                             base_rent_escalation_amount=("0.10", "per_month"),
                             additional_rent=("1.50", "per_month"))).option
    assert option.escalation == FixedStepEscalation(annual_increase_per_sqft=D("1.20"))
    assert option.additional_rent.initial_per_sqft == D("18.00")


def test_fields_that_do_not_apply_are_ignored():
    # The AI also reported a TMI figure on a gross lease; gross leases ignore it.
    answer = ideal_answer("bay-st-gross-term-sheet.pdf")
    answer["fields"]["additional_rent"] = {"status": "stated", "value": "99", "basis": "per_year",
                                           "confidence": "low", "quote": "q", "page": 1}
    option = _build(reviewed(answer, additional_rent_escalation=("3", "percent"))).option
    assert option.additional_rent.initial_per_sqft == D("0")


def test_a_deleted_free_rent_period_is_left_out():
    from dataclasses import replace
    from truecost.extraction.fields import Decision
    result = reviewed(ideal_answer("king-st-net-offer.pdf"))
    result = replace(result, free_rent=(replace(result.free_rent[0], decision=Decision.ABSENT), result.free_rent[1]))
    assert _build(result).option.free_rent == (FreeRentPeriod(start_month=60, duration_months=2, abates="gross"),)


@pytest.mark.parametrize("edits, message", [
    ({"usable_area": ("11000", None)}, "can't be larger than rentable"),
    ({"term": ("2.55", "years")}, "whole number of months"),
    ({"early_termination_after": ("10", "years")}, "after the lease has already ended"),
    ({"lock_in": ("11", "years"), "lock_in_notice": ("3", "months")}, "longer than the lease"),
    ({"security_deposit": ("50000", "amount")}, "refundable"),
    ({"currency": ("dollars", None)}, "3-letter code"),
    ({"payment_frequency": ("fortnightly", None)}, "must be one of"),
])
def test_impossible_leases_are_rejected_with_a_clear_message(edits, message):
    with pytest.raises(ConversionError, match=message):
        _build(reviewed(ideal_answer("king-st-net-offer.pdf"), **edits))
