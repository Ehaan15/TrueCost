"""
Generic sensitivity analysis: for any asset type, sweep one parameter and
find every point where the #1-ranked option changes. This file has never
heard of a lease - it only knows about ScoringContext, ScoredOption, and
Metric.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable, Optional

from .metrics import Metric
from .ranking import ScoredOption, rank


@dataclass(frozen=True)
class ScoringContext:
    """Everything one scoring run needs: the option itself, plus the
    scenario-level numbers that aren't part of the option's own terms (e.g.
    the discount rate an analyst chooses, not something the lease states).

    `option` is typed as `object` on purpose - this file genuinely does not
    know or care what kind of option it is; only the adapter's score_fn
    does.

    `extra` holds asset-type-specific scenario knobs (e.g. a lease's sublet
    mitigation recovery rate) that the generic core doesn't need to know
    the name of.
    """

    option: object
    discount_rate: Decimal
    horizon_months: Optional[int] = None
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class SensitivityParam:
    """One knob the sensitivity engine can turn.

    `apply` returns a NEW ScoringContext with the knob set to `value` - it
    never mutates the one it's given, because the same base contexts are
    reused across every swept value.
    """

    name: str
    unit: str
    apply: Callable[[ScoringContext, Decimal], ScoringContext]


@dataclass(frozen=True)
class SweepRow:
    param_value: Decimal
    leader_id: str
    metrics_by_option: dict[str, Metric]


def one_way_sweep(
    contexts: list[ScoringContext],
    param: SensitivityParam,
    values: list[Decimal],
    score_fn: Callable[[ScoringContext], ScoredOption],
    metric_name: str,
) -> list[SweepRow]:
    """For each value in `values`: apply `param` to every context, rescore,
    rerank, and record who's leading plus everyone's metric at that value."""
    rows = []
    for v in values:
        swept = [param.apply(ctx, v) for ctx in contexts]
        scored = [score_fn(ctx) for ctx in swept]
        result = rank(scored, metric_name)
        if not result.ranked:
            continue  # every option was unavailable at this value
        leader_id = result.ranked[0].scored.option_id
        metrics_by_option = {o.option_id: o.metrics[metric_name] for o in scored}
        rows.append(SweepRow(param_value=v, leader_id=leader_id, metrics_by_option=metrics_by_option))
    return rows


@dataclass(frozen=True)
class FlipPoint:
    param_value: Decimal
    from_leader_id: str
    to_leader_id: str


@dataclass(frozen=True)
class FlipSearchResult:
    param_name: str
    checked_range: tuple[Decimal, Decimal]
    coarse_steps: int
    flips: tuple[FlipPoint, ...]
    non_monotonic: bool
    note: str


def find_flips(
    contexts: list[ScoringContext],
    param: SensitivityParam,
    lo: Decimal,
    hi: Decimal,
    score_fn: Callable[[ScoringContext], ScoredOption],
    metric_name: str,
    *,
    coarse_steps: int = 20,
    bisection_iterations: int = 40,
) -> FlipSearchResult:
    """Sweep `param` coarsely across [lo, hi], find every bracket where the
    #1-ranked option changes, then bisect each bracket to pin down the
    crossover precisely.

    No assumption is made that the leader changes only once across the
    whole range: every adjacent pair of coarse grid points is checked
    independently, and every bracket containing a leader change is refined
    and returned. The only monotonicity assumption is LOCAL - that the
    metric difference between the two leaders doesn't cross zero more than
    once inside a single coarse step - which is far safer than assuming it
    holds across the entire swept range.
    """
    if coarse_steps < 2:
        raise ValueError("coarse_steps must be at least 2")

    step = (hi - lo) / coarse_steps
    values = [lo + step * i for i in range(coarse_steps + 1)]
    rows = one_way_sweep(contexts, param, values, score_fn, metric_name)

    flips = []
    for i in range(len(rows) - 1):
        if rows[i].leader_id != rows[i + 1].leader_id:
            flips.append(
                _bisect_bracket(contexts, param, rows[i], rows[i + 1], score_fn, metric_name, bisection_iterations)
            )

    non_monotonic = len(flips) > 1
    if not rows:
        note = "No option was rankable anywhere in this range."
    elif not flips:
        note = f"No flip found: {rows[0].leader_id} led throughout [{lo}, {hi}]."
    elif len(flips) == 1:
        note = f"One flip found at {param.name} = {flips[0].param_value} ({param.unit}); monotonic in this range."
    else:
        note = (
            f"{len(flips)} flips found - the ranking is NOT monotonic in {param.name} "
            "over this range. Treat every listed flip as real, not as noise."
        )

    return FlipSearchResult(
        param_name=param.name,
        checked_range=(lo, hi),
        coarse_steps=coarse_steps,
        flips=tuple(flips),
        non_monotonic=non_monotonic,
        note=note,
    )


def _bisect_bracket(contexts, param, row_lo, row_hi, score_fn, metric_name, iterations) -> FlipPoint:
    """Refine a coarse bracket known to contain a leader change into a
    precise crossover value, by bisecting on the metric difference between
    the two options that led at each end of the bracket."""
    leader_a, leader_b = row_lo.leader_id, row_hi.leader_id

    def diff_at(v: Decimal) -> Decimal:
        swept = [param.apply(ctx, v) for ctx in contexts]
        scored = {s.option_id: s for s in (score_fn(c) for c in swept)}
        return scored[leader_a].metrics[metric_name].value - scored[leader_b].metrics[metric_name].value

    lo_v, hi_v = row_lo.param_value, row_hi.param_value
    diff_lo = diff_at(lo_v)
    if diff_lo == 0:
        # The coarse grid happened to land exactly on the crossover - no
        # bisection needed, and skipping this check would send the loop
        # the wrong way: "not negative" reads the same whether diff_lo is
        # exactly 0 or genuinely positive, so it would keep chasing hi_v
        # instead of recognising lo_v as the root.
        return FlipPoint(param_value=lo_v, from_leader_id=leader_a, to_leader_id=leader_b)
    for _ in range(iterations):
        mid_v = (lo_v + hi_v) / 2
        diff_mid = diff_at(mid_v)
        if (diff_lo < 0) == (diff_mid < 0):
            lo_v, diff_lo = mid_v, diff_mid
        else:
            hi_v = mid_v

    return FlipPoint(param_value=(lo_v + hi_v) / 2, from_leader_id=leader_a, to_leader_id=leader_b)
