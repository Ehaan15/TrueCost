"""
CashFlow and CashFlowStream: the one data format every asset-type adapter
must produce, and the only format the ranking / sensitivity / discounting
code is allowed to know about. If you're adding a condo or land adapter
later, its whole job is to end up producing one of these.
"""
from dataclasses import dataclass, field
from decimal import Decimal

from .money import ZERO


@dataclass(frozen=True)
class CashFlow:
    """One dated amount.

    `period` is an index into the STREAM'S OWN payment periods, not a
    calendar date and not necessarily a month: it means "month N" for a
    stream that pays monthly (periods_per_year=12), or "quarter N" for one
    that pays quarterly (periods_per_year=4). The model never needs to know
    what calendar year anything falls in, only how many periods from the
    start of the lease.

    `amount` is signed from the tenant's point of view: positive = cash out
    (a cost, e.g. rent), negative = cash in (a benefit, e.g. a TI draw or a
    deposit refund).

    `category` is a free-text label (e.g. "base_rent", "free_rent",
    "ti_draw", "holdover_liability") carried along so a later explanation
    or UI layer can itemise a stream without re-deriving what each flow was
    for.
    """

    period: int
    amount: Decimal
    category: str


@dataclass(frozen=True)
class CashFlowStream:
    """An ordered set of CashFlows for one option, plus the metadata
    discounting needs to interpret `period` correctly.

    `flows` is a tuple, not a list, because CashFlowStream is frozen
    (immutable) - a mutable list field would let someone append to it after
    the fact, quietly changing an object that's supposed to be a fixed
    snapshot passed around and reused across a sensitivity sweep.
    """

    label: str
    periods_per_year: int
    flows: tuple[CashFlow, ...] = field(default_factory=tuple)

    def total(self) -> Decimal:
        """Sum of every flow, undiscounted. Positive = net cost to the tenant."""
        return sum((f.amount for f in self.flows), start=ZERO)

    def by_category(self, category: str) -> tuple[CashFlow, ...]:
        return tuple(f for f in self.flows if f.category == category)

    def horizon_periods(self) -> int:
        """How many payment periods this stream spans - one past the last
        period that has a flow in it."""
        if not self.flows:
            return 0
        return max(f.period for f in self.flows) + 1

    def net_by_period(self) -> dict[int, Decimal]:
        """Collapse multiple flows landing in the same period (e.g. rent
        and a TI draw both in period 0) into one net amount - what
        discounting actually needs, one number per period."""
        totals: dict[int, Decimal] = {}
        for f in self.flows:
            totals[f.period] = totals.get(f.period, ZERO) + f.amount
        return totals
