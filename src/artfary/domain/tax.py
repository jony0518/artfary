"""Sales tax (tax-exclusive prices) and VAT (tax-inclusive prices).

The engine works on *parts*: each cart line is one part, and taxable shipping adds
more parts. How parts are rounded depends on the region:

* ``LINE``: every part's tax is rounded on its own and the results are summed.
* ``INVOICE``: unrounded tax is summed per rate and rounded once per rate; the
  rounded rate total is then spread back over its parts (largest remainder) so that
  per-line figures on invoices add up to the rate total.

Shipping is taxed according to ``ShippingTaxMode``:

* ``NONE``: shipping is not taxed.
* ``STANDARD``: shipping is one part at the region's standard rate.
* ``PROPORTIONAL``: shipping is split across the *shipped* goods by value, and each
  share is taxed at the rate of the goods it belongs to. Exempt goods therefore carry
  untaxed shipping, and reduced-rate goods carry reduced-rate shipping.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from artfary.domain.catalog import TaxCategory
from artfary.money import Rounding, allocate, quantize_minor

HUNDRED = Decimal(100)
SHIPPING_KEY = "shipping"


class PriceBasis(StrEnum):
    EXCLUSIVE = "EXCLUSIVE"
    INCLUSIVE = "INCLUSIVE"


class RoundingLevel(StrEnum):
    LINE = "LINE"
    INVOICE = "INVOICE"


class ShippingTaxMode(StrEnum):
    NONE = "NONE"
    STANDARD = "STANDARD"
    PROPORTIONAL = "PROPORTIONAL"


@dataclass(frozen=True, slots=True)
class TaxRules:
    basis: PriceBasis
    rates: Mapping[TaxCategory, Decimal]
    rounding: Rounding
    level: RoundingLevel
    shipping_tax: ShippingTaxMode

    def rate_for(self, category: TaxCategory) -> Decimal:
        """Percent rate for ``category``; reduced categories fall back to standard."""
        if category is TaxCategory.EXEMPT:
            return Decimal(0)
        if category in self.rates:
            return self.rates[category]
        return self.rates.get(TaxCategory.STANDARD, Decimal(0))

    @property
    def standard_rate(self) -> Decimal:
        return self.rate_for(TaxCategory.STANDARD)


@dataclass(frozen=True, slots=True)
class TaxableAmount:
    """One cart line as the tax engine sees it.

    ``amount`` is the line's net amount after all discounts, in minor units. For
    ``INCLUSIVE`` regions it includes tax.
    """

    key: str
    category: TaxCategory
    amount: int
    ships: bool = True


@dataclass(frozen=True, slots=True)
class LineTax:
    key: str
    rate: Decimal
    base: int
    tax: int


@dataclass(frozen=True, slots=True)
class RateSummary:
    rate: Decimal
    base: int
    tax: int


@dataclass(frozen=True, slots=True)
class TaxBreakdown:
    lines: tuple[LineTax, ...]
    shipping_base: int
    shipping_tax: int
    by_rate: tuple[RateSummary, ...]

    @property
    def goods_tax(self) -> int:
        return sum(line.tax for line in self.lines)

    @property
    def total_tax(self) -> int:
        return self.goods_tax + self.shipping_tax

    def for_key(self, key: str) -> LineTax:
        for line in self.lines:
            if line.key == key:
                return line
        raise KeyError(key)


@dataclass(frozen=True, slots=True)
class _Part:
    owner: str  # line key, or SHIPPING_KEY for shipping parts
    is_shipping: bool
    rate: Decimal
    amount: int


def _raw_tax(amount: int, rate: Decimal, basis: PriceBasis) -> Decimal:
    if rate == 0 or amount == 0:
        return Decimal(0)
    if basis is PriceBasis.EXCLUSIVE:
        return Decimal(amount) * rate / HUNDRED
    return Decimal(amount) * rate / (HUNDRED + rate)


def _shipping_parts(
    rules: TaxRules, items: Sequence[TaxableAmount], shipping: int
) -> list[_Part]:
    if shipping == 0 or rules.shipping_tax is ShippingTaxMode.NONE:
        return []
    shipped = [item for item in items if item.ships and item.amount > 0]
    if rules.shipping_tax is ShippingTaxMode.STANDARD or not shipped:
        return [_Part(SHIPPING_KEY, True, rules.standard_rate, shipping)]
    shares = allocate(shipping, [item.amount for item in shipped])
    return [
        _Part(item.key, True, rules.rate_for(item.category), share)
        for item, share in zip(shipped, shares, strict=True)
    ]


def _round_parts(rules: TaxRules, parts: Sequence[_Part]) -> list[int]:
    if rules.level is RoundingLevel.LINE:
        return [
            quantize_minor(_raw_tax(p.amount, p.rate, rules.basis), rules.rounding) for p in parts
        ]

    taxes = [0] * len(parts)
    groups: dict[Decimal, list[int]] = defaultdict(list)
    for index, part in enumerate(parts):
        groups[part.rate].append(index)
    for rate, indexes in groups.items():
        raw = sum((_raw_tax(parts[i].amount, rate, rules.basis) for i in indexes), Decimal(0))
        group_tax = quantize_minor(raw, rules.rounding)
        weights = [parts[i].amount for i in indexes]
        if group_tax == 0 or sum(weights) == 0:
            continue
        for index, share in zip(indexes, allocate(group_tax, weights), strict=True):
            taxes[index] = share
    return taxes


def compute_tax(rules: TaxRules, items: Sequence[TaxableAmount], shipping: int = 0) -> TaxBreakdown:
    if shipping < 0 or any(item.amount < 0 for item in items):
        raise ValueError("taxable amounts must not be negative")

    parts = [_Part(item.key, False, rules.rate_for(item.category), item.amount) for item in items]
    parts += _shipping_parts(rules, items, shipping)
    taxes = _round_parts(rules, parts)

    line_tax: dict[str, int] = {item.key: 0 for item in items}
    shipping_tax = 0
    rate_base: dict[Decimal, int] = defaultdict(int)
    rate_tax: dict[Decimal, int] = defaultdict(int)
    for part, tax in zip(parts, taxes, strict=True):
        if part.is_shipping:
            shipping_tax += tax
        else:
            line_tax[part.owner] += tax
        base = part.amount if rules.basis is PriceBasis.EXCLUSIVE else part.amount - tax
        rate_base[part.rate] += base
        rate_tax[part.rate] += tax

    inclusive = rules.basis is PriceBasis.INCLUSIVE
    lines = tuple(
        LineTax(
            key=item.key,
            rate=rules.rate_for(item.category),
            base=item.amount - line_tax[item.key] if inclusive else item.amount,
            tax=line_tax[item.key],
        )
        for item in items
    )
    taxed_shipping = sum(p.amount for p in parts if p.is_shipping)
    shipping_base = shipping - shipping_tax if inclusive else shipping
    if taxed_shipping == 0:
        shipping_base = shipping
    by_rate = tuple(
        RateSummary(rate=rate, base=rate_base[rate], tax=rate_tax[rate])
        for rate in sorted(rate_base)
    )
    return TaxBreakdown(
        lines=lines, shipping_base=shipping_base, shipping_tax=shipping_tax, by_rate=by_rate
    )
