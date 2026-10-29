"""
Time-value-of-money math. This is the only file in the project allowed to
know what a discount rate means - everywhere else just moves Decimals
around that this file already discounted.
"""
from decimal import Decimal

from .cashflow import CashFlowStream
from .money import ZERO


def npv(annual_rate: Decimal, stream: CashFlowStream, *, timing: str = "advance") -> Decimal:
    """Net present value of `stream`, discounted at `annual_rate` per year.

    `annual_rate` is treated as a NOMINAL annual rate: the per-period rate
    is annual_rate / periods_per_year (the "APR / 12" convention used for
    mortgages), not the compounded/effective rate (1+r)**(1/n) - 1. This is
    what a discount rate means by default in most real-estate and corporate
    finance contexts unless someone says "effective annual rate" - flagging
    the choice because the two conventions differ by a fraction of a
    percent and either is defensible.

    `timing="advance"` (the default) means a flow at period 0 is NOT
    discounted at all - it happens today. This matches commercial rent,
    which is paid at the START of the period. `timing="arrears"` discounts
    period 0 by one full period, for cash flows paid at period end.
    """
    if timing not in ("advance", "arrears"):
        raise ValueError(f"unknown timing: {timing!r} (expected 'advance' or 'arrears')")

    period_rate = annual_rate / stream.periods_per_year
    offset = 0 if timing == "advance" else 1

    total = ZERO
    for period, amount in stream.net_by_period().items():
        discount_factor = (1 + period_rate) ** (period + offset)
        total += amount / discount_factor
    return total


def equivalent_annual_amount(
    present_value: Decimal,
    annual_rate: Decimal,
    n_periods: int,
    periods_per_year: int,
    *,
    timing: str = "advance",
) -> Decimal:
    """The level ANNUAL payment whose present value equals `present_value`,
    paid over `n_periods` periods at `periods_per_year` periods/year.

    This is what lets a 5-year option be compared to a 10-year one, or a
    10,000 sqft option to a 6,000 sqft one: instead of a lump-sum PV that's
    naturally bigger for a longer or larger option, it's converted to a
    single $/year figure that means "a constant yearly cost with the same
    present value as the real, lumpy cash flow."
    """
    if n_periods <= 0:
        raise ValueError("n_periods must be positive")

    period_rate = annual_rate / periods_per_year
    offset = 0 if timing == "advance" else 1

    # Present value of an annuity of 1 per period, n periods:
    # sum_{t=0}^{n-1} 1 / (1+r)^(t+offset). When period_rate is 0 this sum
    # is just n_periods, so no special case is needed.
    annuity_factor = sum(
        (1 / (1 + period_rate) ** (t + offset) for t in range(n_periods)), ZERO
    )
    level_payment_per_period = present_value / annuity_factor
    return level_payment_per_period * periods_per_year
