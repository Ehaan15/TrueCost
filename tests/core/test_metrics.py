from decimal import Decimal as D

import pytest

from truecost.core.metrics import Metric


def test_a_value_with_no_reason_is_fine():
    m = Metric(name="x", value=D("1"), unit="u")
    assert m.value == D("1")


def test_none_value_without_a_reason_raises():
    with pytest.raises(ValueError):
        Metric(name="x", value=None, unit="u")


def test_none_value_with_a_reason_is_allowed():
    m = Metric(name="x", value=None, unit="u", unavailable_reason="because")
    assert m.value is None
    assert m.unavailable_reason == "because"
