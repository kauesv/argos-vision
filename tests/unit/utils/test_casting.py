from decimal import Decimal

from utils.casting import to_decimal, to_int


def test_to_decimal_defaults_none_to_zero() -> None:
    assert to_decimal(None) == Decimal("0")


def test_to_decimal_converts_numeric_values_through_string_representation() -> None:
    assert to_decimal(1.25) == Decimal("1.25")


def test_to_int_defaults_none_to_zero() -> None:
    assert to_int(None) == 0


def test_to_int_converts_truthy_count_values() -> None:
    assert to_int("42") == 42
