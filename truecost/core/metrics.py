"""
Metric: the one typed result an asset-type adapter hands to the ranking
engine. ranking.py only ever looks at Metric objects - never at a raw
float, and never at anything that would tell it what kind of asset it's
looking at.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True)
class Metric:
    """A single named, comparable number.

    `value` is Optional because a metric can be legitimately uncomputable
    from the inputs given - e.g. a gross lease's net-equivalent rent
    without a disclosed base-year operating cost. When value is None,
    `unavailable_reason` must explain why. __post_init__ enforces this: it
    is a small function the generated __init__ calls automatically right
    after building the object, and we use it here purely to validate the
    combination of fields - a None value must never reach a user silently.
    """

    name: str
    value: Optional[Decimal]
    unit: str
    lower_is_better: bool = True
    unavailable_reason: Optional[str] = None

    def __post_init__(self):
        if self.value is None and not self.unavailable_reason:
            raise ValueError(
                f"Metric {self.name!r} has value=None but no unavailable_reason - "
                "every unavailable metric must say why."
            )
