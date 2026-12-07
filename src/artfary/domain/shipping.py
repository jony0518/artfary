"""Shipping fees.

Each shipping class is priced as ``first_item + additional_item × (units - 1)``.
Crates are configured with ``additional_item == first_item``, i.e. per item. Tubes
and flat mail become free once the merchandise net (everything that ships, after
discounts) reaches the region's ``free_threshold``. Crates are never free.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from artfary.domain.catalog import ShippingClass

DEFAULT_FREE_CLASSES = frozenset({ShippingClass.TUBE, ShippingClass.FLAT})


@dataclass(frozen=True, slots=True)
class ShippingRules:
    first_item: Mapping[ShippingClass, int]
    additional_item: Mapping[ShippingClass, int]
    free_threshold: int | None = None
    free_classes: frozenset[ShippingClass] = field(default=DEFAULT_FREE_CLASSES)


@dataclass(frozen=True, slots=True)
class ShippableLine:
    shipping_class: ShippingClass
    qty: int
    net: int


def compute_shipping(rules: ShippingRules, lines: Sequence[ShippableLine]) -> int:
    shipped = [line for line in lines if line.shipping_class is not ShippingClass.NONE]
    merchandise_net = sum(line.net for line in shipped)
    free = rules.free_threshold is not None and merchandise_net >= rules.free_threshold

    units: dict[ShippingClass, int] = defaultdict(int)
    for line in shipped:
        units[line.shipping_class] += line.qty

    total = 0
    for shipping_class, count in units.items():
        if free and shipping_class in rules.free_classes:
            continue
        try:
            first = rules.first_item[shipping_class]
            additional = rules.additional_item[shipping_class]
        except KeyError:
            raise ValueError(f"no shipping fee configured for {shipping_class}") from None
        total += first + additional * (count - 1)
    return total
