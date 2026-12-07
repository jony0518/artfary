from decimal import Decimal

import pytest

from artfary.money import (
    CurrencyMismatch,
    Money,
    Rounding,
    UnknownCurrency,
    allocate,
    money_sum,
    round_to_increment,
)


class TestMoney:
    def test_from_decimal_uses_named_rounding(self):
        assert Money.from_decimal("12.345", "USD").amount == 1235
        assert Money.from_decimal("12.345", "USD", Rounding.HALF_EVEN).amount == 1234
        assert Money.from_decimal("12.349", "USD", Rounding.DOWN).amount == 1234

    def test_zero_decimal_currency(self):
        assert Money.from_decimal("1500.5", "JPY").amount == 1501
        assert Money(1500, "JPY").format() == "JPY 1500"

    def test_format_and_to_decimal(self):
        assert Money(1234, "USD").format() == "USD 12.34"
        assert Money(5, "EUR").to_decimal() == Decimal("0.05")

    def test_rejects_non_integer_amounts(self):
        with pytest.raises(TypeError):
            Money(1.5, "USD")  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            Money(True, "USD")  # type: ignore[arg-type]

    def test_rejects_unknown_currency(self):
        with pytest.raises(UnknownCurrency):
            Money(1, "XXX")

    def test_arithmetic_requires_same_currency(self):
        assert Money(100, "USD") + Money(50, "USD") == Money(150, "USD")
        with pytest.raises(CurrencyMismatch):
            Money(100, "USD") + Money(50, "EUR")
        with pytest.raises(CurrencyMismatch):
            _ = Money(100, "USD") < Money(50, "EUR")

    def test_scale(self):
        assert Money(1000, "USD").scale(Decimal("0.0725"), Rounding.HALF_UP).amount == 73
        assert Money(1000, "USD").scale(Decimal("0.0725"), Rounding.HALF_EVEN).amount == 72

    def test_money_sum(self):
        assert money_sum([Money(1, "GBP"), Money(2, "GBP")], "GBP") == Money(3, "GBP")
        assert money_sum([], "GBP") == Money(0, "GBP")


class TestAllocate:
    def test_even_split_gives_remainder_to_earliest(self):
        assert allocate(100, [1, 1, 1]) == [34, 33, 33]

    def test_largest_remainder_wins(self):
        assert allocate(100, [333, 333, 334]) == [33, 33, 34]
        assert allocate(5, [3, 3, 3]) == [2, 2, 1]

    def test_zero_weights_get_nothing(self):
        assert allocate(10, [0, 5, 5]) == [0, 5, 5]

    def test_negative_total(self):
        assert allocate(-7, [1, 1]) == [-4, -3]

    def test_zero_total(self):
        assert allocate(0, [0, 0]) == [0, 0]

    def test_nonzero_total_needs_weight(self):
        with pytest.raises(ValueError):
            allocate(1, [0, 0])

    def test_negative_weight_rejected(self):
        with pytest.raises(ValueError):
            allocate(10, [5, -1])

    @pytest.mark.parametrize("total", [1, 7, 99, 1000, 12345, -431])
    def test_parts_always_sum_to_total(self, total):
        weights = [17, 0, 3, 250, 9, 1]
        parts = allocate(total, weights)
        assert sum(parts) == total
        assert parts[1] == 0


class TestCashRounding:
    @pytest.mark.parametrize(
        ("amount", "expected"),
        [(1230, 1230), (1232, 1230), (1233, 1235), (1237, 1235), (1238, 1240)],
    )
    def test_rounds_to_five_rappen(self, amount, expected):
        assert round_to_increment(amount, 5) == expected

    def test_increment_one_is_identity(self):
        assert round_to_increment(1233, 1) == 1233

    def test_increment_must_be_positive(self):
        with pytest.raises(ValueError):
            round_to_increment(100, 0)
