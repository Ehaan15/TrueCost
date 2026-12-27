"""
The fields the AI is asked to fill in, described ONCE here and used
everywhere else: to build the form (tool schema) Claude must fill, to check
its answers, to drive the review screen, and to convert confirmed answers
into a LeaseOption.

Design rule (CLAUDE.md hard rule 1): the AI copies what the document SAYS,
in the document's own units. It never converts or calculates. "Rs 125 per
sq ft per month" is extracted as value "125" with basis "per_month";
convert.py does the x12 in tested Python. That is why most number fields
carry a `basis` - it records which unit the document used, so Python knows
what conversion to apply.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Kind(Enum):
    NUMBER = "number"  # a decimal number, sent as a STRING ("32.50") so it never becomes a float
    CHOICE = "choice"  # one of a fixed list of values
    TEXT = "text"


class Confidence(Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Decision(Enum):
    """What the human reviewer decided about a field. Every field starts
    PENDING, and convert.py refuses to build a LeaseOption while any field
    is still PENDING - that is how hard rule 2 is enforced in code."""

    PENDING = "pending"
    ACCEPTED = "accepted"  # the extracted value is correct
    EDITED = "edited"  # the reviewer typed a different value
    ABSENT = "absent"  # confirmed: this term is not in the lease (or doesn't apply)


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: Kind
    label: str  # short name for the review screen
    description: str  # what the AI is told this field means
    bases: tuple[str, ...] = ()  # allowed `basis` values; empty = this field has no basis
    choices: tuple[str, ...] = ()  # allowed values, for CHOICE fields
    required: bool = False  # True = a LeaseOption can't be built without it (when relevant)


FIELD_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec("property_label", Kind.TEXT, "Property",
              "Name or address of the premises, e.g. building and floor."),
    FieldSpec("currency", Kind.TEXT, "Currency",
              "ISO 4217 code of the money amounts, e.g. CAD, USD, INR. If the document only shows a "
              "symbol such as $ or Rs., infer the code from the location and use confidence medium.",
              required=True),
    FieldSpec("area_unit", Kind.CHOICE, "Area unit",
              "Unit the areas and per-area rents are measured in.",
              choices=("sqft", "sqm"), required=True),
    FieldSpec("rentable_area", Kind.NUMBER, "Rentable area",
              "Area the rent is charged on. Called rentable area in North America; in India the "
              "super built-up, super area or chargeable area.", required=True),
    FieldSpec("usable_area", Kind.NUMBER, "Usable area",
              "Area the tenant can actually use. Called usable area in North America; in India the "
              "carpet area.", required=True),
    FieldSpec("term", Kind.NUMBER, "Lease term",
              "Length of the lease, in the unit the document states.",
              bases=("years", "months"), required=True),
    FieldSpec("face_rent", Kind.NUMBER, "Base rent",
              "Base (net) rent per unit of area for the FIRST lease year, as written. For a gross "
              "lease, the quoted gross rent.", bases=("per_year", "per_month"), required=True),
    FieldSpec("payment_frequency", Kind.CHOICE, "Paid",
              "How often rent is paid.",
              choices=("monthly", "quarterly", "semi_annual", "annual"), required=True),
    FieldSpec("base_rent_escalation_type", Kind.CHOICE, "Rent increase type",
              "fixed_percent = the same percentage every year; fixed_step = the same amount per unit "
              "of area added every year; periodic_percent = a percentage increase every N years; "
              "none = the rent stays flat.",
              choices=("fixed_percent", "fixed_step", "periodic_percent", "none"), required=True),
    FieldSpec("base_rent_escalation_amount", Kind.NUMBER, "Rent increase",
              "The size of each base-rent increase, as written: a percentage, or an amount per unit "
              "of area.", bases=("percent", "per_year", "per_month"), required=True),
    FieldSpec("base_rent_escalation_interval", Kind.NUMBER, "Increase every",
              "For periodic_percent only: how many years between increases.",
              bases=("years",), required=True),
    FieldSpec("additional_rent_structure", Kind.CHOICE, "Lease structure",
              "net = operating costs, taxes, TMI or CAM are paid on top of base rent; "
              "full_service_gross = the quoted rent already includes them.",
              choices=("net", "full_service_gross"), required=True),
    FieldSpec("additional_rent", Kind.NUMBER, "Additional rent / TMI / CAM",
              "Net leases: the stated or estimated operating costs, taxes, TMI or CAM per unit of "
              "area for the first year.", bases=("per_year", "per_month"), required=True),
    FieldSpec("additional_rent_escalation", Kind.NUMBER, "Additional rent growth",
              "Stated annual growth rate of additional rent or operating costs.",
              bases=("percent",), required=True),
    FieldSpec("base_year_opex", Kind.NUMBER, "Base-year operating cost",
              "Gross leases only: the base-year operating cost per unit of area included in the "
              "gross rent, above which the tenant pays increases.", bases=("per_year", "per_month")),
    FieldSpec("ti_allowance", Kind.NUMBER, "TI allowance",
              "Tenant improvement (fit-out) allowance the landlord pays, per unit of area or as one "
              "total amount.", bases=("per_area", "lump_sum")),
    FieldSpec("early_termination_after", Kind.NUMBER, "Break clause from",
              "Earliest point after the lease starts at which the tenant may end the lease early "
              "under a termination (break) clause.", bases=("months", "years")),
    FieldSpec("early_termination_penalty", Kind.NUMBER, "Break penalty",
              "Fee the tenant pays to use the termination clause: an amount, or a number of months "
              "of base rent.", bases=("amount", "months_of_base_rent")),
    FieldSpec("lock_in", Kind.NUMBER, "Lock-in",
              "Minimum period the tenant is committed for (a lock-in period).",
              bases=("months", "years")),
    FieldSpec("lock_in_notice", Kind.NUMBER, "Notice after lock-in",
              "Notice the tenant must give to leave after the lock-in ends.", bases=("months",)),
    FieldSpec("security_deposit", Kind.NUMBER, "Security deposit",
              "Security deposit: an amount, or a number of months of base rent.",
              bases=("amount", "months_of_base_rent")),
    FieldSpec("deposit_refundable", Kind.CHOICE, "Deposit refundable",
              "Whether the security deposit is returned at the end of the lease.",
              choices=("yes", "no")),
)

SPECS_BY_NAME: dict[str, FieldSpec] = {s.name: s for s in FIELD_SPECS}


def relevant(name: str, values: dict[str, Optional[str]]) -> bool:
    """Whether a field applies, given the CHOICE answers already settled.
    `values` maps field name -> final value (None if absent). Irrelevant
    fields are skipped in review and ignored by convert.py - e.g. a flat
    lease has no escalation amount, and a gross lease has no separate TMI.
    """
    escalation_type = values.get("base_rent_escalation_type")
    structure = values.get("additional_rent_structure")
    if name == "base_rent_escalation_amount":
        return escalation_type not in (None, "none")
    if name == "base_rent_escalation_interval":
        return escalation_type == "periodic_percent"
    if name == "additional_rent":
        return structure != "full_service_gross"
    if name == "base_year_opex":
        return structure == "full_service_gross"
    if name == "early_termination_penalty":
        return values.get("early_termination_after") is not None
    if name == "lock_in_notice":
        return values.get("lock_in") is not None
    if name == "deposit_refundable":
        return values.get("security_deposit") is not None
    return True


# ---------------------------------------------------------------------------
# What the AI returned, and what the reviewer decided
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExtractedField:
    """One field as extracted, plus the checks and review decision on it.

    `value` and `basis` are kept as the AI returned them. If the reviewer
    edits the field, `value`/`basis` are replaced and `decision` becomes
    EDITED - the original AI answer is kept in `ai_value` so nothing is
    silently lost.
    """

    name: str
    stated: bool
    value: Optional[str]
    basis: Optional[str]
    confidence: Confidence
    quote: Optional[str]
    page: Optional[int]
    flags: tuple[str, ...] = ()
    decision: Decision = Decision.PENDING
    ai_value: Optional[str] = None


@dataclass(frozen=True)
class FreeRentItem:
    """One rent-free window. `start_month` is the 1-based month number as
    the document writes it ("months 61 and 62" -> start "61"); convert.py
    turns it into the 0-based index the Python model uses."""

    start_month: str
    duration_months: str
    abates: str  # "base" = base rent only; "gross" = base and additional rent
    confidence: Confidence
    quote: Optional[str]
    page: Optional[int]
    flags: tuple[str, ...] = ()
    decision: Decision = Decision.PENDING


@dataclass(frozen=True)
class ExtractionResult:
    fields: dict[str, ExtractedField]
    free_rent: tuple[FreeRentItem, ...] = ()
    # The free-rent LIST also needs a decision: "the AI found none" must be
    # confirmed by the reviewer just like any other field.
    free_rent_reviewed: bool = False
    source_file: str = ""
    model: str = ""
    document_flags: tuple[str, ...] = field(default=())
