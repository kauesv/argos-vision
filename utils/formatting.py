from decimal import Decimal


def format_money_usd(value: Decimal) -> str:
    """Format a monetary value as USD with fixed precision.

    This is separated so presentation rules for cost reports live outside
    command handlers. The main reason is to keep Discord-facing rendering
    consistent anywhere the application exposes LLM spending.
    """

    return f"US$ {value:.6f}"


def format_int_ptbr(value: int) -> str:
    """Format integers with Brazilian thousands separators.

    This helper exists because the bot messages are written in Portuguese and
    should present large token counts in a familiar format. Keeping it in one
    place avoids ad hoc string replacements across commands.
    """

    return f"{value:,}".replace(",", ".")
