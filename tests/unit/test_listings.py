import pytest

from artfary.domain.catalog import ListingKind
from artfary.domain.listings import (
    ListingRuleError,
    ListingStatus,
    check_editable,
    check_transition,
    initial_stock,
    validate_prices,
)


@pytest.mark.parametrize(
    ("kind", "edition_size", "expected"),
    [
        (ListingKind.ORIGINAL, None, 1),
        (ListingKind.EDITION, 25, 25),
        (ListingKind.OPEN_PRINT, None, None),
        (ListingKind.GIFT_CARD, None, None),
    ],
)
def test_initial_stock(kind, edition_size, expected):
    assert initial_stock(kind, edition_size) == expected


@pytest.mark.parametrize(
    ("kind", "edition_size"),
    [(ListingKind.EDITION, None), (ListingKind.EDITION, 0), (ListingKind.ORIGINAL, 3)],
)
def test_invalid_stock(kind, edition_size):
    with pytest.raises(ListingRuleError):
        initial_stock(kind, edition_size)


def test_prices_are_normalised_and_validated():
    assert validate_prices({"eur": 4500}) == {"EUR": 4500}
    with pytest.raises(ListingRuleError):
        validate_prices({"SEK": 100})
    with pytest.raises(ListingRuleError):
        validate_prices({"USD": 0})


def test_transitions():
    check_transition(ListingStatus.DRAFT, ListingStatus.ACTIVE, price_count=1)
    check_transition(ListingStatus.ACTIVE, ListingStatus.ACTIVE, price_count=1)
    with pytest.raises(ListingRuleError):
        check_transition(ListingStatus.DRAFT, ListingStatus.ACTIVE, price_count=0)
    with pytest.raises(ListingRuleError):
        check_transition(ListingStatus.ARCHIVED, ListingStatus.ACTIVE, price_count=1)
    with pytest.raises(ListingRuleError):
        check_transition(ListingStatus.ACTIVE, ListingStatus.DRAFT, price_count=1)


def test_archived_is_not_editable():
    check_editable(ListingStatus.ACTIVE)
    with pytest.raises(ListingRuleError):
        check_editable(ListingStatus.ARCHIVED)
