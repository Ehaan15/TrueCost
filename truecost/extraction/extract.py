"""
Sends a lease PDF to the Claude API and turns its answer into an
ExtractionResult. This is the ONLY file in the project that talks to the
AI, and all it asks for is a copy of what the document says.

How the answer is kept structured: we give Claude a "tool" whose input is
our form (built from FIELD_SPECS) and FORCE it to call that tool
(tool_choice). Its reply is then a JSON object matching the form, not free
text we'd have to parse. Rejected alternative: asking for JSON in plain
text, which can come back malformed or wrapped in commentary.
"""
import base64
import os
from pathlib import Path
from typing import Any, Optional

from .fields import (
    FIELD_SPECS,
    Confidence,
    ExtractedField,
    ExtractionResult,
    FreeRentItem,
    Kind,
)

TOOL_NAME = "record_lease_terms"
# Which Claude model to use. Read from the environment so it can be changed
# without editing code (e.g. a cheaper model for bulk tests).
DEFAULT_MODEL = os.environ.get("TRUECOST_MODEL", "claude-sonnet-5-5")
NUMBER_PATTERN = r"^[0-9]+(\.[0-9]+)?$"

SYSTEM_PROMPT = """You extract commercial lease terms from a document into a fixed form, by calling the record_lease_terms tool.

Rules:
1. Copy, never calculate. Record each number exactly as the document states it, in the document's own units, and choose the basis that matches the wording. Do not convert years to months, monthly amounts to annual, percentages to decimals, or a total into a per-area amount. If a document writes "Ten (10) years", the value is "10" with basis "years".
2. Numbers are strings of digits with an optional decimal point, such as "32.50" or "10000". No currency symbols, commas, spaces or units.
3. If the document does not state a term, set status to "not_stated" and value, basis, quote and page to null. Never fill a gap with a typical, assumed or market value.
4. quote is copied word for word from the document, at most about 30 words, and contains the words that state the value. page is the 1-based page number where it appears.
5. confidence: "high" = stated explicitly and unambiguously; "medium" = stated, but you had to interpret the wording, or the text is unclear; "low" = inferred, or the passage is hard to read.
6. Record terms only. Do not compare, rank, recommend, or comment on whether the terms are good."""


class ExtractionError(Exception):
    """The API answered, but not with a usable filled-in form."""


# ---------------------------------------------------------------------------
# The form (tool input schema), built from FIELD_SPECS
# ---------------------------------------------------------------------------


def _value_schema(spec) -> dict:
    if spec.kind is Kind.CHOICE:
        return {"type": ["string", "null"], "enum": [*spec.choices, None]}
    if spec.kind is Kind.NUMBER:
        return {"type": ["string", "null"], "pattern": NUMBER_PATTERN}
    return {"type": ["string", "null"]}


