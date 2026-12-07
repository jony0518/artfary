"""Money in integer minor units.

All monetary arithmetic in Artfary happens on integers of the currency's minor unit
(cents for USD, yen for JPY). Decimal values appear only as rates or factors, and
every conversion from Decimal back to minor units names its rounding mode.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from enum import StrEnum

CURRENCY_EXPONENTS: dict[str, int] = {
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "CHF": 2,
    "JPY": 0,
}


class Rounding(StrEnum):
    """Rounding modes used when a Decimal result is turned into minor units."""

    HALF_UP = "HALF_UP"
    HALF_EVEN = "HALF_EVEN"
    DOWN = "DOWN"  # toward zero; Japanese consumption tax is commonly truncated

    @property
    def decimal_mode(self) -> str:
        return {
            Rounding.HALF_UP: ROUND_HALF_UP,
            Rounding.HALF_EVEN: ROUND_HALF_EVEN,
            Rounding.DOWN: ROUND_DOWN,
        }[self]


class CurrencyMismatch(ValueError):
    """Raised when two amounts in different currencies are combined."""


class UnknownCurrency(ValueError):
    """Raised for a currency code Artfary does not support."""


def exponent(currency: str) -> int:
    try:
        return CURRENCY_EXPONENTS[currency]
    except KeyError:
        raise UnknownCurrency(currency) from None


def quantize_minor(value: Decimal, rounding: Rounding) -> int:
    """Round a Decimal number of minor units to an integer."""
    return int(value.quantize(Decimal(1), rounding=rounding.decimal_mode))


@dataclass(frozen=True, slots=True)
class Money:
    amount: int
    currency: str

    def __post_init__(self) -> None:
        if isinstance(self.amount, bool) or not isinstance(self.amount, int):
            raise TypeError(f"Money.amount must be int minor units, got {type(self.amount)!r}")
        exponent(self.currency)

    # construction -----------------------------------------------------------------
    @classmethod
    def zero(cls, currency: str) -> Money:
        return cls(0, currency)

    @classmethod
    def from_decimal(
        cls, value: Decimal | str, currency: str, rounding: Rounding = Rounding.HALF_UP
    ) -> Money:
        """Build from major units, e.g. ``Money.from_decimal("12.34", "USD")``."""
        minor = Decimal(value).scaleb(exponent(currency))
        return cls(quantize_minor(minor, rounding), currency)

    # conversion -------------------------------------------------------------------
    def to_decimal(self) -> Decimal:
        return Decimal(self.amount).scaleb(-exponent(self.currency))

    def format(self) -> str:
        places = exponent(self.currency)
        return f"{self.currency} {self.to_decimal():.{places}f}"

    # arithmetic -------------------------------------------------------------------
    def _check(self, other: Money) -> None:
        if not isinstance(other, Money):
            raise TypeError(f"cannot combine Money with {type(other)!r}")
        if other.currency != self.currency:
            raise CurrencyMismatch(f"{self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._check(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._check(other)
        return Money(self.amount - other.amount, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._check(other)
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        self._check(other)
        return self.amount <= other.amount

    def __gt__(self, other: Money) -> bool:
        self._check(other)
        return self.amount > other.amount

    def __ge__(self, other: Money) -> bool:
        self._check(other)
        return self.amount >= other.amount

    def scale(self, factor: Decimal, rounding: Rounding) -> Money:
        return Money(quantize_minor(Decimal(self.amount) * factor, rounding), self.currency)

    def is_zero(self) -> bool:
        return self.amount == 0

    def is_negative(self) -> bool:
        return self.amount < 0


def money_sum(items: Iterable[Money], currency: str) -> Money:
    total = Money.zero(currency)
    for item in items:
        total = total + item
    return total


def allocate(total: int, weights: Sequence[int]) -> list[int]:
    """Split ``total`` across ``weights`` proportionally, using largest remainders.

    The parts always sum to ``total``. Lines with zero weight receive nothing.
    Remainder units go to the largest fractional parts; ties go to the earlier index.
    A negative total is split the same way and returned with negative parts.
    """
    if any(w < 0 for w in weights):
        raise ValueError("weights must be non-negative")
    if total == 0:
        return [0] * len(weights)
    weight_sum = sum(weights)
    if weight_sum == 0:
        raise ValueError("cannot allocate a non-zero total across zero weights")

    sign = -1 if total < 0 else 1
    magnitude = abs(total)
    floors: list[int] = []
    remainders: list[tuple[int, int]] = []
    for index, weight in enumerate(weights):
        share, remainder = divmod(magnitude * weight, weight_sum)
        floors.append(share)
        remainders.append((remainder, index))

    leftover = magnitude - sum(floors)
    for _, index in sorted(remainders, key=lambda item: (-item[0], item[1]))[:leftover]:
        floors[index] += 1
    return [sign * part for part in floors]


def round_to_increment(amount: int, increment: int, rounding: Rounding = Rounding.HALF_UP) -> int:
    """Round ``amount`` minor units to a multiple of ``increment`` (cash rounding)."""
    if increment <= 0:
        raise ValueError("increment must be positive")
    if increment == 1:
        return amount
    units = quantize_minor(Decimal(amount) / Decimal(increment), rounding)
    return units * increment
