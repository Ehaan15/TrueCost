"""
Generic ranking: turn a list of options that already have their metrics
computed into an ordered ranking on one chosen metric. This file has never
heard of a lease, a condo, or a discount rate - it only knows about
CashFlowStream and Metric, both asset-agnostic types.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from .cashflow import CashFlowStream
from .metrics import Metric

if TYPE_CHECKING:
    # Only imported for type checkers (mypy, IDEs), never at runtime. This
    # breaks what would otherwise be a circular import: flexibility.py
    # needs RankedOption/ScoredOption from this file, and this file wants
    # to type-hint a FlexibilitySignal from flexibility.py. Deferring the
    # import to type-checking time only means neither module actually
    # needs the other to exist yet when Python runs this file.
    from .flexibility import FlexibilitySignal


@dataclass(frozen=True)
class ScoredOption:
    """Everything the ranking/sensitivity engine needs about one option,
    handed in by an asset-type adapter."""

    option_id: str
    label: str
    stream: CashFlowStream
    metrics: dict[str, Metric]
    flexibility: Optional["FlexibilitySignal"] = None


@dataclass(frozen=True)
class RankedOption:
    scored: ScoredOption
    rank: int
    gap_to_best: Decimal
    gap_to_next: Optional[Decimal]
    flexibility_note: Optional[str] = None


@dataclass(frozen=True)
class RankingResult:
    metric_name: str
    ranked: tuple[RankedOption, ...]
    # Options whose sort metric was Metric(value=None, ...) - excluded from
    # the ordering rather than dropped silently or treated as zero.
    unranked: tuple[ScoredOption, ...]


def rank(options: list[ScoredOption], metric_name: str) -> RankingResult:
    """Order `options` by the named metric (ascending if lower_is_better,
    descending otherwise)."""
    rankable = []
    unranked = []
    for opt in options:
        metric = opt.metrics[metric_name]
        if metric.value is None:
            unranked.append(opt)
        else:
            rankable.append(opt)

    if not rankable:
        return RankingResult(metric_name=metric_name, ranked=(), unranked=tuple(unranked))

    lower_is_better = rankable[0].metrics[metric_name].lower_is_better
    ordered = sorted(
        rankable,
        key=lambda o: o.metrics[metric_name].value,
        reverse=not lower_is_better,
    )

    best_value = ordered[0].metrics[metric_name].value
    ranked_options = []
    for i, opt in enumerate(ordered):
        value = opt.metrics[metric_name].value
        gap_to_best = abs(value - best_value)
        if i == 0:
            gap_to_next = None
        else:
            prev_value = ordered[i - 1].metrics[metric_name].value
            gap_to_next = abs(value - prev_value)
        ranked_options.append(
            RankedOption(scored=opt, rank=i + 1, gap_to_best=gap_to_best, gap_to_next=gap_to_next)
        )

    return RankingResult(metric_name=metric_name, ranked=tuple(ranked_options), unranked=tuple(unranked))
