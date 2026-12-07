"""Catalog vocabulary shared by pricing, tax, shipping and inventory."""

from __future__ import annotations

from enum import StrEnum


class ListingKind(StrEnum):
    ORIGINAL = "ORIGINAL"
    EDITION = "EDITION"
    OPEN_PRINT = "OPEN_PRINT"
    GIFT_CARD = "GIFT_CARD"
    FRAMING = "FRAMING"


class TaxCategory(StrEnum):
    STANDARD = "STANDARD"
    ART_ORIGINAL = "ART_ORIGINAL"
    EXEMPT = "EXEMPT"


class ShippingClass(StrEnum):
    CRATE = "CRATE"  # originals: insured, crated freight, priced per item
    TUBE = "TUBE"  # rolled prints
    FLAT = "FLAT"  # framed or flat-packed items
    NONE = "NONE"  # digital delivery (gift cards)


DEFAULT_TAX_CATEGORY: dict[ListingKind, TaxCategory] = {
    ListingKind.ORIGINAL: TaxCategory.ART_ORIGINAL,
    ListingKind.EDITION: TaxCategory.STANDARD,
    ListingKind.OPEN_PRINT: TaxCategory.STANDARD,
    ListingKind.GIFT_CARD: TaxCategory.EXEMPT,
    ListingKind.FRAMING: TaxCategory.STANDARD,
}

DEFAULT_SHIPPING_CLASS: dict[ListingKind, ShippingClass] = {
    ListingKind.ORIGINAL: ShippingClass.CRATE,
    ListingKind.EDITION: ShippingClass.TUBE,
    ListingKind.OPEN_PRINT: ShippingClass.TUBE,
    ListingKind.GIFT_CARD: ShippingClass.NONE,
    ListingKind.FRAMING: ShippingClass.FLAT,
}

# Coupons never discount these kinds.
COUPON_EXCLUDED_KINDS: frozenset[ListingKind] = frozenset({ListingKind.GIFT_CARD})
