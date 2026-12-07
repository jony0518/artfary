from artfary.domain.catalog import ShippingClass
from artfary.domain.regions import get_region
from artfary.domain.shipping import ShippableLine, compute_shipping

CA = get_region("US-CA").shipping


def line(cls: ShippingClass, qty: int, net: int) -> ShippableLine:
    return ShippableLine(cls, qty, net)


def test_first_and_additional_items():
    assert compute_shipping(CA, [line(ShippingClass.TUBE, 2, 6000)]) == 1200 + 400


def test_free_above_threshold_for_tubes():
    assert compute_shipping(CA, [line(ShippingClass.TUBE, 3, 15000)]) == 0


def test_crates_are_never_free():
    assert compute_shipping(CA, [line(ShippingClass.CRATE, 1, 120000)]) == 9500
    assert compute_shipping(CA, [line(ShippingClass.CRATE, 2, 240000)]) == 19000


def test_classes_are_priced_separately():
    lines = [line(ShippingClass.TUBE, 1, 2500), line(ShippingClass.FLAT, 1, 2500)]
    assert compute_shipping(CA, lines) == 1200 + 1800


def test_digital_items_do_not_count_toward_threshold():
    lines = [line(ShippingClass.TUBE, 1, 10000), line(ShippingClass.NONE, 1, 10000)]
    assert compute_shipping(CA, lines) == 1200


def test_digital_only_cart_ships_free():
    assert compute_shipping(CA, [line(ShippingClass.NONE, 2, 5000)]) == 0
