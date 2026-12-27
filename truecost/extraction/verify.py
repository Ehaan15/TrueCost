"""
Deterministic checks on what the AI extracted, run BEFORE the human review
so problems are flagged on screen next to the field.

The most important check: the AI's quote must really appear in the PDF,
and the value must really appear in the quote. An AI can "hallucinate" -
produce a plausible number the document never says. If the number isn't in
the document's own words, the field is flagged. This is cheap, exact and
needs no AI. Rejected alternative: asking the AI to double-check itself,
which is slower, costs money, and can repeat the same mistake.
"""
import re
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .fields import SPECS_BY_NAME, Confidence, ExtractionResult, Kind

_NUMBER_IN_TEXT = re.compile(r"\d[\d,]*(?:\.\d+)?")


def document_pages(pdf_path: str | Path) -> list[str]:
    """The text of each page. A scanned PDF (pictures of pages) has no text
    layer, so its pages come back as empty strings."""
    from pypdf import PdfReader  # imported here so the rest of the module works without pypdf

    return [page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages]


def normalise(text: str) -> str:
    """Lower-case, straighten curly quotes and dashes, and collapse all
    whitespace - PDF text extraction often breaks lines mid-sentence."""
    text = text.lower()
    for fancy, plain in (("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'),
                         ("\u2013", "-"), ("\u2014", "-"), ("\u00a0", " ")):
        text = text.replace(fancy, plain)
    return re.sub(r"\s+", " ", text).strip()


def to_decimal(value: str) -> Decimal | None:
    """Parse a number string exactly. Commas are tolerated; anything else
    that isn't a plain number returns None."""
    try:
        return Decimal(value.replace(",", "").strip())
    except (InvalidOperation, AttributeError):
        return None


def numbers_in(text: str) -> set[Decimal]:
    return {d for d in (to_decimal(m) for m in _NUMBER_IN_TEXT.findall(text)) if d is not None}


def check(result: ExtractionResult, pages: list[str]) -> ExtractionResult:
    """Return a copy of `result` with flags added to every field that
    needs a closer look."""
    norm_pages = [normalise(p) for p in pages]
    scanned = not any(norm_pages)
    document_flags = ("Scanned document: quotes can't be checked automatically - "
                      "compare each field with the PDF yourself.",) if scanned else ()

    new_fields = {}
    for name, f in result.fields.items():
        spec = SPECS_BY_NAME[name]
        flags = list(f.flags)
        if f.stated:
            if spec.kind is Kind.NUMBER and to_decimal(f.value) is None:
                flags.append(f"{f.value!r} is not a valid number.")
            if spec.kind is Kind.CHOICE and f.value not in spec.choices:
                flags.append(f"{f.value!r} is not one of the allowed values {spec.choices}.")
            if spec.bases and f.basis not in spec.bases:
                flags.append(f"Unit/basis {f.basis!r} is missing or not allowed.")
            flags += _quote_flags(f.quote, f.page, norm_pages, scanned)
            if spec.kind is Kind.NUMBER and f.quote and to_decimal(f.value) is not None:
                if to_decimal(f.value) not in numbers_in(f.quote):
                    flags.append("The value doesn't appear as a number in the quote "
                                 "(it may be written in words) - check it.")
        if f.confidence is Confidence.LOW:
            flags.append("The AI marked this LOW confidence.")
        new_fields[name] = replace(f, flags=tuple(flags))

    new_free_rent = []
    for item in result.free_rent:
        flags = list(item.flags) + _quote_flags(item.quote, item.page, norm_pages, scanned)
        for label, raw in (("start month", item.start_month), ("duration", item.duration_months)):
            number = to_decimal(raw)
            if number is None or number != number.to_integral_value() or number < 1:
                flags.append(f"Free-rent {label} {raw!r} must be a whole number of 1 or more.")
        if item.confidence is Confidence.LOW:
            flags.append("The AI marked this LOW confidence.")
        new_free_rent.append(replace(item, flags=tuple(flags)))

    return replace(result, fields=new_fields, free_rent=tuple(new_free_rent),
                   document_flags=result.document_flags + document_flags)


def _quote_flags(quote, page, norm_pages: list[str], scanned: bool) -> list[str]:
    if not quote:
        return ["No source quote given - check this against the document."]
    if scanned:
        return []  # reported once for the whole document instead
    q = normalise(quote)
    found_on = [i + 1 for i, text in enumerate(norm_pages) if q in text]
    if not found_on:
        return ["The quote was NOT found in the document - the AI may have paraphrased or "
                "invented it. Check carefully."]
    if page not in found_on:
        return [f"Quote is on page {found_on[0]}, not page {page}."]
    return []
