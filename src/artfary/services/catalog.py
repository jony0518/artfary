"""Artists, listings, prices and coupons."""

from __future__ import annotations

import base64
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from artfary.db.models import Artist, CouponRow, Customer, Inventory, Listing, ListingPrice
from artfary.domain.catalog import (
    DEFAULT_SHIPPING_CLASS,
    DEFAULT_TAX_CATEGORY,
    ListingKind,
    ShippingClass,
    TaxCategory,
)
from artfary.domain.listings import (
    ListingRuleError,
    ListingStatus,
    check_editable,
    check_transition,
    initial_stock,
    validate_prices,
)
from artfary.domain.pricing import Coupon, DiscountKind, PricingError
from artfary.services.errors import Conflict, InvalidRequest, NotFound, PreconditionFailed

# ---------------------------------------------------------------------------- artists


def create_artist(
    session: Session,
    *,
    handle: str,
    display_name: str,
    country: str,
    payout_currency: str,
    commission_bps: int = 2500,
) -> Artist:
    artist = Artist(
        handle=handle.lower(),
        display_name=display_name,
        country=country.upper(),
        payout_currency=payout_currency.upper(),
        commission_bps=commission_bps,
    )
    try:
        with session.begin_nested():
            session.add(artist)
            session.flush()
    except IntegrityError:
        raise Conflict(f"artist handle {handle!r} is taken") from None
    return artist


def get_artist(session: Session, artist_id: uuid.UUID) -> Artist:
    artist = session.get(Artist, artist_id)
    if artist is None:
        raise NotFound("artist", artist_id)
    return artist


def get_artist_by_handle(session: Session, handle: str) -> Artist:
    artist = session.scalar(select(Artist).where(Artist.handle == handle.lower()))
    if artist is None:
        raise NotFound("artist", handle)
    return artist


# --------------------------------------------------------------------------- listings


def _listing_query() -> Select[Listing]:
    return select(Listing).options(selectinload(Listing.prices), selectinload(Listing.inventory))


def create_listing(
    session: Session,
    artist_id: uuid.UUID,
    *,
    kind: ListingKind,
    title: str,
    description: str = "",
    prices: Mapping[str, int] | None = None,
    edition_size: int | None = None,
    tax_category: TaxCategory | None = None,
    shipping_class: ShippingClass | None = None,
) -> Listing:
    get_artist(session, artist_id)
    try:
        stock = initial_stock(kind, edition_size)
        clean_prices = validate_prices(prices or {})
    except ListingRuleError as exc:
        raise InvalidRequest(str(exc)) from None

    listing = Listing(
        artist_id=artist_id,
        kind=kind.value,
        title=title,
        description=description,
        status=ListingStatus.DRAFT.value,
        edition_size=edition_size,
        tax_category=tax_category.value if tax_category else None,
        shipping_class=shipping_class.value if shipping_class else None,
    )
    listing.prices = [ListingPrice(currency=c, amount=a) for c, a in clean_prices.items()]
    listing.inventory = Inventory(stock_total=stock, reserved=0, sold=0)
    session.add(listing)
    session.flush()
    return listing


def get_listing(session: Session, listing_id: uuid.UUID) -> Listing:
    listing = session.scalar(_listing_query().where(Listing.id == listing_id))
    if listing is None:
        raise NotFound("listing", listing_id)
    return listing


@dataclass(frozen=True, slots=True)
class ListingPage:
    items: list[Listing]
    next_cursor: str | None


def _encode_cursor(listing: Listing) -> str:
    raw = json.dumps([listing.created_at.isoformat(), str(listing.id)])
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        created, ident = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return datetime.fromisoformat(created), uuid.UUID(ident)
    except (ValueError, TypeError) as exc:
        raise InvalidRequest("malformed cursor") from exc


def list_listings(
    session: Session,
    *,
    artist_id: uuid.UUID | None = None,
    kind: ListingKind | None = None,
    status: ListingStatus | None = None,
    limit: int = 20,
    cursor: str | None = None,
) -> ListingPage:
    """Newest first, keyset-paginated on (created_at, id)."""
    query = _listing_query()
    if artist_id is not None:
        query = query.where(Listing.artist_id == artist_id)
    if kind is not None:
        query = query.where(Listing.kind == kind.value)
    if status is not None:
        query = query.where(Listing.status == status.value)
    if cursor:
        created, ident = _decode_cursor(cursor)
        query = query.where(
            or_(
                Listing.created_at < created,
                and_(Listing.created_at == created, Listing.id < ident),
            )
        )
    ordered = query.order_by(Listing.created_at.desc(), Listing.id.desc()).limit(limit + 1)
    rows = list(session.scalars(ordered))
    next_cursor = _encode_cursor(rows[limit - 1]) if len(rows) > limit else None
    return ListingPage(items=rows[:limit], next_cursor=next_cursor)


