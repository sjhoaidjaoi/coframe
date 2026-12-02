"""Exact conversion helpers for media timestamp representations."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

INT64_MIN = -(2**63)
INT64_MAX = 2**63 - 1


class TimeConversionError(ValueError):
    """Raised when a media time value cannot be converted safely."""


@dataclass(frozen=True, slots=True)
class TimeBase:
    """Rational seconds represented by one media clock tick."""

    numerator: int
    denominator: int

    def __post_init__(self) -> None:
        if self.numerator <= 0 or self.denominator <= 0:
            raise TimeConversionError("time_base numerator and denominator must be positive")

    @property
    def seconds(self) -> Decimal:
        return Decimal(self.numerator) / Decimal(self.denominator)


def round_ratio_half_away(numerator: int, denominator: int) -> int:
    """Round an integer ratio to the nearest integer, with halves away from zero."""

    if denominator <= 0:
        raise TimeConversionError("denominator must be positive")
    quotient, remainder = divmod(abs(numerator), denominator)
    if remainder * 2 >= denominator:
        quotient += 1
    return quotient if numerator >= 0 else -quotient


def ticks_to_us(ticks: int, time_base: TimeBase) -> int:
    """Convert media ticks to integer microseconds with one centralized rounding."""

    numerator = ticks * time_base.numerator * 1_000_000
    result = round_ratio_half_away(numerator, time_base.denominator)
    _validate_int64(result)
    return result


def seconds_to_us(value: str | int | Decimal | None) -> int | None:
    """Convert a decimal seconds value to integer microseconds."""

    if value is None:
        return None
    try:
        decimal_value = Decimal(str(value))
    except InvalidOperation as exc:
        raise TimeConversionError("invalid decimal seconds value") from exc
    if not decimal_value.is_finite():
        raise TimeConversionError("seconds value must be finite")
    microseconds = (decimal_value * Decimal(1_000_000)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    result = int(microseconds)
    _validate_int64(result)
    return result


def add_us(left: int, right: int) -> int:
    """Add signed microsecond values with int64 overflow checks."""

    result = left + right
    _validate_int64(result)
    return result


def _validate_int64(value: int) -> None:
    if value < INT64_MIN or value > INT64_MAX:
        raise TimeConversionError("timestamp exceeds signed 64-bit microsecond range")
