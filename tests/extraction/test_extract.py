import base64
from types import SimpleNamespace

import pytest

from truecost.extraction.extract import (
    SYSTEM_PROMPT, TOOL_NAME, ExtractionError, extract, parse_tool_input, tool_definition,
)
from truecost.extraction.fields import FIELD_SPECS, Confidence

from .conftest import ideal_answer


class FakeClient:
    """Stands in for anthropic.Anthropic(): records the request, returns a
    canned reply. Same shape as the real client: client.messages.create()."""

    def __init__(self, tool_input=None, stop_reason="tool_use", blocks=None):
        self.request = None
        self.messages = self
        if blocks is None:
            blocks = [SimpleNamespace(type="tool_use", name=TOOL_NAME, input=tool_input)]
        self._reply = SimpleNamespace(content=blocks, stop_reason=stop_reason)

    def create(self, **kwargs):
        self.request = kwargs
        return self._reply


def test_the_form_has_every_field_and_all_are_required():
    schema = tool_definition()["input_schema"]["properties"]["fields"]
    assert set(schema["properties"]) == {s.name for s in FIELD_SPECS}
    assert set(schema["required"]) == {s.name for s in FIELD_SPECS}


def test_numbers_are_requested_as_strings_never_json_numbers():
    rent = tool_definition()["input_schema"]["properties"]["fields"]["properties"]["face_rent"]
    assert rent["properties"]["value"]["type"] == ["string", "null"]


def test_request_sends_the_pdf_and_forces_the_form(sample_pdf):
    pdf = sample_pdf("king-st-net-offer.pdf")
    client = FakeClient(ideal_answer("king-st-net-offer.pdf"))
    extract(pdf, client=client, model="test-model")

    req = client.request
    assert req["model"] == "test-model"
    assert req["tool_choice"] == {"type": "tool", "name": TOOL_NAME}
    document = req["messages"][0]["content"][0]
    assert document["type"] == "document"
    assert base64.standard_b64decode(document["source"]["data"]) == pdf.read_bytes()


def test_prompt_forbids_calculation_and_recommendations():
    assert "never calculate" in SYSTEM_PROMPT.lower()
    assert "do not compare, rank, recommend" in SYSTEM_PROMPT.lower()


def test_parses_an_answer_into_fields(sample_pdf):
    client = FakeClient(ideal_answer("gurugram-term-sheet.pdf"))
    result = extract(sample_pdf("gurugram-term-sheet.pdf"), client=client, model="m")
    rent = result.fields["face_rent"]
    assert (rent.value, rent.basis, rent.stated) == ("125", "per_month", True)
    assert rent.confidence is Confidence.HIGH
    assert result.fields["ti_allowance"].stated is False
    assert result.source_file == "gurugram-term-sheet.pdf"


def test_a_not_stated_field_keeps_no_value_even_if_one_was_sent():
    answer = ideal_answer("king-st-net-offer.pdf")
    answer["fields"]["lock_in"] = {"status": "not_stated", "value": "36", "basis": "months",
                                   "confidence": "low", "quote": "x", "page": 1}
    f = parse_tool_input(answer).fields["lock_in"]
    assert (f.stated, f.value, f.quote) == (False, None, None)


def test_reply_without_the_form_is_an_error(sample_pdf):
    client = FakeClient(blocks=[SimpleNamespace(type="text", text="Here are the terms...")])
    with pytest.raises(ExtractionError, match="did not contain"):
        extract(sample_pdf("king-st-net-offer.pdf"), client=client)


def test_cut_off_reply_is_an_error(sample_pdf):
    client = FakeClient(ideal_answer("king-st-net-offer.pdf"), stop_reason="max_tokens")
    with pytest.raises(ExtractionError, match="cut off"):
        extract(sample_pdf("king-st-net-offer.pdf"), client=client)


def test_a_missing_field_is_an_error_not_a_silent_gap():
    answer = ideal_answer("king-st-net-offer.pdf")
    del answer["fields"]["term"]
    with pytest.raises(ExtractionError, match="term"):
        parse_tool_input(answer)


def test_a_garbled_answer_is_a_clear_error_not_a_crash():
    answer = ideal_answer("king-st-net-offer.pdf")
    answer["fields"]["term"]["confidence"] = "very sure"
    with pytest.raises(ExtractionError, match="malformed"):
        parse_tool_input(answer)
