"""
These tests demonstrate the tool's actual thesis end-to-end: the broker
number and the NPV number can disagree on the winner, and sensitivity can
find exactly where a ranking flips - all at REALISTIC inputs (5-12%
discount rates), not contrived extremes. Every number here was verified by
running the code before being written into an assertion, not derived by
hand and assumed correct.
"""
from decimal import Decimal as D

import pytest

from truecost.core.flexibility import annotate_flexibility
from truecost.core.ranking import rank
from truecost.core.sensitivity import ScoringContext, find_flips
from truecost.leases import params
from truecost.leases.score import score_all, score_from_context
from truecost.leases.terms import EarlyTermination, FreeRentPeriod, LockInPeriod


# --- Broker number blind to concession timing; NPV is not ------------------


@pytest.mark.parametrize("rate", ["0.05", "0.07", "0.08", "0.10", "0.12"])
def test_broker_number_treats_free_rent_timing_as_irrelevant_but_npv_does_not(lease_factory, rate):
    """Two otherwise-identical leases, same face rent, same 6 months of
    free rent - one upfront, one in year 4. With flat (0%) escalation the
    broker number can't tell them apart, because it's an undiscounted
    total. NPV can, because a dollar of free rent delivered later is worth
    less today."""
    upfront = lease_factory(
        option_id="upfront", label="Upfront concession", free_rent=(FreeRentPeriod(start_month=0, duration_months=6),)
    )
    year_four = lease_factory(
        option_id="year_four", label="Year-4 concession", free_rent=(FreeRentPeriod(start_month=42, duration_months=6),)
    )

    scored = score_all([upfront, year_four], D(rate))
    broker = {s.option_id: s.metrics["average_effective_net_rent"].value for s in scored}
    levelized = {s.option_id: s.metrics["levelized_occupancy_cost"].value for s in scored}

    assert broker["upfront"] == broker["year_four"]  # broker number can't tell them apart
    assert levelized["upfront"] < levelized["year_four"]  # NPV correctly prefers the earlier concession


@pytest.mark.parametrize("rate", ["0.05", "0.07", "0.08", "0.10", "0.12"])
def test_small_realistic_premium_produces_a_genuine_rank_flip(lease_factory, rate):
    """A tiny, realistic rent premium (9 cents/sqft/yr, under 0.5%) for the
    upfront concession is enough to flip the ranking at every rate from
    5% to 12%: the broker number prefers the nominally cheaper year-4
    option; NPV prefers the upfront one because its concession is worth
    more once discounted."""
    upfront = lease_factory(
        option_id="upfront",
        label="Upfront concession",
        face_rent_per_sqft_yr=D("20.10"),
        free_rent=(FreeRentPeriod(start_month=0, duration_months=6),),
    )
    year_four = lease_factory(
        option_id="year_four",
        label="Year-4 concession",
        face_rent_per_sqft_yr=D("20.00"),
        free_rent=(FreeRentPeriod(start_month=42, duration_months=6),),
    )

    scored = score_all([upfront, year_four], D(rate))
    broker_winner = rank(scored, "average_effective_net_rent").ranked[0].scored.option_id
    npv_winner = rank(scored, "levelized_occupancy_cost").ranked[0].scored.option_id

    assert broker_winner == "year_four"
    assert npv_winner == "upfront"


# --- Exit-month sensitivity: the spec's own example -------------------------


def test_exit_month_sensitivity_finds_where_the_ranking_flips(lease_factory):
    """Option A: cheaper face rent, no break clause at all (Case C - if
    forced out early, the tenant is liable for the full remaining term
    regardless, so leaving early buys nothing). Option B: slightly higher
    rent, but a break clause at month 24 with a real penalty - a bad deal
    if the tenant stays close to the full term, a good deal if the tenant
    leaves early enough that the penalty beats the rent it replaces.

    At an 8% discount rate this produces exactly the shape of the spec's
    example: "Option A wins unless the tenant exits before [a given point],
    at which point Option B wins" - found by find_flips, not assumed.
    """
    option_a = lease_factory(option_id="A", label="Option A", term_months=60, face_rent_per_sqft_yr=D("18"))
    option_b = lease_factory(
        option_id="B",
        label="Option B",
        term_months=60,
        face_rent_per_sqft_yr=D("19"),
        early_termination=EarlyTermination(earliest_month=24, penalty=D("50000")),
    )

    contexts = [
        ScoringContext(option=option_a, discount_rate=D("0.08")),
        ScoringContext(option=option_b, discount_rate=D("0.08")),
    ]
    result = find_flips(contexts, params.EXIT_MONTH, D("0"), D("60"), score_from_context, "npv_total_occupancy_cost", coarse_steps=60)

    assert not result.non_monotonic
    assert len(result.flips) == 1
    flip = result.flips[0]
    assert flip.from_leader_id == "B"  # B is cheaper for an early exit
    assert flip.to_leader_id == "A"  # A is cheaper the longer the tenant stays
    flip_year = flip.param_value / 12
    assert D("4") < flip_year < D("5")  # crosses somewhere in year 4-5, like the spec's example


# --- Flexibility flag, wired through real lease scoring ---------------------


def test_winner_with_no_exit_right_is_flagged_against_a_challenger_with_one(lease_factory):
    winner = lease_factory(option_id="A", label="Option A", face_rent_per_sqft_yr=D("18"))  # no exit right
    challenger = lease_factory(
        option_id="B",
        label="Option B",
        face_rent_per_sqft_yr=D("19"),
        early_termination=EarlyTermination(earliest_month=36, penalty=D("50000")),
    )
    scored = score_all([winner, challenger], D("0.08"))
    result = rank(scored, "levelized_occupancy_cost")
    assert result.ranked[0].scored.option_id == "A"  # A wins on cost
    annotated = annotate_flexibility(result.ranked)
    assert annotated[0].flexibility_note is not None
    assert "Option B" in annotated[0].flexibility_note


def test_lock_in_only_lease_is_not_flagged_as_having_no_exit_right(lease_factory):
    """Your correction: a lock-in-plus-notice exit is a real exit right,
    not equivalent to having none at all."""
    winner = lease_factory(
        option_id="A", label="Option A", face_rent_per_sqft_yr=D("18"), lock_in=LockInPeriod(months=36, notice_months=3)
    )
    challenger = lease_factory(
        option_id="B",
        label="Option B",
        face_rent_per_sqft_yr=D("19"),
        early_termination=EarlyTermination(earliest_month=36, penalty=D("50000")),
    )
    scored = score_all([winner, challenger], D("0.08"))
    result = rank(scored, "levelized_occupancy_cost")
    annotated = annotate_flexibility(result.ranked)
    # both exit at month 36 - comparable flexibility, so no flag
    assert annotated[0].flexibility_note is None
