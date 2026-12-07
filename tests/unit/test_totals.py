from decimal import Decimal

import pytest

from artfary.domain.catalog import ListingKind
from artfary.domain.pricing import Coupon, DiscountKind, LineDiscount, PricingError
from artfary.domain.regions import get_region
from artfary.domain.totals import CartLine, compute_cart_totals

WELCOME10 = Coupon("WELCOME10", DiscountKind.PERCENT, percent=Decimal("10"))


def test_us_exclusive_cart_with_line_discount_and_coupon():
    # Original 1200.00 + two editions at 80.00 with 10% artist promo, WELCOME10 coupon.
    # Coupon base 120000 + 14400 = 134400 -> 13440, split 12000 : 1440.
    # Shipping: tubes free above 150.00, crate 95.00.
    # Tax CA 7.25% invoice-level, shipping untaxed: 120960 * 0.0725 = 8769.6 -> 8770.
    totals = compute_cart_totals(
        get_region("US-CA"),
        [
            CartLine("l1", "orig-1", ListingKind.ORIGINAL, 120000, 1),
            CartLine(
                "l2",
                "ed-7",
                ListingKind.EDITION,
                8000,
                2,
                line_discount=LineDiscount(DiscountKind.PERCENT, percent=Decimal("10")),
            ),
        ],
        WELCOME10,
    )
    assert totals.subtotal == 136000
    assert totals.line_discounts == 1600
    assert totals.coupon_discount == 13440
    assert totals.line("l1").net == 108000
    assert totals.line("l2").net == 12960
    assert totals.shipping == 9500
    assert totals.shipping_tax == 0
    assert totals.tax == 8770
    assert (totals.line("l1").tax, totals.line("l2").tax) == (7830, 940)
    assert totals.line("l2").total == 12960 + 940
    assert totals.total == 120960 + 9500 + 8770
    assert totals.cash_rounding == 0


def test_vat_inclusive_mixed_cart_with_gift_card():
    # DE: original (7%), print (19%) and a gift card (exempt, digital).
    # Merchandise that ships is 53000 >= 12500, so tubes ship free; the crate costs 85.00.
    # Shipping 8500 splits over shipped goods 50000 : 3000 -> 8019 : 481.
    # 7%: 58019 * 7/107 = 3795.64 -> 3796 (3271 goods + 525 shipping).
    # 19%: 3481 * 19/119 = 555.79 -> 556 (479 goods + 77 shipping).
    totals = compute_cart_totals(
        get_region("DE"),
        [
            CartLine("o", "orig-2", ListingKind.ORIGINAL, 50000, 1),
            CartLine("p", "print-9", ListingKind.OPEN_PRINT, 3000, 1),
            CartLine("g", "gift-25", ListingKind.GIFT_CARD, 2500, 1),
        ],
    )
    assert totals.tax_inclusive
    assert totals.shipping == 8500
    assert totals.line("o").tax == 3271
    assert totals.line("p").tax == 479
    assert totals.line("g").tax == 0
    assert totals.shipping_tax == 602
    assert totals.tax == 4352
    assert totals.total == 50000 + 3000 + 2500 + 8500


def test_swiss_cash_rounding():
    # CH 8.1% inclusive with shipping at the standard rate, total rounded to 0.05.
    # 2993 + 1100 shipping = 4093 -> 4095 (+2). Tax: 4093 * 8.1/108.1 = 306.69 -> 307.
    totals = compute_cart_totals(
        get_region("CH"), [CartLine("p", "print-1", ListingKind.OPEN_PRINT, 2993, 1)]
    )
    assert totals.shipping == 1100
    assert totals.tax == 307
    assert totals.shipping_tax == 83
    assert totals.cash_rounding == 2
    assert totals.total == 4095


def test_rejected_coupon_is_reported_not_applied():
    coupon = Coupon(
        "BIGSPEND", DiscountKind.PERCENT, percent=Decimal("15"),
        min_eligible_subtotal={"USD": 50000},
    )
    totals = compute_cart_totals(
        get_region("US-OR"),
        [CartLine("p", "print-1", ListingKind.OPEN_PRINT, 4500, 1)],
        coupon,
    )
    assert totals.coupon_discount == 0
    assert totals.coupon_rejection == "BELOW_MINIMUM"
    assert totals.total == 4500 + 1200


def test_snapshot_is_json_safe():
    import json

    totals = compute_cart_totals(
        get_region("FR"), [CartLine("o", "orig-3", ListingKind.ORIGINAL, 90000, 1)]
    )
    snapshot = totals.to_snapshot()
    assert json.loads(json.dumps(snapshot))["lines"][0]["tax_rate"] == "5.5"


def test_empty_cart_is_rejected():
    with pytest.raises(PricingError):
        compute_cart_totals(get_region("US-CA"), [])
