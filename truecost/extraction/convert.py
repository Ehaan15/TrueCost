"""
Turns a REVIEWED extraction into a LeaseOption the calculation engine can
use. Two jobs:

1. Enforce hard rule 2: refuse to build anything while any field is
   unreviewed (UnconfirmedFieldError). The review screen is not the only
   gate - a future website calling this function can't skip review either.
2. Do every unit conversion the AI was forbidden to do - months to years,
   monthly to annual rent, percent to rate, a lump-sum TI allowance to a
   per-area figure, "6 months' rent" to an amount. All of it is plain,
   tested Python.

It also returns the ASSUMPTIONS it had to make (e.g. "TI paid at lease
start") so they can be shown to the user, never applied silently.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from ..leases.terms import (
    AdditionalRent,
    Area,
    EarlyTermination,
    EscalationSchedule,
    ExplicitEscalation,
    FixedPercentEscalation,
    FixedStepEscalation,
    FreeRentPeriod,
    LeaseOption,
    LeaseStructure,
    LockInPeriod,
    SecurityDeposit,
    TenantImprovementAllowance,
)
from .fields import FIELD_SPECS, SPECS_BY_NAME, Decision, ExtractionResult, Kind, relevant
from .verify import to_decimal

PERIODS_PER_YEAR = {"monthly": 12, "quarterly": 4, "semi_annual": 2, "annual": 1}
HUNDRED = Decimal("100")
TWELVE = Decimal("12")


class UnconfirmedFieldError(Exception):
    """Some fields haven't been reviewed by a person yet."""

    def __init__(self, names: list[str]):
        self.names = names
        super().__init__("Not yet reviewed: " + ", ".join(names))


class ConversionError(Exception):
    """The reviewed values don't make a valid lease (e.g. usable area larger
    than rentable area). The message says which field to fix."""


@dataclass(frozen=True)
class ConversionResult:
    option: LeaseOption
    assumptions: tuple[str, ...]


def final_values(result: ExtractionResult) -> dict[str, Optional[str]]:
    """field name -> the value to use (None if absent), after review."""
    return {name: (None if f.decision is Decision.ABSENT else f.value) for name, f in result.fields.items()}


def unreviewed(result: ExtractionResult) -> list[str]:
    """Names of relevant fields still PENDING, plus the free-rent list."""
    values = final_values(result)
    names = [name for name, f in result.fields.items()
             if f.decision is Decision.PENDING and relevant(name, values)]
    if not result.free_rent_reviewed or any(i.decision is Decision.PENDING for i in result.free_rent):
        names.append("free_rent_periods")
    return names


