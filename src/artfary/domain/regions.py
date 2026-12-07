"""Region configuration: currency, tax rules, shipping fees, cash rounding."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from importlib import resources
from typing import Any

from artfary.domain.catalog import ShippingClass, TaxCategory
from artfary.domain.shipping import ShippingRules
from artfary.domain.tax import PriceBasis, RoundingLevel, ShippingTaxMode, TaxRules
from artfary.money import Rounding, exponent


class UnknownRegion(KeyError):
    pass


@dataclass(frozen=True, slots=True)
class Region:
    code: str
    name: str
    currency: str
    cash_increment: int
    tax: TaxRules
    shipping: ShippingRules

    @property
    def tax_inclusive(self) -> bool:
        return self.tax.basis is PriceBasis.INCLUSIVE


def _class_map(raw: dict[str, int]) -> dict[ShippingClass, int]:
    return {ShippingClass(key): int(value) for key, value in raw.items()}


def parse_region(code: str, raw: dict[str, Any]) -> Region:
    tax = raw["tax"]
    shipping = raw["shipping"]
    currency = raw["currency"]
    exponent(currency)  # validates the currency code
    return Region(
        code=code,
        name=raw["name"],
        currency=currency,
        cash_increment=int(raw.get("cash_increment", 1)),
        tax=TaxRules(
            basis=PriceBasis(tax["basis"]),
            rates={TaxCategory(k): Decimal(v) for k, v in tax["rates"].items()},
            rounding=Rounding(tax["rounding"]),
            level=RoundingLevel(tax["level"]),
            shipping_tax=ShippingTaxMode(tax["shipping_tax"]),
        ),
        shipping=ShippingRules(
            first_item=_class_map(shipping["first_item"]),
            additional_item=_class_map(shipping["additional_item"]),
            free_threshold=shipping.get("free_threshold"),
        ),
    )


@cache
def all_regions() -> dict[str, Region]:
    text = resources.files("artfary.data").joinpath("regions.json").read_text(encoding="utf-8")
    raw = json.loads(text)["regions"]
    return {code: parse_region(code, value) for code, value in raw.items()}


def get_region(code: str) -> Region:
    try:
        return all_regions()[code]
    except KeyError:
        raise UnknownRegion(code) from None
