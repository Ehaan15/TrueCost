from truecost.extraction.convert import build_lease_option
from truecost.extraction.extract import parse_tool_input
from truecost.extraction.fields import Decision
from truecost.extraction.review import run_review

from .conftest import ideal_answer


class Console:
    """Plays the reviewer: answers each prompt from a rule, and records
    everything printed. `answer(field_label, prompt)` decides the reply;
    the current field is the last heading printed before the prompt."""

    def __init__(self, answer):
        self.answer = answer
        self.lines = []
        self.current = None

    def say(self, line):
        self.lines.append(line)
        heading = line.lstrip("\n")
        if heading and not heading.startswith(" "):  # field headings aren't indented
            self.current = heading.split(":")[0]

    def ask(self, prompt):
        self.lines.append(prompt)
        return self.answer(self.current, prompt)


def _review(file_name, answer):
    console = Console(answer)
    result = run_review(parse_tool_input(ideal_answer(file_name), source_file=file_name),
                        ask=console.ask, say=console.say)
    return result, console


def test_pressing_enter_on_everything_accepts_stated_and_confirms_missing():
    result, console = _review("king-st-net-offer.pdf", lambda field, prompt: "")
    assert result.fields["face_rent"].decision is Decision.ACCEPTED
    assert result.fields["lock_in"].decision is Decision.ABSENT
    assert result.free_rent_reviewed and all(i.decision is Decision.ACCEPTED for i in result.free_rent)
    build_lease_option(result, option_id="A")  # fully reviewed, so this works
    assert any('"$30.00 per square foot' in line for line in console.lines)  # quote shown
    assert any("[high confidence, page 1]" in line for line in console.lines)  # confidence shown


def test_a_required_field_missing_from_the_document_must_be_entered():
    def answer(field, prompt):
        return "3" if field == "Additional rent growth" and "New value" in prompt else ""
    result, console = _review("bay-st-gross-term-sheet.pdf", answer)
    f = result.fields["additional_rent_escalation"]
    assert (f.value, f.basis, f.decision) == ("3", "percent", Decision.EDITED)
    assert any("Additional rent growth: NOT FOUND" in line for line in console.lines)


def test_editing_a_value_keeps_the_original_ai_answer():
    def answer(field, prompt):
        if field == "Base rent":
            for start, reply in (("Enter", "e"), ("New value", "31.50"), ("Unit", "per_year")):
                if prompt.strip().startswith(start):
                    return reply
        return ""
    result, _ = _review("king-st-net-offer.pdf", answer)
    f = result.fields["face_rent"]
    assert (f.value, f.ai_value, f.decision) == ("31.50", "30.00", Decision.EDITED)


def test_bad_input_is_rejected_and_asked_again():
    replies = iter(["e", "thirty", "e", "31", "per_year"])
    def answer(field, prompt):
        return next(replies) if field == "Base rent" else ""
    result, console = _review("king-st-net-offer.pdf", answer)
    assert any("isn't a plain number" in line for line in console.lines)
    assert result.fields["face_rent"].value == "31"


def test_a_required_field_cannot_be_marked_not_in_lease():
    replies = iter(["n", ""])
    def answer(field, prompt):
        return next(replies) if field == "Lease term" else ""
    result, console = _review("king-st-net-offer.pdf", answer)
    assert any("required for the calculation" in line for line in console.lines)
    assert result.fields["term"].decision is Decision.ACCEPTED


def test_free_rent_can_be_deleted_and_a_missed_period_added():
    replies = iter(["d", "", "a", "13", "1", "base", ""])
    def answer(field, prompt):
        return next(replies) if field == "Free rent periods" else ""
    result, _ = _review("king-st-net-offer.pdf", answer)
    decisions = [(i.start_month, i.decision) for i in result.free_rent]
    assert decisions == [("1", Decision.ABSENT), ("61", Decision.ACCEPTED), ("13", Decision.EDITED)]


def test_fields_that_do_not_apply_are_skipped():
    result, console = _review("king-st-net-offer.pdf", lambda field, prompt: "")
    # flat structure: King St is net, so no base-year opex question is asked
    assert not any(line.startswith("Base-year operating cost") for line in console.lines)
    assert result.fields["base_year_opex"].decision is Decision.ABSENT