def build_lease_option(result: ExtractionResult, *, option_id: str, label: Optional[str] = None) -> ConversionResult:
    pending = unreviewed(result)
    if pending:
        raise UnconfirmedFieldError(pending)

    values = final_values(result)
    assumptions: list[str] = []

    def number(name: str) -> Optional[Decimal]:
        if not relevant(name, values) or values.get(name) is None:
            return None
        parsed = to_decimal(values[name])
        if parsed is None:
            raise ConversionError(f"{SPECS_BY_NAME[name].label}: {values[name]!r} is not a number.")
        return parsed

    def basis(name: str) -> Optional[str]:
        return result.fields[name].basis

    def need(name: str) -> Decimal:
        value = number(name)
        if value is None:
            raise ConversionError(f"{SPECS_BY_NAME[name].label} is required.")
        return value

    def whole_months(name: str, value: Decimal) -> int:
        months = value * TWELVE if basis(name) == "years" else value
        if months != months.to_integral_value():
            raise ConversionError(f"{SPECS_BY_NAME[name].label} must be a whole number of months, got {months}.")
        return int(months)

    def per_year(name: str, value: Decimal) -> Decimal:
        return value * TWELVE if basis(name) == "per_month" else value

    for spec in FIELD_SPECS:  # every required, relevant field must have a valid value
        value = values.get(spec.name)
        if not relevant(spec.name, values):
            continue
        if spec.required and value is None:
            raise ConversionError(f"{spec.label} is required.")
        if spec.kind is Kind.CHOICE and value is not None and value not in spec.choices:
            raise ConversionError(f"{spec.label}: {value!r} must be one of {', '.join(spec.choices)}.")
        if spec.bases and value is not None and basis(spec.name) not in spec.bases:
            raise ConversionError(f"{spec.label}: unit must be one of {', '.join(spec.bases)}.")

    # ---- area ----------------------------------------------------------
    rentable, usable = need("rentable_area"), need("usable_area")
    if rentable <= 0 or usable <= 0:
        raise ConversionError("Areas must be greater than zero.")
    if usable > rentable:
        raise ConversionError(f"Usable area ({usable}) can't be larger than rentable area ({rentable}).")
    area = Area(rentable=rentable, usable=usable, unit=values["area_unit"])

    # ---- term, rent, payments -------------------------------------------
    term_months = whole_months("term", need("term"))
    if term_months <= 0:
        raise ConversionError("Lease term must be longer than zero.")
    face_rent = per_year("face_rent", need("face_rent"))
    periods_per_year = PERIODS_PER_YEAR[values["payment_frequency"]]
    currency = values["currency"].strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ConversionError(f"Currency must be a 3-letter code such as CAD, got {currency!r}.")

    escalation = _base_rent_escalation(values["base_rent_escalation_type"], number, basis, term_months)

    # ---- additional rent --------------------------------------------------
    additional_growth = FixedPercentEscalation(annual_rate=need("additional_rent_escalation") / HUNDRED)
    if values["additional_rent_structure"] == "full_service_gross":
        opex = number("base_year_opex")
        additional_rent = AdditionalRent(
            structure=LeaseStructure.FULL_SERVICE_GROSS, initial_per_sqft=Decimal("0"),
            escalation=additional_growth,
            base_year_opex_per_sqft=None if opex is None else per_year("base_year_opex", opex),
        )
        if opex is None:
            assumptions.append("Gross lease with no base-year operating cost: the broker-style "
                               "effective net rent can't be calculated, only the NPV.")
    else:
        additional_rent = AdditionalRent(
            structure=LeaseStructure.NET,
            initial_per_sqft=per_year("additional_rent", need("additional_rent")),
            escalation=additional_growth,
        )

    # ---- free rent --------------------------------------------------------
    free_rent = []
    for item in result.free_rent:
        if item.decision is Decision.ABSENT:
            continue
        start, duration = to_decimal(item.start_month), to_decimal(item.duration_months)
        if start is None or duration is None or start < 1 or duration < 1 \
                or start != start.to_integral_value() or duration != duration.to_integral_value():
            raise ConversionError(f"Free rent: start {item.start_month!r} and length "
                                  f"{item.duration_months!r} must be whole numbers of 1 or more.")
        if start > term_months:
            raise ConversionError(f"Free rent starting in month {start} is after the lease ends.")
        # The document counts months from 1; the Python model counts from 0.
        free_rent.append(FreeRentPeriod(start_month=int(start) - 1, duration_months=int(duration),
                                        abates=item.abates))

    # ---- TI allowance -----------------------------------------------------
    ti = None
    ti_amount = number("ti_allowance")
    if ti_amount is not None:
        per_area = ti_amount / rentable if basis("ti_allowance") == "lump_sum" else ti_amount
        ti = TenantImprovementAllowance(amount_per_sqft=per_area, draw_month=0)
        assumptions.append("TI allowance assumed paid at the start of the lease.")

    # ---- exits: break clause, lock-in ------------------------------------
    early_termination = None
    et_after = number("early_termination_after")
    if et_after is not None:
        earliest = whole_months("early_termination_after", et_after)
        if earliest >= term_months:
            raise ConversionError("The break clause starts after the lease has already ended.")
        penalty = number("early_termination_penalty")
        if penalty is None:
            penalty = Decimal("0")
            assumptions.append("No break-clause penalty stated: assumed none.")
        elif basis("early_termination_penalty") == "months_of_base_rent":
            year = earliest // 12 + 1
            monthly = escalation.rent_for_year(year, face_rent) * rentable / TWELVE
            penalty = penalty * monthly
        early_termination = EarlyTermination(earliest_month=earliest, penalty=penalty)

    lock_in = None
    lock_in_value = number("lock_in")
    if lock_in_value is not None:
        notice = number("lock_in_notice")
        if notice is None:
            assumptions.append("No notice period stated after the lock-in: assumed none.")
        lock_in = LockInPeriod(months=whole_months("lock_in", lock_in_value),
                               notice_months=0 if notice is None else whole_months("lock_in_notice", notice))
        if lock_in.months > term_months:
            raise ConversionError("The lock-in is longer than the lease.")

    # ---- security deposit -------------------------------------------------
    deposit = None
    deposit_value = number("security_deposit")
    if deposit_value is not None:
        if basis("security_deposit") == "months_of_base_rent":
            deposit_value = deposit_value * face_rent * rentable / TWELVE
        refundable = values.get("deposit_refundable")
        if refundable is None:
            raise ConversionError("Say whether the security deposit is refundable.")
        deposit = SecurityDeposit(amount=deposit_value, refundable=refundable == "yes",
                                  months_held=term_months)
        if refundable == "yes":
            assumptions.append("Security deposit assumed refunded when the lease ends.")

    option = LeaseOption(
        option_id=option_id,
        label=label or values.get("property_label") or result.source_file or option_id,
        currency=currency,
        area=area,
        term_months=term_months,
        face_rent_per_sqft_yr=face_rent,
        escalation=escalation,
        additional_rent=additional_rent,
        free_rent=tuple(free_rent),
        ti=ti,
        early_termination=early_termination,
        lock_in=lock_in,
        security_deposit=deposit,
        periods_per_year=periods_per_year,
    )
    return ConversionResult(option=option, assumptions=tuple(assumptions))


def _base_rent_escalation(kind: str, number, basis, term_months: int) -> EscalationSchedule:
    if kind == "none":
        return FixedPercentEscalation(annual_rate=Decimal("0"))
    amount = number("base_rent_escalation_amount")
    unit = basis("base_rent_escalation_amount")
    if kind == "fixed_percent":
        if unit != "percent":
            raise ConversionError("A fixed-percent increase must be given as a percent.")
        return FixedPercentEscalation(annual_rate=amount / HUNDRED)
    if kind == "fixed_step":
        if unit == "percent":
            raise ConversionError("A fixed-step increase must be an amount per unit of area, not a percent.")
        return FixedStepEscalation(annual_increase_per_sqft=amount * TWELVE if unit == "per_month" else amount)
    # periodic_percent: "15% every 3 years" becomes an explicit year-by-year
    # list: 0%, 0%, 15%, 0%, 0%, 15%, ... (rate i = growth from year i to i+1)
    if unit != "percent":
        raise ConversionError("A periodic increase must be given as a percent.")
    interval = number("base_rent_escalation_interval")
    if interval is None or interval < 1 or interval != interval.to_integral_value():
        raise ConversionError("The years between increases must be a whole number of 1 or more.")
    years = -(-term_months // 12)  # rounds UP: a 9.5-year lease has 10 lease years
    rates = tuple(amount / HUNDRED if year % int(interval) == 0 else Decimal("0") for year in range(1, years))
    return ExplicitEscalation(rate_per_year=rates)
