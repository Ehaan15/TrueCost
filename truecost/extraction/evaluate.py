"""
Accuracy check: run the real extraction on the sample documents and score
it field by field against the answer key (samples/leases/expected.json).

This is separate from the unit tests on purpose: it calls the real API, so
it costs money and its result can vary run to run. Run it by hand when the
prompt or model changes:

    python -m truecost.extraction.evaluate

A field counts as correct when the AI agrees on whether it is stated at
all and, if stated, on the value (compared as exact numbers, so "30" and
"30.00" match) and the unit. The property name is free text, so only
"was it found" is scored for it.
"""
import json
import sys
from pathlib import Path

from .fields import SPECS_BY_NAME, Kind
from .verify import to_decimal

SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "leases"


def _same_value(name: str, got, want) -> bool:
    kind = SPECS_BY_NAME[name].kind
    if kind is Kind.TEXT:
        return True
    if kind is Kind.NUMBER:
        return to_decimal(str(got)) == to_decimal(str(want))
    return got == want


def score(extracted: dict, expected: dict) -> tuple[int, int, list[str]]:
    """Compare two filled-in forms. Returns (correct, total, mistakes)."""
    correct, total, mistakes = 0, 0, []
    for name, want in expected["fields"].items():
        got = extracted["fields"].get(name, {})
        total += 1
        want_stated = want["status"] == "stated"
        got_stated = got.get("status") == "stated" and got.get("value") is not None
        if want_stated != got_stated:
            mistakes.append(f"{name}: expected {'stated' if want_stated else 'not stated'}, got "
                            f"{'stated (' + str(got.get('value')) + ')' if got_stated else 'not stated'}")
        elif want_stated and not (_same_value(name, got["value"], want["value"])
                                  and got.get("basis") == want.get("basis")):
            mistakes.append(f"{name}: expected {want['value']} {want.get('basis') or ''}, "
                            f"got {got['value']} {got.get('basis') or ''}")
        else:
            correct += 1

    def key(item):
        return (to_decimal(item["start_month"]), to_decimal(item["duration_months"]), item["abates"])

    want_free = sorted(key(i) for i in expected["free_rent_periods"])
    got_free = sorted(key(i) for i in extracted.get("free_rent_periods", []))
    total += 1
    if want_free == got_free:
        correct += 1
    else:
        mistakes.append(f"free rent: expected {want_free}, got {got_free}")
    return correct, total, mistakes


class RecordingClient:
    """Passes the call through to the real API client and keeps the raw
    filled-in form, so it can be scored before any conversion."""

    def __init__(self, client):
        self._client = client
        self.messages = self  # extract() calls client.messages.create(...)
        self.last_form = None

    def create(self, **kwargs):
        response = self._client.messages.create(**kwargs)
        self.last_form = next(block.input for block in response.content
                              if getattr(block, "type", None) == "tool_use")
        return response


def main() -> int:
    import anthropic
    from dotenv import load_dotenv

    from .extract import DEFAULT_MODEL, extract

    load_dotenv()
    recorder = RecordingClient(anthropic.Anthropic())
    expected_all = json.loads((SAMPLES / "expected.json").read_text())
    grand_correct = grand_total = 0
    for file_name, expected in expected_all.items():
        extract(SAMPLES / file_name, client=recorder, model=DEFAULT_MODEL)
        correct, total, mistakes = score(recorder.last_form, expected)
        grand_correct += correct
        grand_total += total
        print(f"{file_name}: {correct}/{total} correct")
        for mistake in mistakes:
            print(f"   - {mistake}")
    print(f"\nOverall: {grand_correct}/{grand_total} ({100 * grand_correct / grand_total:.0f}%) with {DEFAULT_MODEL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
