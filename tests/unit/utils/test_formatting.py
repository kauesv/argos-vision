from decimal import Decimal

from utils.formatting import format_int_ptbr, format_money_usd


def test_format_money_usd_uses_fixed_six_decimal_places() -> None:
    assert format_money_usd(Decimal("1.2")) == "US$ 1.200000"


def test_format_int_ptbr_uses_dot_thousands_separator() -> None:
    assert format_int_ptbr(1234567) == "1.234.567"
