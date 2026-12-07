"""Cent-level expectations for the tax engine.

Each expected value below was worked out by hand; the comments show the arithmetic.
"""

from decimal import Decimal

from artfary.domain.catalog import TaxCategory
from artfary.domain.regions import get_region
from artfary.domain.tax import (
    PriceBasis,
    RoundingLevel,
    ShippingTaxMode,
    TaxableAmount,
    TaxRules,
    compute_tax,
)
from artfary.money import Rounding

STD = TaxCategory.STANDARD
ART = TaxCategory.ART_ORIGINAL
EXEMPT = TaxCategory.EXEMPT


def item(key: str, amount: int, category: TaxCategory = STD, ships: bool = True):
    return TaxableAmount(key=key, category=category, amount=amount, ships=ships)


class TestRoundingLevel:
    def test_invoice_rounds_once_per_rate(self):
        # US-CA 7.25%: 72.5 + 72.5 = 145.0 -> 145, spread as 73 + 72
        result = compute_tax(get_region("US-CA").tax, [item("a", 1000), item("b", 1000)])
        assert result.total_tax == 145
        assert [line.tax for line in result.lines] == [73, 72]

    def test_line_rounds_each_line(self):
        # US-TX 8.25%: 82.5 -> 83 on each line
        result = compute_tax(get_region("US-TX").tax, [item("a", 1000), item("b", 1000)])
        assert result.total_tax == 166
        assert [line.tax for line in result.lines] == [83, 83]

    def test_half_even(self):
        rules = TaxRules(
            basis=PriceBasis.EXCLUSIVE,
            rates={STD: Decimal("10")},
            rounding=Rounding.HALF_EVEN,
            level=RoundingLevel.LINE,
            shipping_tax=ShippingTaxMode.NONE,
        )
        result = compute_tax(rules, [item("a", 25), item("b", 35)])
        assert [line.tax for line in result.lines] == [2, 4]  # 2.5 -> 2, 3.5 -> 4


class TestRates:
    def test_reduced_rate_falls_back_to_standard(self):
        assert get_region("US-CA").tax.rate_for(ART) == Decimal("7.25")
        assert get_region("FR").tax.rate_for(ART) == Decimal("5.5")

    def test_exempt_is_always_zero(self):
        assert get_region("DE").tax.rate_for(EXEMPT) == 0

    def test_zero_rate_region(self):
        result = compute_tax(get_region("US-OR").tax, [item("a", 99999)], shipping=1200)
        assert result.total_tax == 0
        assert result.shipping_base == 1200


class TestShippingTax:
    def test_none_leaves_shipping_untaxed(self):
        result = compute_tax(get_region("US-CA").tax, [item("a", 4000)], shipping=1200)
        assert result.shipping_tax == 0
        assert result.shipping_base == 1200

    def test_proportional_mixed_taxable_and_exempt(self):
        # US-NY 8.875%, invoice rounding. Shipping 1200 split over shipped goods by value:
        # weights 4000 : 5000 -> 533 : 667. The exempt share carries no tax.
        # Standard group: (4000 + 533) * 0.08875 = 402.30375 -> 402, spread 355 + 47.
        rules = get_region("US-NY").tax
        result = compute_tax(
            rules, [item("print", 4000), item("exempt", 5000, EXEMPT)], shipping=1200
        )
        assert result.for_key("print").tax == 355
        assert result.for_key("exempt").tax == 0
        assert result.shipping_tax == 47
        assert result.total_tax == 402

    def test_proportional_ignores_goods_that_do_not_ship(self):
        # A digital gift card takes no share of shipping: all 1200 lands on the print.
        # (4000 + 1200) * 0.08875 = 461.5 -> 462, spread 355 + 107.
        rules = get_region("US-NY").tax
        result = compute_tax(
            rules,
            [item("print", 4000), item("gift", 5000, EXEMPT, ships=False)],
            shipping=1200,
        )
        assert result.shipping_tax == 107
        assert result.total_tax == 462

    def test_proportional_without_shipped_value_uses_standard_rate(self):
        # Fully discounted goods: shipping alone, 1000 * 0.08875 = 88.75 -> 89
        result = compute_tax(get_region("US-NY").tax, [item("a", 0)], shipping=1000)
        assert result.shipping_tax == 89

    def test_vat_inclusive_mixed_rates(self):
        # DE: original at 7%, print at 19%, shipping 1000 split 50000 : 3000 -> 943 : 57.
        # 7% group: 50943 * 7/107 = 3332.72 -> 3333, spread 3271 + 62.
        # 19% group: 3057 * 19/119 = 488.09 -> 488, spread 479 + 9.
        rules = get_region("DE").tax
        result = compute_tax(rules, [item("orig", 50000, ART), item("print", 3000)], 1000)
        assert result.for_key("orig").tax == 3271
        assert result.for_key("orig").base == 50000 - 3271
        assert result.for_key("print").tax == 479
        assert result.shipping_tax == 71
        assert result.shipping_base == 1000 - 71
        assert result.total_tax == 3333 + 488
        assert {s.rate: s.tax for s in result.by_rate} == {Decimal("7"): 3333, Decimal("19"): 488}

    def test_japan_truncates_and_taxes_shipping_at_standard_rate(self):
        # JP 10% inclusive, truncation: (3300 + 2200 + 1500) * 10/110 = 636.36 -> 636,
        # spread over 3300 : 2200 : 1500 -> 300 + 200 + 136.
        rules = get_region("JP").tax
        result = compute_tax(rules, [item("print", 3300), item("frame", 2200)], shipping=1500)
        assert [line.tax for line in result.lines] == [300, 200]
        assert result.shipping_tax == 136
        assert result.total_tax == 636
