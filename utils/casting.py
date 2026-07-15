from decimal import Decimal
from typing import Any


def to_decimal(value: Any) -> Decimal:
    """Convert heterogeneous numeric inputs to ``Decimal`` safely.

    This exists because LangSmith responses may return monetary fields as
    ``Decimal``, numeric primitives, strings, or ``None``. Centralizing the
    conversion avoids repeating defensive parsing logic in each consumer and
    keeps money arithmetic consistent.
    """

    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def to_int(value: Any) -> int:
    """Convert optional count-like values to ``int`` with a zero fallback.

    This helper exists because usage counters from integrations such as
    LangSmith can be absent (``None``). Using one conversion path keeps the
    reporting code compact and makes the defaulting behavior explicit.
    """

    return int(value or 0)
