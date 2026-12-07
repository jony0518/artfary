"""Cart totals: the single source of truth for what a cart costs.

Order creation stores the result of ``compute_cart_totals`` on the order as an
immutable snapshot; refunds and invoices read the snapshot, never recompute it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from artfary.domain.catalog import (
    DEFAULT_SHIPPING_CLASS,
    DEFAULT_TAX_CATEGORY,
    ListingKind,
    ShippingClass,
    TaxCategory,
)
from artfary.domain.pricing import Coupon, LineDiscount, PricingLine, price_lines
from artfary.domain.regions import Region
from artfary.domain.shipping import ShippableLine, compute_shipping
from artfary.domain.tax import TaxableAmount, TaxBreakdown, compute_tax
from artfary.money import Rounding, round_to_increment


@dataclass(frozen=True, slots=True)
class CartLine:
    line_id: str
    listing_id: str
    kind: ListingKind
    unit_price: int
    qty: int
    line_discount: LineDiscount | None = None
    tax_category: TaxCategory | None = None
    shipping_class: ShippingClass | None = None

    @property
    def effective_tax_category(self) -> TaxCategory:
        return self.tax_category or DEFAULT_TAX_CATEGORY[self.kind]

    @property
    def effective_shipping_class(self) -> ShippingClass:
        return self.shipping_class or DEFAULT_SHIPPING_CLASS[self.kind]


@dataclass(frozen=True, slots=True)
class LineTotals:
    line_id: str
    listing_id: str
    kind: ListingKind
    tax_category: TaxCategory
    qty: int
    unit_price: int
    gross: int
    line_discount: int
    coupon_discount: int
    net: int
    tax_rate: Decimal
    tax: int
    total: int


@dataclass(frozen=True, slots=True)
class CartTotals:
    region: str
    currency: str
    tax_inclusive: bool
    lines: tuple[LineTotals, ...]
    subtotal: int
    line_discounts: int
    coupon_code: str | None
    coupon_discount: int
    coupon_rejection: str | None
    merchandise: int
    shipping: int
    shipping_tax: int
    tax: int
    cash_rounding: int
    total: int

    def line(self, line_id: str) -> LineTotals:
        for line in self.lines:
            if line.line_id == line_id:
                return line
        raise KeyError(line_id)

    def to_snapshot(self) -> dict[str, Any]:
        """JSON-safe representation stored on orders."""
        data = asdict(self)
        for line in data["lines"]:
            line["tax_rate"] = str(line["tax_rate"])
        return data


def compute_cart_totals(
    region: Region, lines: Sequence[CartLine], coupon: Coupon | None = None
) -> CartTotals:
    pricing = price_lines(
        [
            PricingLine(
                line_id=line.line_id,
                kind=line.kind,
                unit_price=line.unit_price,
                qty=line.qty,
                line_discount=line.line_discount,
            )
            for line in lines
        ],
        coupon,
        region.currency,
    )
    priced = {p.line_id: p for p in pricing.lines}

    shipping = compute_shipping(
        region.shipping,
        [
            ShippableLine(line.effective_shipping_class, line.qty, priced[line.line_id].net)
            for line in lines
        ],
    )
    tax: TaxBreakdown = compute_tax(
        region.tax,
        [
            TaxableAmount(
                key=line.line_id,
                category=line.effective_tax_category,
                amount=priced[line.line_id].net,
                ships=line.effective_shipping_class is not ShippingClass.NONE,
            )
            for line in lines
        ],
        shipping,
    )

    line_totals: list[LineTotals] = []
    for line in lines:
        p = priced[line.line_id]
        t = tax.for_key(line.line_id)
        line_totals.append(
            LineTotals(
                line_id=line.line_id,
                listing_id=line.listing_id,
                kind=line.kind,
                tax_category=line.effective_tax_category,
                qty=line.qty,
                unit_price=line.unit_price,
                gross=p.gross,
                line_discount=p.line_discount,
                coupon_discount=p.coupon_discount,
                net=p.net,
                tax_rate=t.rate,
                tax=t.tax,
                total=p.net if region.tax_inclusive else p.net + t.tax,
            )
        )

    merchandise = sum(lt.net for lt in line_totals)
    payable = merchandise + shipping + (0 if region.tax_inclusive else tax.total_tax)
    total = round_to_increment(payable, region.cash_increment, Rounding.HALF_UP)
    return CartTotals(
        region=region.code,
        currency=region.currency,
        tax_inclusive=region.tax_inclusive,
        lines=tuple(line_totals),
        subtotal=sum(lt.gross for lt in line_totals),
        line_discounts=sum(lt.line_discount for lt in line_totals),
        coupon_code=pricing.coupon_code,
        coupon_discount=pricing.coupon_discount,
        coupon_rejection=pricing.coupon_rejection.value if pricing.coupon_rejection else None,
        merchandise=merchandise,
        shipping=shipping,
        shipping_tax=tax.shipping_tax,
        tax=tax.total_tax,
        cash_rounding=total - payable,
        total=total,
    )
