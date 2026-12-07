"""Line discounts (artist promotions) and cart coupons.

Order of operations, which `compute_cart_totals` relies on:

1. Line subtotal = unit price × quantity.
2. Line discount, computed on the line subtotal and capped at it.
3. Coupon, computed on the post-line-discount subtotal of the eligible lines, then
   allocated back to those lines in proportion to their post-line-discount amounts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from artfary.domain.catalog import COUPON_EXCLUDED_KINDS, ListingKind
from artfary.money import Rounding, allocate, quantize_minor

HUNDRED = Decimal(100)


class PricingError(ValueError):
    """Raised for carts or discounts that cannot be priced."""


class DiscountKind(StrEnum):
    PERCENT = "PERCENT"
    FIXED = "FIXED"


class CouponRejection(StrEnum):
    NO_ELIGIBLE_LINES = "NO_ELIGIBLE_LINES"
    BELOW_MINIMUM = "BELOW_MINIMUM"
    CURRENCY_NOT_SUPPORTED = "CURRENCY_NOT_SUPPORTED"


def _check_percent(percent: Decimal | None) -> Decimal:
    if percent is None or not (Decimal(0) < percent <= HUNDRED):
        raise PricingError(f"percent must be in (0, 100], got {percent!r}")
    return percent


@dataclass(frozen=True, slots=True)
class LineDiscount:
    """An artist promotion on a single listing."""

    kind: DiscountKind
    percent: Decimal | None = None
    amount_per_unit: int | None = None

    def __post_init__(self) -> None:
        if self.kind is DiscountKind.PERCENT:
            _check_percent(self.percent)
        elif self.amount_per_unit is None or self.amount_per_unit <= 0:
            raise PricingError("fixed line discount needs a positive amount_per_unit")

    def amount_for(self, unit_price: int, qty: int) -> int:
        subtotal = unit_price * qty
        if self.kind is DiscountKind.PERCENT:
            assert self.percent is not None
            off = quantize_minor(Decimal(subtotal) * self.percent / HUNDRED, Rounding.HALF_UP)
        else:
            assert self.amount_per_unit is not None
            off = self.amount_per_unit * qty
        return min(off, subtotal)


@dataclass(frozen=True, slots=True)
class Coupon:
    """A cart-level coupon.

    ``amounts``, ``min_eligible_subtotal`` and ``max_discount`` are keyed by currency
    because the marketplace sells in several currencies and fixed amounts are never
    converted at checkout time.
    """

    code: str
    kind: DiscountKind
    percent: Decimal | None = None
    amounts: Mapping[str, int] = field(default_factory=dict)
    min_eligible_subtotal: Mapping[str, int] = field(default_factory=dict)
    max_discount: Mapping[str, int] = field(default_factory=dict)
    excluded_kinds: frozenset[ListingKind] = COUPON_EXCLUDED_KINDS

    def __post_init__(self) -> None:
        if not self.code:
            raise PricingError("coupon code must not be empty")
        if self.kind is DiscountKind.PERCENT:
            _check_percent(self.percent)
        elif not self.amounts or any(v <= 0 for v in self.amounts.values()):
            raise PricingError("fixed coupon needs positive amounts per currency")

    def evaluate(self, eligible_subtotal: int, currency: str) -> tuple[int, CouponRejection | None]:
        """Return the discount for ``eligible_subtotal``, or zero and a reason."""
        if eligible_subtotal <= 0:
            return 0, CouponRejection.NO_ELIGIBLE_LINES
        if eligible_subtotal < self.min_eligible_subtotal.get(currency, 0):
            return 0, CouponRejection.BELOW_MINIMUM
        if self.kind is DiscountKind.PERCENT:
            assert self.percent is not None
            off = quantize_minor(
                Decimal(eligible_subtotal) * self.percent / HUNDRED, Rounding.HALF_UP
            )
            cap = self.max_discount.get(currency)
            if cap is not None:
                off = min(off, cap)
        else:
            if currency not in self.amounts:
                return 0, CouponRejection.CURRENCY_NOT_SUPPORTED
            off = self.amounts[currency]
        return min(off, eligible_subtotal), None


@dataclass(frozen=True, slots=True)
class PricingLine:
    line_id: str
    kind: ListingKind
    unit_price: int
    qty: int
    line_discount: LineDiscount | None = None


@dataclass(frozen=True, slots=True)
class PricedLine:
    line_id: str
    kind: ListingKind
    unit_price: int
    qty: int
    gross: int
    line_discount: int
    coupon_discount: int

    @property
    def after_line_discount(self) -> int:
        return self.gross - self.line_discount

    @property
    def net(self) -> int:
        return self.gross - self.line_discount - self.coupon_discount


@dataclass(frozen=True, slots=True)
class PricingResult:
    lines: tuple[PricedLine, ...]
    coupon_code: str | None
    coupon_discount: int
    coupon_rejection: CouponRejection | None


def _validate(lines: Sequence[PricingLine]) -> None:
    if not lines:
        raise PricingError("cart is empty")
    seen: set[str] = set()
    for line in lines:
        if line.line_id in seen:
            raise PricingError(f"duplicate line id {line.line_id!r}")
        seen.add(line.line_id)
        if line.qty <= 0:
            raise PricingError(f"line {line.line_id!r}: quantity must be positive")
        if line.unit_price < 0:
            raise PricingError(f"line {line.line_id!r}: unit price must not be negative")


def price_lines(
    lines: Sequence[PricingLine], coupon: Coupon | None, currency: str
) -> PricingResult:
    _validate(lines)

    gross = [line.unit_price * line.qty for line in lines]
    line_off = [
        line.line_discount.amount_for(line.unit_price, line.qty) if line.line_discount else 0
        for line in lines
    ]
    after = [g - d for g, d in zip(gross, line_off, strict=True)]

    coupon_shares = [0] * len(lines)
    coupon_total = 0
    rejection: CouponRejection | None = None
    if coupon is not None:
        eligible = [
            i for i, line in enumerate(lines)
            if line.kind not in coupon.excluded_kinds and after[i] > 0
        ]
        coupon_total, rejection = coupon.evaluate(sum(after[i] for i in eligible), currency)
        if coupon_total:
            shares = allocate(coupon_total, [after[i] for i in eligible])
            for index, share in zip(eligible, shares, strict=True):
                coupon_shares[index] = share

    priced = tuple(
        PricedLine(
            line_id=line.line_id,
            kind=line.kind,
            unit_price=line.unit_price,
            qty=line.qty,
            gross=gross[i],
            line_discount=line_off[i],
            coupon_discount=coupon_shares[i],
        )
        for i, line in enumerate(lines)
    )
    return PricingResult(
        lines=priced,
        coupon_code=coupon.code if coupon else None,
        coupon_discount=coupon_total,
        coupon_rejection=rejection,
    )
