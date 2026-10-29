from decimal import Decimal as D

from truecost.core.explain import render_flip_summary
from truecost.core.sensitivity import FlipPoint, FlipSearchResult, SensitivityParam

PARAM = SensitivityParam(name="exit_month", unit="months", apply=lambda ctx, v: ctx)


def test_no_flip_message_uses_the_result_note():
    result = FlipSearchResult(
        param_name="exit_month",
        checked_range=(D("0"), D("60")),
        coarse_steps=10,
        flips=(),
        non_monotonic=False,
        note="No flip found: Option A led throughout [0, 60].",
    )
    assert "Option A led throughout" in render_flip_summary(result, PARAM)


def test_single_flip_message_matches_the_spec_example():
    flip = FlipPoint(param_value=D("47"), from_leader_id="Option A", to_leader_id="Option B")
    result = FlipSearchResult(
        param_name="exit_month", checked_range=(D("0"), D("60")), coarse_steps=10, flips=(flip,), non_monotonic=False, note="..."
    )
    text = render_flip_summary(result, PARAM)
    assert text == "Option A wins unless exit_month reaches 47 months, at which point Option B wins."


def test_multiple_flips_message_lists_each_one_and_warns():
    flips = (
        FlipPoint(param_value=D("3"), from_leader_id="A", to_leader_id="B"),
        FlipPoint(param_value=D("7"), from_leader_id="B", to_leader_id="A"),
    )
    result = FlipSearchResult(
        param_name="v",
        checked_range=(D("0"), D("10")),
        coarse_steps=20,
        flips=flips,
        non_monotonic=True,
        note="2 flips found - not monotonic",
    )
    text = render_flip_summary(result, PARAM)
    assert "not monotonic" in text
    assert "A -> B" in text
    assert "B -> A" in text
