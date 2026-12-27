"""
The terminal review screen: every extracted field is shown with its
confidence, source quote, page and any warning flags, and the reviewer
accepts, edits, or marks it as not in the lease (hard rule 2).

`ask` and `say` are passed in (they default to input() and print()) so
tests can feed scripted answers and capture the output - the same
dependency-injection idea as the API client in extract.py.
"""
from dataclasses import replace
from typing import Callable

from .fields import FIELD_SPECS, Confidence, Decision, ExtractedField, ExtractionResult, FreeRentItem, Kind, relevant
from .verify import to_decimal

Ask = Callable[[str], str]
Say = Callable[[str], None]


def run_review(result: ExtractionResult, ask: Ask = input, say: Say = print) -> ExtractionResult:
    say(f"\nReviewing {result.source_file or 'document'} - extracted by {result.model or 'AI'}")
    say("Nothing is used in a calculation until you confirm it here.")
    for flag in result.document_flags:
        say(f"  ! {flag}")

    fields = dict(result.fields)
    for spec in FIELD_SPECS:
        values = {n: (None if f.decision is Decision.ABSENT else f.value) for n, f in fields.items()}
        f = fields[spec.name]
        if not relevant(spec.name, values):
            fields[spec.name] = replace(f, decision=Decision.ABSENT)  # doesn't apply to this lease
            continue
        fields[spec.name] = _review_field(spec, f, ask, say)

    free_rent = _review_free_rent(result.free_rent, ask, say)
    return replace(result, fields=fields, free_rent=free_rent, free_rent_reviewed=True)


def _show(spec, f: ExtractedField, say: Say) -> None:
    say("")
    if f.stated:
        unit = f" ({f.basis})" if f.basis else ""
        say(f"{spec.label}: {f.value}{unit}   [{f.confidence.value} confidence, page {f.page}]")
        if f.quote:
            say(f'   "{f.quote}"')
    else:
        say(f"{spec.label}: NOT FOUND in the document" + ("  (required)" if spec.required else ""))
    for flag in f.flags:
        say(f"   ! {flag}")


def _review_field(spec, f: ExtractedField, ask: Ask, say: Say) -> ExtractedField:
    _show(spec, f, say)
    while True:
        if f.stated:
            choice = ask("   Enter = correct, e = edit, n = not in this lease: ").strip().lower()
            if choice == "":
                return replace(f, decision=Decision.ACCEPTED)
        elif spec.required:
            say("   This is needed for the calculation - please enter it.")
            choice = "e"
        else:
            choice = ask("   Enter = confirm not in this lease, e = enter a value: ").strip().lower()
            if choice == "":
                return replace(f, decision=Decision.ABSENT)

        if choice == "n" and not spec.required:
            return replace(f, decision=Decision.ABSENT)
        if choice == "n":
            say("   This field is required for the calculation.")
            continue
        if choice == "e":
            edited = _ask_value(spec, ask, say)
            if edited is not None:
                value, basis = edited
                return replace(f, value=value, basis=basis, decision=Decision.EDITED)
            continue
        say("   Please press Enter, or type e or n.")


def _ask_value(spec, ask: Ask, say: Say):
    """Ask for a new value (and unit, if the field has one) and validate
    it. Returns (value, basis), or None to go back to the field prompt."""
    if spec.kind is Kind.CHOICE:
        hint = f" ({' / '.join(spec.choices)})"
    elif spec.kind is Kind.NUMBER:
        hint = " (a number, no symbols or commas)"
    else:
        hint = ""
    value = ask(f"   New value{hint}: ").strip()
    if spec.kind is Kind.CHOICE and value not in spec.choices:
        say(f"   Must be one of: {', '.join(spec.choices)}")
        return None
    if spec.kind is Kind.NUMBER and (to_decimal(value) is None or "," in value):
        say("   That isn't a plain number.")
        return None
    if spec.kind is Kind.TEXT and not value:
        say("   Please type something, or go back and choose n.")
        return None
    basis = None
    if spec.bases:
        basis = spec.bases[0] if len(spec.bases) == 1 else ask(f"   Unit ({' / '.join(spec.bases)}): ").strip()
        if basis not in spec.bases:
            say(f"   Unit must be one of: {', '.join(spec.bases)}")
            return None
    return value, basis


def _review_free_rent(items: tuple[FreeRentItem, ...], ask: Ask, say: Say) -> tuple[FreeRentItem, ...]:
    say("\nFree rent periods")
    if not items:
        say("   None found in the document.")
    reviewed = []
    for item in items:
        say(f"   Months {item.start_month} to {int(to_decimal(item.start_month) or 0) + int(to_decimal(item.duration_months) or 0) - 1}"
            f" free ({item.abates} rent)   [{item.confidence.value} confidence, page {item.page}]")
        if item.quote:
            say(f'      "{item.quote}"')
        for flag in item.flags:
            say(f"      ! {flag}")
        while True:
            choice = ask("   Enter = correct, d = delete: ").strip().lower()
            if choice in ("", "d"):
                reviewed.append(replace(item, decision=Decision.ACCEPTED if choice == "" else Decision.ABSENT))
                break
            say("   Please press Enter or type d.")
    while ask("   a = add a free-rent period the AI missed, Enter = done: ").strip().lower() == "a":
        added = _ask_free_rent(ask, say)
        if added is not None:
            reviewed.append(added)
    return tuple(reviewed)


def _ask_free_rent(ask: Ask, say: Say):
    start = ask("      First free month (1 = first month of the lease): ").strip()
    duration = ask("      Number of free months: ").strip()
    abates = ask("      Free rent covers (base / gross): ").strip()
    numbers = [to_decimal(start), to_decimal(duration)]
    if any(n is None or n < 1 or n != n.to_integral_value() for n in numbers) or abates not in ("base", "gross"):
        say("      Not added: months must be whole numbers of 1 or more, and cover must be base or gross.")
        return None
    return FreeRentItem(start_month=start, duration_months=duration, abates=abates,
                        confidence=Confidence.HIGH, quote=None, page=None, decision=Decision.EDITED)
