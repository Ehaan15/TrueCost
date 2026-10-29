"""
These tests use synthetic option ids ("A", "B") and made-up cost formulas,
not leases - core/sensitivity.py must never need to know what a lease is.
"""
from dataclasses import replace
from decimal import Decimal as D

from truecost.core.cashflow import CashFlowStream
from truecost.core.metrics import Metric
from truecost.core.ranking import ScoredOption
from truecost.core.sensitivity import ScoringContext, SensitivityParam, find_flips, one_way_sweep


def _context(option_id):
    return ScoringContext(option=option_id, discount_rate=D("0"))


def _apply_v(ctx, value):
    return replace(ctx, discount_rate=value)


V_PARAM = SensitivityParam(name="v", unit="", apply=_apply_v)


def _scored(option_id, cost):
    return ScoredOption(
        option_id=option_id,
        label=option_id,
        stream=CashFlowStream(label=option_id, periods_per_year=12),
        metrics={"cost": Metric(name="cost", value=cost, unit="$")},
    )


def _score_monotonic(ctx: ScoringContext) -> ScoredOption:
    v = ctx.discount_rate
    # A gets cheaper as v rises, B gets more expensive - a single crossing at v=5.
    cost = (D("10") + v) if ctx.option == "A" else (D("20") - v)
    return _scored(ctx.option, cost)


def _score_non_monotonic(ctx: ScoringContext) -> ScoredOption:
    v = ctx.discount_rate
    # costA - costB = (v-3)(v-7): B leads outside (3, 7), A leads inside it - two crossings.
    cost = (v - 3) * (v - 7) if ctx.option == "A" else D("0")
    return _scored(ctx.option, cost)


def test_one_way_sweep_records_leader_at_each_value():
    contexts = [_context("A"), _context("B")]
    rows = one_way_sweep(contexts, V_PARAM, [D(v) for v in range(0, 11)], _score_monotonic, "cost")
    assert rows[0].leader_id == "A"  # v=0: cost A=10, cost B=20
    assert rows[-1].leader_id == "B"  # v=10: cost A=20, cost B=10


def test_find_flips_monotonic_case_finds_exactly_one_flip():
    contexts = [_context("A"), _context("B")]
    result = find_flips(contexts, V_PARAM, D("0"), D("10"), _score_monotonic, "cost", coarse_steps=10)
    assert len(result.flips) == 1
    assert not result.non_monotonic
    assert abs(result.flips[0].param_value - D("5")) < D("0.01")
    assert result.flips[0].from_leader_id == "A"
    assert result.flips[0].to_leader_id == "B"


def test_find_flips_non_monotonic_case_finds_both_flips():
    contexts = [_context("A"), _context("B")]
    # coarse_steps chosen so grid points don't land exactly on the roots
    # (3 and 7), which would create an exact tie at a grid point.
    result = find_flips(contexts, V_PARAM, D("0"), D("10"), _score_non_monotonic, "cost", coarse_steps=17)
    assert len(result.flips) == 2
    assert result.non_monotonic
    found = sorted(f.param_value for f in result.flips)
    assert abs(found[0] - D("3")) < D("0.1")
    assert abs(found[1] - D("7")) < D("0.1")


def test_find_flips_no_flip_case():
    def score_a_always_wins(ctx):
        cost = D("1") if ctx.option == "A" else D("100")
        return _scored(ctx.option, cost)

    contexts = [_context("A"), _context("B")]
    result = find_flips(contexts, V_PARAM, D("0"), D("10"), score_a_always_wins, "cost", coarse_steps=5)
    assert result.flips == ()
    assert not result.non_monotonic
    assert "A led throughout" in result.note