def update_listing(
    session: Session,
    listing_id: uuid.UUID,
    *,
    expected_version: int,
    title: str | None = None,
    description: str | None = None,
    prices: Mapping[str, int] | None = None,
    status: ListingStatus | None = None,
) -> Listing:
    listing = get_listing(session, listing_id)
    if listing.version != expected_version:
        raise PreconditionFailed(
            f"listing {listing_id} is at version {listing.version}, not {expected_version}"
        )
    current = ListingStatus(listing.status)
    try:
        check_editable(current)
        if prices is not None:
            clean = validate_prices(prices)
            existing = {p.currency: p for p in listing.prices}
            for currency in set(existing) - set(clean):
                listing.prices.remove(existing[currency])
            for currency, amount in clean.items():
                if currency in existing:
                    existing[currency].amount = amount
                else:
                    listing.prices.append(ListingPrice(currency=currency, amount=amount))
        if status is not None:
            check_transition(current, status, len(listing.prices))
            listing.status = status.value
    except ListingRuleError as exc:
        raise InvalidRequest(str(exc)) from None

    if title is not None:
        listing.title = title
    if description is not None:
        listing.description = description
    session.flush()
    return listing


def effective_tax_category(listing: Listing) -> TaxCategory:
    if listing.tax_category:
        return TaxCategory(listing.tax_category)
    return DEFAULT_TAX_CATEGORY[ListingKind(listing.kind)]


def effective_shipping_class(listing: Listing) -> ShippingClass:
    if listing.shipping_class:
        return ShippingClass(listing.shipping_class)
    return DEFAULT_SHIPPING_CLASS[ListingKind(listing.kind)]


# ---------------------------------------------------------------------------- coupons


def coupon_from_row(row: CouponRow) -> Coupon:
    return Coupon(
        code=row.code,
        kind=DiscountKind(row.kind),
        percent=Decimal(row.percent) if row.percent is not None else None,
        amounts=dict(row.amounts or {}),
        min_eligible_subtotal=dict(row.min_eligible_subtotal or {}),
        max_discount=dict(row.max_discount or {}),
    )


def create_coupon(
    session: Session,
    *,
    code: str,
    kind: DiscountKind,
    percent: Decimal | None = None,
    amounts: Mapping[str, int] | None = None,
    min_eligible_subtotal: Mapping[str, int] | None = None,
    max_discount: Mapping[str, int] | None = None,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
    max_redemptions: int | None = None,
) -> CouponRow:
    row = CouponRow(
        code=code.upper(),
        kind=kind.value,
        percent=percent,
        amounts=dict(amounts or {}),
        min_eligible_subtotal=dict(min_eligible_subtotal or {}),
        max_discount=dict(max_discount or {}),
        starts_at=starts_at,
        ends_at=ends_at,
        max_redemptions=max_redemptions,
    )
    try:
        coupon_from_row(row)  # validates percent/amounts
    except PricingError as exc:
        raise InvalidRequest(str(exc)) from None
    if starts_at and ends_at and ends_at <= starts_at:
        raise InvalidRequest("ends_at must be after starts_at")
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        raise Conflict(f"coupon {row.code} already exists") from None
    return row


def get_coupon(session: Session, code: str) -> CouponRow:
    row = session.get(CouponRow, code.upper())
    if row is None:
        raise NotFound("coupon", code.upper())
    return row


# -------------------------------------------------------------------------- customers


def create_customer(session: Session, *, email: str, name: str, default_region: str) -> Customer:
    customer = Customer(email=email.strip().lower(), name=name, default_region=default_region)
    try:
        with session.begin_nested():
            session.add(customer)
            session.flush()
    except IntegrityError:
        raise Conflict("a customer with this email already exists") from None
    return customer


def get_customer(session: Session, customer_id: uuid.UUID) -> Customer:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise NotFound("customer", customer_id)
    return customer
