"""Artists, listings and regions."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status

from artfary.api.deps import AdminDep, SessionDep, parse_if_match
from artfary.api.schemas import (
    ArtistCreate,
    ArtistOut,
    Availability,
    ListingCreate,
    ListingOut,
    ListingPageOut,
    ListingPatch,
    RegionOut,
)
from artfary.db.models import Listing
from artfary.domain.catalog import ListingKind
from artfary.domain.listings import ListingStatus
from artfary.domain.regions import all_regions
from artfary.services import catalog

router = APIRouter(prefix="/v1")


def listing_out(listing: Listing) -> ListingOut:
    inventory = listing.inventory
    return ListingOut(
        id=listing.id,
        artist_id=listing.artist_id,
        kind=ListingKind(listing.kind),
        title=listing.title,
        description=listing.description,
        status=ListingStatus(listing.status),
        prices=listing.price_map(),
        edition_size=listing.edition_size,
        tax_category=catalog.effective_tax_category(listing),
        shipping_class=catalog.effective_shipping_class(listing),
        availability=Availability(
            unlimited=inventory.stock_total is None,
            stock_total=inventory.stock_total,
            available=inventory.available,
        ),
        version=listing.version,
        created_at=listing.created_at,
    )


def _etag(listing: Listing) -> str:
    return f'"{listing.version}"'


@router.get("/regions", response_model=list[RegionOut])
def list_regions() -> list[RegionOut]:
    return [
        RegionOut(code=r.code, name=r.name, currency=r.currency, tax_inclusive=r.tax_inclusive)
        for r in all_regions().values()
    ]


@router.post("/artists", response_model=ArtistOut, status_code=status.HTTP_201_CREATED)
def create_artist(body: ArtistCreate, session: SessionDep, _admin: AdminDep) -> ArtistOut:
    artist = catalog.create_artist(session, **body.model_dump())
    session.refresh(artist)
    return ArtistOut.model_validate(artist)


@router.get("/artists/{artist_id}", response_model=ArtistOut)
def get_artist(artist_id: uuid.UUID, session: SessionDep) -> ArtistOut:
    return ArtistOut.model_validate(catalog.get_artist(session, artist_id))


@router.get("/artists", response_model=ArtistOut)
def find_artist(handle: Annotated[str, Query(min_length=3)], session: SessionDep) -> ArtistOut:
    return ArtistOut.model_validate(catalog.get_artist_by_handle(session, handle))


@router.post(
    "/artists/{artist_id}/listings",
    response_model=ListingOut,
    status_code=status.HTTP_201_CREATED,
)
def create_listing(
    artist_id: uuid.UUID,
    body: ListingCreate,
    session: SessionDep,
    _admin: AdminDep,
    response: Response,
) -> ListingOut:
    listing = catalog.create_listing(session, artist_id, **body.model_dump())
    session.refresh(listing)
    response.headers["ETag"] = _etag(listing)
    return listing_out(listing)


@router.get("/listings/{listing_id}", response_model=ListingOut)
def get_listing(listing_id: uuid.UUID, session: SessionDep, response: Response) -> ListingOut:
    listing = catalog.get_listing(session, listing_id)
    response.headers["ETag"] = _etag(listing)
    return listing_out(listing)


@router.get("/listings", response_model=ListingPageOut)
def list_listings(
    session: SessionDep,
    artist_id: uuid.UUID | None = None,
    kind: ListingKind | None = None,
    status_filter: Annotated[ListingStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> ListingPageOut:
    page = catalog.list_listings(
        session, artist_id=artist_id, kind=kind, status=status_filter, limit=limit, cursor=cursor
    )
    return ListingPageOut(
        items=[listing_out(item) for item in page.items], next_cursor=page.next_cursor
    )


@router.patch("/listings/{listing_id}", response_model=ListingOut)
def update_listing(
    listing_id: uuid.UUID,
    body: ListingPatch,
    session: SessionDep,
    _admin: AdminDep,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
) -> ListingOut:
    expected = parse_if_match(if_match)
    listing = catalog.update_listing(
        session, listing_id, expected_version=expected, **body.model_dump(exclude_unset=True)
    )
    session.refresh(listing)
    response.headers["ETag"] = _etag(listing)
    return listing_out(listing)