def _field_schema(spec) -> dict:
    properties = {
        "status": {"type": "string", "enum": ["stated", "not_stated"]},
        "value": _value_schema(spec),
        "confidence": {"type": "string", "enum": [c.value for c in Confidence]},
        "quote": {"type": ["string", "null"]},
        "page": {"type": ["integer", "null"]},
    }
    if spec.bases:
        properties["basis"] = {"type": ["string", "null"], "enum": [*spec.bases, None]}
    return {
        "type": "object",
        "description": spec.description,
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def tool_definition() -> dict:
    free_rent_item = {
        "type": "object",
        "properties": {
            "start_month": {"type": "string", "pattern": NUMBER_PATTERN,
                            "description": "First rent-free month as the document numbers it (month 1 = first month of the term)."},
            "duration_months": {"type": "string", "pattern": NUMBER_PATTERN},
            "abates": {"type": "string", "enum": ["base", "gross"],
                       "description": "base = base rent only is free; gross = base and additional rent are both free."},
            "confidence": {"type": "string", "enum": [c.value for c in Confidence]},
            "quote": {"type": "string"},
            "page": {"type": ["integer", "null"]},
        },
        "required": ["start_month", "duration_months", "abates", "confidence", "quote", "page"],
        "additionalProperties": False,
    }
    return {
        "name": TOOL_NAME,
        "description": "Record the lease terms stated in the document.",
        "input_schema": {
            "type": "object",
            "properties": {
                "fields": {
                    "type": "object",
                    "properties": {spec.name: _field_schema(spec) for spec in FIELD_SPECS},
                    "required": [spec.name for spec in FIELD_SPECS],
                    "additionalProperties": False,
                },
                "free_rent_periods": {
                    "type": "array",
                    "description": "Every rent-free or rent-abated period, upfront or mid-term. Empty if none.",
                    "items": free_rent_item,
                },
            },
            "required": ["fields", "free_rent_periods"],
            "additionalProperties": False,
        },
    }


# ---------------------------------------------------------------------------
# Calling the API
# ---------------------------------------------------------------------------


def extract(pdf_path: str | Path, *, client: Any, model: Optional[str] = None,
            max_tokens: int = 8000) -> ExtractionResult:
    """Send the PDF to Claude and parse its filled-in form.

    `client` is passed in rather than created here (dependency injection):
    the real program passes anthropic.Anthropic(), and tests pass a fake
    that returns a saved answer - so tests never call the real API.
    """
    pdf_path = Path(pdf_path)
    model = model or DEFAULT_MODEL
    data = base64.standard_b64encode(pdf_path.read_bytes()).decode("ascii")

    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=SYSTEM_PROMPT,
        tools=[tool_definition()],
        tool_choice={"type": "tool", "name": TOOL_NAME},
        messages=[{
            "role": "user",
            "content": [
                {"type": "document",
                 "source": {"type": "base64", "media_type": "application/pdf", "data": data}},
                {"type": "text", "text": "Record the lease terms stated in this document."},
            ],
        }],
    )

    if getattr(response, "stop_reason", None) == "max_tokens":
        raise ExtractionError("The answer was cut off before the form was complete (max_tokens reached).")
    tool_input = next((block.input for block in response.content
                       if getattr(block, "type", None) == "tool_use" and block.name == TOOL_NAME), None)
    if tool_input is None:
        raise ExtractionError("The API reply did not contain the filled-in form.")
    return parse_tool_input(tool_input, source_file=pdf_path.name, model=model)


def parse_tool_input(tool_input: dict, *, source_file: str = "", model: str = "") -> ExtractionResult:
    """Turn the tool's JSON answer into an ExtractionResult. Deliberately
    strict: a missing field is an error, not a silent gap."""
    try:
        return _parse(tool_input, source_file, model)
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, ExtractionError):
            raise
        raise ExtractionError(f"The form came back malformed: {exc!r}") from exc


def _parse(tool_input: dict, source_file: str, model: str) -> ExtractionResult:
    try:
        raw_fields = tool_input["fields"]
        raw_free_rent = tool_input["free_rent_periods"]
    except (KeyError, TypeError) as exc:
        raise ExtractionError(f"The form is missing its {exc} section.") from exc

    fields: dict[str, ExtractedField] = {}
    for spec in FIELD_SPECS:
        raw = raw_fields.get(spec.name)
        if raw is None:
            raise ExtractionError(f"The form is missing the field {spec.name!r}.")
        stated = raw.get("status") == "stated" and raw.get("value") is not None
        value = raw.get("value") if stated else None
        fields[spec.name] = ExtractedField(
            name=spec.name,
            stated=stated,
            value=value,
            basis=raw.get("basis") if stated else None,
            confidence=Confidence(raw.get("confidence", "low")),
            quote=raw.get("quote") if stated else None,
            page=raw.get("page") if stated else None,
            ai_value=value,
        )

    free_rent = tuple(
        FreeRentItem(
            start_month=item["start_month"],
            duration_months=item["duration_months"],
            abates=item["abates"],
            confidence=Confidence(item.get("confidence", "low")),
            quote=item.get("quote"),
            page=item.get("page"),
        )
        for item in raw_free_rent
    )
    return ExtractionResult(fields=fields, free_rent=free_rent, source_file=source_file, model=model)
