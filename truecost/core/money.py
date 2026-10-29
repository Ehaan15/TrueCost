"""
Money helpers used everywhere a dollar amount is computed.

We use Decimal instead of float for every money value in this project.
Floats store numbers in binary, so an amount like 0.10 cannot be
represented exactly - summing thousands of monthly rent payments made of
slightly-wrong floats accumulates real cent-level errors. Decimal stores
numbers in base 10, so $0.10 is exact, and arithmetic on it stays exact.
"""
from decimal import Decimal, ROUND_HALF_UP

ZERO = Decimal("0")


def to_money(value) -> Decimal:
    """Convert an int, float, str, or Decimal into a Decimal.

    Floats are converted via str() first, not passed to Decimal() directly:
    Decimal(0.1) reproduces the float's binary imprecision
    (0.1000000000000000055511151231257827021181583404541015625), while
    Decimal(str(0.1)) gives exactly Decimal('0.1'). Prefer passing strings
    or Decimals in directly and only use this for values coming from
    outside the project (e.g. a form field or JSON payload).
    """
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    return Decimal(value)


def quantize_cents(value: Decimal) -> Decimal:
    """Round to 2 decimal places for final display only. Never round
    mid-calculation - rounding early and then continuing to compute with
    the rounded value is how small errors turn into wrong answers."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
