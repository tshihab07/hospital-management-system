"""Localised formatting helpers (BDT, BST, DD/MM/YYYY).

Localization is a CORE skill (CORE-10): currency is BDT (৳), dates are
``DD/MM/YYYY`` and all timestamps are Asia/Dhaka (BST).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.utils import timezone
from django.utils.formats import date_format

CURRENCY_SYMBOL = "৳"
DATE_FORMAT = "d/m/Y"
DATETIME_FORMAT = "d/m/Y H:i"

#: Number words used by :func:`amount_in_words`.
_ONES = (
    "",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
)
_TENS = (
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
)


def _two_digits(number: int) -> str:
    if number < 20:
        return _ONES[number]
    tens, ones = divmod(number, 10)
    return f"{_TENS[tens]} {_ONES[ones]}".strip()


def _three_digits(number: int) -> str:
    hundreds, remainder = divmod(number, 100)
    parts = []
    if hundreds:
        parts.append(f"{_ONES[hundreds]} Hundred")
    if remainder:
        parts.append(_two_digits(remainder))
    return " ".join(parts)


def amount_in_words(
    amount, *, currency: str = "Taka", subunit: str = "Paisa"
) -> str:
    """Render a numeric amount as English words using the lakh/crore scale.

    Used on receipts and invoices (``৳1,250.50`` ->
    ``"One Thousand Two Hundred Fifty Taka and Fifty Paisa Only"``).
    """
    try:
        value = Decimal(str(amount if amount is not None else 0))
    except (InvalidOperation, ValueError):
        value = Decimal("0")
    value = value.quantize(Decimal("0.01"))
    negative = value < 0
    value = abs(value)

    whole = int(value)
    fraction = int((value - whole) * 100)

    if whole == 0:
        words = "Zero"
    else:
        parts = []
        crore, remainder = divmod(whole, 10_000_000)
        lakh, remainder = divmod(remainder, 100_000)
        thousand, remainder = divmod(remainder, 1000)
        if crore:
            parts.append(f"{_three_digits(crore)} Crore")
        if lakh:
            parts.append(f"{_three_digits(lakh)} Lakh")
        if thousand:
            parts.append(f"{_three_digits(thousand)} Thousand")
        if remainder:
            parts.append(_three_digits(remainder))
        words = " ".join(parts)

    result = f"{words} {currency}".strip()
    if fraction:
        result = f"{result} and {_two_digits(fraction)} {subunit}"
    if negative:
        result = f"Minus {result}"
    return f"{result} Only"


def format_money(amount, *, symbol: bool = True, places: int = 2) -> str:
    """Format a numeric amount as BDT with thousands separators.

    Args:
        amount: Value convertible to :class:`~decimal.Decimal`.
        symbol: Prefix the result with the ``৳`` symbol.
        places: Number of decimal places.

    Returns:
        A display string such as ``"৳1,250.00"``.
    """
    try:
        value = Decimal(str(amount if amount is not None else 0))
    except (InvalidOperation, ValueError):
        value = Decimal("0")
    quantised = value.quantize(Decimal("1." + "0" * places))
    formatted = f"{quantised:,.{places}f}"
    return f"{CURRENCY_SYMBOL}{formatted}" if symbol else formatted


def localdate(value):
    """Return ``value`` converted to the current (Asia/Dhaka) local date."""
    if value is None:
        return None
    return timezone.localtime(value).date() if hasattr(value, "tzinfo") else value


def format_date(value, fmt: str = DATE_FORMAT) -> str:
    """Format a date/datetime using the IHMS date format."""
    if not value:
        return ""
    return date_format(value, fmt)


def format_datetime(value, fmt: str = DATETIME_FORMAT) -> str:
    """Format a datetime using the IHMS datetime format."""
    if not value:
        return ""
    return date_format(timezone.localtime(value), fmt)
