"""Database tables.

Enumerations are stored as text and guarded by CHECK constraints rather than native
PostgreSQL enums, so that adding a value is a one-line migration.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from artfary.db.base import Base, TimestampMixin


def _in(column: str, values: list[str]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


KINDS = ["ORIGINAL", "EDITION", "OPEN_PRINT", "GIFT_CARD", "FRAMING"]
TAX_CATEGORIES = ["STANDARD", "ART_ORIGINAL", "EXEMPT"]
SHIPPING_CLASSES = ["CRATE", "TUBE", "FLAT", "NONE"]
LISTING_STATUSES = ["DRAFT", "ACTIVE", "ARCHIVED"]
DISCOUNT_KINDS = ["PERCENT", "FIXED"]


class Artist(TimestampMixin, Base):
    __tablename__ = "artists"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    handle: Mapped[str] = mapped_column(String(40), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str] = mapped_column(String(2))
    payout_currency: Mapped[str] = mapped_column(String(3))
    commission_bps: Mapped[int] = mapped_column(Integer, default=2500)

    listings: Mapped[list[Listing]] = relationship(back_populates="artist")

    __table_args__ = (
        CheckConstraint("commission_bps BETWEEN 0 AND 10000", name="commission_range"),
    )


class Listing(TimestampMixin, Base):
    __tablename__ = "listings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    artist_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("artists.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="DRAFT")
    tax_category: Mapped[str | None] = mapped_column(String(16))
    shipping_class: Mapped[str | None] = mapped_column(String(16))
    edition_size: Mapped[int | None] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)

    artist: Mapped[Artist] = relationship(back_populates="listings")
    prices: Mapped[list[ListingPrice]] = relationship(
        back_populates="listing", cascade="all, delete-orphan", order_by="ListingPrice.currency"
    )
    inventory: Mapped[Inventory] = relationship(
        back_populates="listing", cascade="all, delete-orphan", uselist=False
    )

    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (
        CheckConstraint(_in("kind", KINDS), name="kind"),
        CheckConstraint(_in("status", LISTING_STATUSES), name="status"),
        CheckConstraint(
            f"tax_category IS NULL OR {_in('tax_category', TAX_CATEGORIES)}", name="tax_category"
        ),
        CheckConstraint(
            f"shipping_class IS NULL OR {_in('shipping_class', SHIPPING_CLASSES)}",
            name="shipping_class",
        ),
        CheckConstraint(
            "(kind = 'EDITION') = (edition_size IS NOT NULL)", name="edition_size_only_for_editions"
        ),
        Index("ix_listings_created_id", "created_at", "id"),
    )

    def price_map(self) -> dict[str, int]:
        return {p.currency: p.amount for p in self.prices}


class ListingPrice(Base):
    __tablename__ = "listing_prices"

    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listings.id"), primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    amount: Mapped[int] = mapped_column(BigInteger)

    listing: Mapped[Listing] = relationship(back_populates="prices")

    __table_args__ = (CheckConstraint("amount > 0", name="amount_positive"),)


class Inventory(Base):
    """Stock counters. ``stock_total`` is NULL for unlimited kinds."""

    __tablename__ = "inventory"

    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listings.id"), primary_key=True)
    stock_total: Mapped[int | None] = mapped_column(Integer)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    sold: Mapped[int] = mapped_column(Integer, default=0)

    listing: Mapped[Listing] = relationship(back_populates="inventory")

    __table_args__ = (
        CheckConstraint("reserved >= 0", name="reserved_non_negative"),
        CheckConstraint("sold >= 0", name="sold_non_negative"),
        CheckConstraint(
            "stock_total IS NULL OR reserved + sold <= stock_total", name="not_oversold"
        ),
    )

    @property
    def available(self) -> int | None:
        if self.stock_total is None:
            return None
        return self.stock_total - self.reserved - self.sold


class Promotion(TimestampMixin, Base):
    """An artist promotion: a line discount on one listing for a time window."""

    __tablename__ = "promotions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listings.id"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    amounts: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (CheckConstraint(_in("kind", DISCOUNT_KINDS), name="kind"),)


class CouponRow(TimestampMixin, Base):
    __tablename__ = "coupons"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))
    percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    amounts: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    min_eligible_subtotal: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    max_discount: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_redemptions: Mapped[int | None] = mapped_column(Integer)
    redemptions: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (
        CheckConstraint(_in("kind", DISCOUNT_KINDS), name="kind"),
        CheckConstraint("code = upper(code)", name="code_upper"),
        CheckConstraint(
            "max_redemptions IS NULL OR redemptions <= max_redemptions", name="redemption_cap"
        ),
    )


class Customer(TimestampMixin, Base):
    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    default_region: Mapped[str] = mapped_column(String(8))
    extra: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lower"),)


__all__ = [
    "Artist",
    "CouponRow",
    "Customer",
    "Inventory",
    "Listing",
    "ListingPrice",
    "Promotion",
]
