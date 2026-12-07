from decimal import Decimal

import pytest

from artfary.domain.catalog import ListingKind
from artfary.domain.pricing import (
    Coupon,
    CouponRejection,
    DiscountKind,
    LineDiscount,
    PricingError,
    PricingLine,
    price_lines,
)

PRINT = ListingKind.EDITION
GIFT = ListingKind.GIFT_CARD


def pct(value: str) -> LineDiscount:
    return LineDiscount(DiscountKind.PERCENT, percent=Decimal(value))


def coupon_pct(value: str, **kw) -> Coupon:
    return Coupon("SAVE", DiscountKind.PERCENT, percent=Decimal(value), **kw)


class TestLineDiscount:
    def test_percent_of_line_subtotal(self):
        assert pct("15").amount_for(2500, 3) == 1125

    def test_percent_rounds_half_up(self):
        assert pct("15").amount_for(999, 1) == 150  # 149.85

    def test_fixed_per_unit_capped_at_subtotal(self):
        fixed = LineDiscount(DiscountKind.FIXED, amount_per_unit=300)
        assert fixed.amount_for(500, 2) == 600
        big = LineDiscount(DiscountKind.FIXED, amount_per_unit=700)
        assert big.amount_for(500, 2) == 1000

    @pytest.mark.parametrize("bad", ["0", "-5", "100.01"])
    def test_invalid_percent(self, bad):
        with pytest.raises(PricingError):
            pct(bad)


class TestCoupon:
    def test_coupon_applies_to_post_line_discount_subtotal(self):
        result = price_lines(
            [
                PricingLine("a", PRINT, 10000, 1, line_discount=pct("20")),
                PricingLine("b", PRINT, 5000, 1),
            ],
            coupon_pct("10"),
            "USD",
        )
        # eligible subtotal is 8000 + 5000 = 13000, not the 15000 gross
        assert result.coupon_discount == 1300
        a, b = result.lines
        assert (a.coupon_discount, b.coupon_discount) == (800, 500)
        assert (a.net, b.net) == (7200, 4500)

    def test_gift_cards_are_never_discounted(self):
        result = price_lines(
            [PricingLine("p", PRINT, 4000, 1), PricingLine("g", GIFT, 5000, 1)],
            coupon_pct("25"),
            "USD",
        )
        assert result.coupon_discount == 1000
        assert result.lines[1].coupon_discount == 0
        assert result.lines[1].net == 5000

    def test_only_gift_cards_rejects_coupon(self):
        result = price_lines([PricingLine("g", GIFT, 5000, 1)], coupon_pct("10"), "USD")
        assert result.coupon_discount == 0
        assert result.coupon_rejection is CouponRejection.NO_ELIGIBLE_LINES

    def test_minimum_subtotal(self):
        coupon = coupon_pct("10", min_eligible_subtotal={"USD": 5000})
        result = price_lines([PricingLine("p", PRINT, 4000, 1)], coupon, "USD")
        assert result.coupon_rejection is CouponRejection.BELOW_MINIMUM
        assert result.coupon_discount == 0

    def test_percent_cap(self):
        coupon = coupon_pct("50", max_discount={"USD": 2000})
        result = price_lines([PricingLine("p", PRINT, 10000, 1)], coupon, "USD")
        assert result.coupon_discount == 2000

    def test_fixed_coupon_in_unsupported_currency(self):
        coupon = Coupon("TENOFF", DiscountKind.FIXED, amounts={"USD": 1000})
        result = price_lines([PricingLine("p", PRINT, 4000, 1)], coupon, "EUR")
        assert result.coupon_rejection is CouponRejection.CURRENCY_NOT_SUPPORTED
        assert result.coupon_discount == 0

    def test_fixed_coupon_capped_at_eligible_subtotal(self):
        coupon = Coupon("BIG", DiscountKind.FIXED, amounts={"USD": 3000})
        result = price_lines([PricingLine("p", PRINT, 2000, 1)], coupon, "USD")
        assert result.coupon_discount == 2000
        assert result.lines[0].net == 0

    def test_allocation_sums_exactly(self):
        result = price_lines(
            [
                PricingLine("a", PRINT, 333, 1),
                PricingLine("b", PRINT, 333, 1),
                PricingLine("c", PRINT, 334, 1),
            ],
            coupon_pct("10"),
            "USD",
        )
        assert [line.coupon_discount for line in result.lines] == [33, 33, 34]
        assert sum(line.coupon_discount for line in result.lines) == result.coupon_discount


class TestValidation:
    def test_empty_cart(self):
        with pytest.raises(PricingError):
            price_lines([], None, "USD")

    def test_quantity_must_be_positive(self):
        with pytest.raises(PricingError):
            price_lines([PricingLine("a", PRINT, 100, 0)], None, "USD")

    def test_duplicate_line_ids(self):
        with pytest.raises(PricingError):
            price_lines(
                [PricingLine("a", PRINT, 100, 1), PricingLine("a", PRINT, 200, 1)], None, "USD"
            )
