"""Shared helpers for the extraction tests. The "ideal answers" are the
answer key in samples/leases/expected.json: what a perfect AI would send
back for each sample document. They are hand-written, not recorded API
replies - that's what lets every test run free and give the same result
every time."""
import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest

from truecost.extraction.extract import parse_tool_input
from truecost.extraction.fields import Decision

SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "leases"
EXPECTED = json.loads((SAMPLES / "expected.json").read_text())


def ideal_answer(file_name: str) -> dict:
    return copy.deepcopy(EXPECTED[file_name])  # a copy, so a test can change it safely


def reviewed(answer: dict, **edits) -> "ExtractionResult":
    """Parse an answer and mark every field as reviewed, the way a person
    pressing Enter on everything would: stated fields ACCEPTED, missing ones
    ABSENT, free rent accepted. `edits` sets name=(value, basis) as EDITED."""
    result = parse_tool_input(answer, source_file="test.pdf")
    fields = {}
    for name, f in result.fields.items():
        if name in edits:
            value, basis = edits[name]
            fields[name] = replace(f, value=value, basis=basis, decision=Decision.EDITED)
        else:
            fields[name] = replace(f, decision=Decision.ACCEPTED if f.stated else Decision.ABSENT)
    free_rent = tuple(replace(i, decision=Decision.ACCEPTED) for i in result.free_rent)
    return replace(result, fields=fields, free_rent=free_rent, free_rent_reviewed=True)


@pytest.fixture
def sample_pdf():
    return lambda name: SAMPLES / name
