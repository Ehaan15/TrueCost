from truecost.extraction.evaluate import score

from .conftest import ideal_answer


def test_a_perfect_answer_scores_full_marks():
    expected = ideal_answer("king-st-net-offer.pdf")
    correct, total, mistakes = score(ideal_answer("king-st-net-offer.pdf"), expected)
    assert (correct, mistakes) == (total, [])


def test_mistakes_are_counted_and_described():
    expected = ideal_answer("king-st-net-offer.pdf")
    got = ideal_answer("king-st-net-offer.pdf")
    got["fields"]["face_rent"]["value"] = "30"  # same number, written differently: still correct
    got["fields"]["term"]["basis"] = "months"  # wrong unit
    got["fields"]["ti_allowance"]["status"] = "not_stated"  # missed
    got["free_rent_periods"] = got["free_rent_periods"][:1]  # missed the mid-term period
    correct, total, mistakes = score(got, expected)
    assert total - correct == 3
    assert any(m.startswith("term:") for m in mistakes)
    assert any(m.startswith("ti_allowance:") for m in mistakes)
    assert any(m.startswith("free rent:") for m in mistakes)
