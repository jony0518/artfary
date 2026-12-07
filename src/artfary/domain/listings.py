"""Listing rules: stock model per kind, status transitions, price books."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from artfary.domain.catalog import ListingKind
from artfary.money import UnknownCurrency, exponent

MAX_EDITION_SIZE = 10_000


class ListingStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class ListingRuleError(ValueError):
    """A listing change that the catalog rules do not allow."""


ALLOWED_TRANSITIONS: dict[ListingStatus, frozenset[ListingStatus]] = {
    ListingStatus.DRAFT: frozenset({ListingStatus.ACTIVE, ListingStatus.ARCHIVED}),
    ListingStatus.ACTIVE: frozenset({ListingStatus.ARCHIVED}),
    ListingStatus.ARCHIVED: frozenset(),
}


def initial_stock(kind: ListingKind, edition_size: int | None) -> int | None:
    """Stock total for a new listing; ``None`` means unlimited."""
    if kind is ListingKind.EDITION:
        if edition_size is None or not (1 <= edition_size <= MAX_EDITION_SIZE):
            raise ListingRuleError(f"an edition needs an edition_size in 1..{MAX_EDITION_SIZE}")
        return edition_size
    if edition_size is not None:
        raise ListingRuleError(f"edition_size is only valid for EDITION, not {kind}")
    if kind is ListingKind.ORIGINAL:
        return 1
    return None


def validate_prices(prices: Mapping[str, int]) -> dict[str, int]:
    clean: dict[str, int] = {}
    for currency, amount in prices.items():
        code = currency.upper()
        try:
            exponent(code)
        except UnknownCurrency:
            raise ListingRuleError(f"unsupported currency {currency!r}") from None
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise ListingRuleError(f"price for {code} must be a positive integer of minor units")
        clean[code] = amount
    return clean


def check_transition(current: ListingStatus, target: ListingStatus, price_count: int) -> None:
    if target == current:
        return
    if target not in ALLOWED_TRANSITIONS[current]:
        raise ListingRuleError(f"cannot move a listing from {current} to {target}")
    if target is ListingStatus.ACTIVE and price_count == 0:
        raise ListingRuleError("a listing needs at least one price before it can go live")


def check_editable(status: ListingStatus) -> None:
    if status is ListingStatus.ARCHIVED:
        raise ListingRuleError("archived listings cannot be changed")
