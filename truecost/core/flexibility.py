"""
Generic (asset-agnostic) check: does the ranked winner trade away exit
flexibility for a lower cost? The MEANING of "exit flexibility" is decided
by the adapter (a lease's break clause and lock-in, a condo's assignment
clause, ...) and handed in as a FlexibilitySignal; this file only compares
the signals it's given. No numeric value is placed on flexibility - Phase 1
flags it qualitatively only.
"""
from dataclasses import dataclass, replace
from typing import Optional

from .ranking import RankedOption


@dataclass(frozen=True)
class FlexibilitySignal:
    """An adapter's answer to "can the tenant get out early, and when?" """

    has_exit_right: bool
    earliest_exit_month: Optional[int]
    label: str  # human-readable, e.g. "can exit from month 36 with 3 months' notice"


def annotate_flexibility(ranked: tuple[RankedOption, ...]) -> tuple[RankedOption, ...]:
    """If the winner (rank 1) has materially less exit flexibility than any
    other ranked option, attach a note to the winner explaining the
    trade-off. Leaves every other option untouched."""
    if len(ranked) < 2:
        return ranked

    winner = ranked[0]
    winner_signal = winner.scored.flexibility
    if winner_signal is None:
        return ranked

    worse_than = None
    for challenger in ranked[1:]:
        challenger_signal = challenger.scored.flexibility
        if challenger_signal is None:
            continue
        if _materially_worse(winner_signal, challenger_signal):
            worse_than = challenger
            break

    if worse_than is None:
        return ranked

    note = (
        f"{winner.scored.label} {winner_signal.label}; "
        f"{worse_than.scored.label} (rank {worse_than.rank}) {worse_than.scored.flexibility.label}."
    )
    annotated_winner = replace(winner, flexibility_note=note)
    return (annotated_winner,) + ranked[1:]


def _materially_worse(winner: FlexibilitySignal, challenger: FlexibilitySignal) -> bool:
    """'Materially worse' = no exit right at all where the challenger has
    one, or an exit right that opens meaningfully later - more than 20% of
    the later of the two exit months."""
    if not winner.has_exit_right and challenger.has_exit_right:
        return True
    if not (winner.has_exit_right and challenger.has_exit_right):
        return False

    w_month, c_month = winner.earliest_exit_month, challenger.earliest_exit_month
    if w_month is None or c_month is None or w_month <= c_month:
        return False

    threshold_months = 0.2 * max(w_month, c_month)
    return (w_month - c_month) > threshold_months
