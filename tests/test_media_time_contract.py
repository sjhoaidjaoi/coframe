from __future__ import annotations

from decimal import Decimal

import pytest

from coframe_contracts.time import (
    INT64_MAX,
    TimeBase,
    TimeConversionError,
    add_us,
    round_ratio_half_away,
    seconds_to_us,
    ticks_to_us,
)


def test_integer_ticks_convert_to_exact_microseconds() -> None:
    assert ticks_to_us(90_000, TimeBase(1, 90_000)) == 1_000_000
    assert ticks_to_us(-1, TimeBase(1, 90_000)) == -11
    assert ticks_to_us(3_003, TimeBase(1, 30_000)) == 100_100


@pytest.mark.parametrize(
    ("numerator", "denominator", "expected"),
    [(1, 2, 1), (-1, 2, -1), (1, 3, 0), (-1, 3, 0), (2, 3, 1), (-2, 3, -1)],
)
def test_round_ratio_half_away(
    numerator: int,
    denominator: int,
    expected: int,
) -> None:
    assert round_ratio_half_away(numerator, denominator) == expected


def test_decimal_seconds_use_one_centralized_rounding_rule() -> None:
    assert seconds_to_us("1.0000015") == 1_000_002
    assert seconds_to_us("-1.0000015") == -1_000_002
    assert seconds_to_us(Decimal("0.0333333")) == 33_333
    assert seconds_to_us(None) is None


def test_invalid_and_overflowing_time_values_are_rejected() -> None:
    with pytest.raises(TimeConversionError, match="denominator"):
        round_ratio_half_away(1, 0)
    with pytest.raises(TimeConversionError, match="finite"):
        seconds_to_us("NaN")
    with pytest.raises(TimeConversionError, match="64-bit"):
        seconds_to_us("999999999999999999999")
    with pytest.raises(TimeConversionError, match="64-bit"):
        add_us(INT64_MAX, 1)
