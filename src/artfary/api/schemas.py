"""Request and response bodies."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from artfary.domain.catalog import ListingKind, ShippingClass, TaxCategory
from artfary.domain.listings import ListingStatus
from artfary.domain.pricing import DiscountKind
from artfary.domain.regions import all_regions
from artfary.money import CURRENCY_EXPONENTS

Currency = Annotated[str, Field(min_length=3, max_length=3, pattern="^[A-Z]{3}$")]
MinorUnits = Annotated[int, Field(gt=0)]


def _check_currencies(value: dict[str, int]) -> dict[str, int]:
    unknown = sorted(set(value) - set(CURRENCY_EXPONENTS))
    if unknown:
        raise ValueError(f"unsupported currencies: {', '.join(unknown)}")
    return value


class ArtistCreate(BaseModel):
    handle: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,39}$")
    display_name: str = Field(min_length=1, max_length=200)
    country: str = Field(pattern="^[A-Z]{2}$")
    payout_currency: Currency
    commission_bps: int = Field(default=2500, ge=0, le=10000)

    @field_validator("payout_currency")
    @classmethod
    def _currency(cls, value: str) -> str:
        _check_currencies({value: 1})
        return value


class ArtistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    handle: str
    display_name: str
    country: str
    payout_currency: str
    commission_bps: int
    created_at: datetime


class Availability(BaseModel):
    unlimited: bool
    stock_total: int | None
    available: int | None


class ListingCreate(BaseModel):
    kind: ListingKind
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10_000)
    prices: dict[Currency, MinorUnits] = Field(default_factory=dict)
    edition_size: int | None = Field(default=None, ge=1)
    tax_category: TaxCategory | None = None
    shipping_class: ShippingClass | None = None

    _prices = field_validator("prices")(_check_currencies)


class ListingPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    prices: dict[Currency, MinorUnits] | None = None
    status: ListingStatus | None = None

    @field_validator("prices")
    @classmethod
    def _prices(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        return None if value is None else _check_currencies(value)


class ListingOut(BaseModel):
    id: uuid.UUID
    artist_id: uuid.UUID
    kind: ListingKind
    title: str
    description: str
    status: ListingStatus
    prices: dict[str, int]
    edition_size: int | None
    tax_category: TaxCategory
    shipping_class: ShippingClass
    availability: Availability
    version: int
    created_at: datetime


class ListingPageOut(BaseModel):
    items: list[ListingOut]
    next_cursor: str | None


class CouponCreate(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{3,40}$")
    kind: DiscountKind
    percent: Decimal | None = Field(default=None, gt=0, le=100, decimal_places=2)
    amounts: dict[Currency, MinorUnits] = Field(default_factory=dict)
    min_eligible_subtotal: dict[Currency, MinorUnits] = Field(default_factory=dict)
    max_discount: dict[Currency, MinorUnits] = Field(default_factory=dict)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    max_redemptions: int | None = Field(default=None, ge=1)


class CouponOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    kind: DiscountKind
    percent: Decimal | None
    amounts: dict[str, int]
    min_eligible_subtotal: dict[str, int]
    max_discount: dict[str, int]
    starts_at: datetime | None
    ends_at: datetime | None
    max_redemptions: int | None
    redemptions: int
    active: bool


class CustomerCreate(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    name: str = Field(min_length=1, max_length=200)
    default_region: str

    @field_validator("default_region")
    @classmethod
    def _region(cls, value: str) -> str:
        if value not in all_regions():
            raise ValueError(f"unknown region {value!r}")
        return value


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    default_region: str
    created_at: datetime


class RegionOut(BaseModel):
    code: str
    name: str
    currency: str
    tax_inclusive: bool
