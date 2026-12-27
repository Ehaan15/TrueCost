import pytest

from truecost.extraction.extract import parse_tool_input
from truecost.extraction.verify import check, document_pages, normalise

from .conftest import ideal_answer

TEXT_SAMPLES = ["king-st-net-offer.pdf", "bay-st-gross-term-sheet.pdf", "gurugram-term-sheet.pdf"]


def _checked(answer, pdf):
    return check(parse_tool_input(answer), document_pages(pdf))


@pytest.mark.parametrize("name", TEXT_SAMPLES)
def test_correct_answers_raise_no_flags(name, sample_pdf):
    result = _checked(ideal_answer(name), sample_pdf(name))
    assert {k: f.flags for k, f in result.fields.items() if f.flags} == {}
    assert result.document_flags == ()


def test_scanned_pdf_gets_one_document_warning(sample_pdf):
    name = "gurugram-term-sheet-scanned.pdf"
    result = _checked(ideal_answer(name), sample_pdf(name))
    assert len(result.document_flags) == 1 and "Scanned" in result.document_flags[0]


def test_invented_quote_is_flagged(sample_pdf):
    answer = ideal_answer("king-st-net-offer.pdf")
    answer["fields"]["face_rent"]["quote"] = "Basic Rent is $28.00 per square foot"
    answer["fields"]["face_rent"]["value"] = "28.00"
    flags = _checked(answer, sample_pdf("king-st-net-offer.pdf")).fields["face_rent"].flags
    assert any("NOT found" in f for f in flags)


def test_value_missing_from_its_own_quote_is_flagged(sample_pdf):
    answer = ideal_answer("king-st-net-offer.pdf")
    answer["fields"]["rentable_area"]["value"] = "12000"  # quote says 10,000
    flags = _checked(answer, sample_pdf("king-st-net-offer.pdf")).fields["rentable_area"].flags
    assert any("doesn't appear" in f for f in flags)


def test_commas_in_the_document_still_match():
    # value "10000", quote "10,000" - covered by the ideal answers, checked directly here
    from truecost.extraction.verify import numbers_in
    from decimal import Decimal
    assert Decimal("10000") in numbers_in("is 10,000 square feet")


def test_wrong_page_is_flagged(sample_pdf):
    answer = ideal_answer("king-st-net-offer.pdf")
    answer["fields"]["term"]["page"] = 3
    flags = _checked(answer, sample_pdf("king-st-net-offer.pdf")).fields["term"].flags
    assert flags == ("Quote is on page 1, not page 3.",)


def test_low_confidence_and_bad_choice_are_flagged(sample_pdf):
    answer = ideal_answer("king-st-net-offer.pdf")
    answer["fields"]["payment_frequency"].update(value="fortnightly", confidence="low")
    flags = _checked(answer, sample_pdf("king-st-net-offer.pdf")).fields["payment_frequency"].flags
    assert any("not one of the allowed" in f for f in flags)
    assert any("LOW confidence" in f for f in flags)


def test_normalise_handles_line_breaks_and_curly_quotes():
    assert normalise("Tenant\u2019s  Work,\nsigned") == "tenant's work, signed"
