"""Money as integer centimes — the one place centimes<->display conversion
happens. `Decimal`/`str` are fine on the way in during parsing; nothing but
`int` is ever stored or summed. A `float` anywhere here is a defect, so every
entry point rejects it loudly rather than silently truncating it.
"""

import re

_THOUSANDS_CHARS = "\u0020\u00a0\u202f"  # space, no-break space, narrow no-break space
_STRIP_THOUSANDS_RE = re.compile(rf"[{re.escape(_THOUSANDS_CHARS)}.]")
_STRIP_SPACES_RE = re.compile(rf"[{re.escape(_THOUSANDS_CHARS)}]")


def _reject_float(value: object, *, what: str = "amount") -> None:
    if isinstance(value, float):
        raise TypeError(f"{what} must not be a float ({value!r}) — money is integer centimes")


def parse_centimes(value: str) -> int:
    """Parse a French-formatted amount string into signed integer centimes.

    Accepts a decimal comma (`"12,34"`), an optional leading `-`/`+`, an
    optional `€`/`EUR` marker, and thousands separators (space, non-breaking
    space, or `.`) around the integer part. A plain `.` decimal (`"12.34"`)
    is also accepted for programmatic callers. Never accepts a `float`.
    """
    _reject_float(value)
    if not isinstance(value, str):
        raise TypeError(f"parse_centimes expects a str, got {type(value).__name__}")

    text = value.strip()
    if not text:
        raise ValueError("amount string is empty")

    text = text.replace("€", "").replace("EUR", "").strip()

    negative = False
    if text.startswith("-"):
        negative = True
        text = text[1:].strip()
    elif text.startswith("+"):
        text = text[1:].strip()

    if "," in text:
        integer_part, _, fraction_part = text.rpartition(",")
        integer_part = _STRIP_THOUSANDS_RE.sub("", integer_part)
    elif "." in text:
        integer_part, _, fraction_part = text.rpartition(".")
        integer_part = _STRIP_SPACES_RE.sub("", integer_part)
    else:
        integer_part, fraction_part = _STRIP_SPACES_RE.sub("", text), ""

    integer_part = integer_part or "0"
    if not integer_part.isdigit() or (fraction_part and not fraction_part.isdigit()):
        raise ValueError(f"invalid amount: {value!r}")
    if len(fraction_part) > 2:
        raise ValueError(f"invalid amount: {value!r} (more than 2 decimal places)")

    fraction_part = (fraction_part + "00")[:2]
    cents = int(integer_part) * 100 + int(fraction_part)
    return -cents if negative else cents


def format_centimes(cents: int, *, with_currency: bool = True) -> str:
    """Format signed integer centimes as a French-locale amount, e.g.
    `123456` -> `"1 234,56 €"`, `-500` -> `"-5,00 €"`."""
    _reject_float(cents)
    if not isinstance(cents, int) or isinstance(cents, bool):
        raise TypeError(f"format_centimes expects an int, got {type(cents).__name__}")

    negative = cents < 0
    euros, remainder = divmod(abs(cents), 100)
    grouped_euros = f"{euros:,}".replace(",", " ")
    amount = f"{grouped_euros},{remainder:02d}"
    if with_currency:
        amount = f"{amount} €"
    return f"-{amount}" if negative else amount


def sum_centimes(amounts: list[int]) -> int:
    """Sum a list of integer-centime amounts, rejecting any non-int (float
    especially) entry."""
    total = 0
    for amount in amounts:
        _reject_float(amount)
        if not isinstance(amount, int) or isinstance(amount, bool):
            raise TypeError(f"sum_centimes expects ints, got {type(amount).__name__}")
        total += amount
    return total


def divide_centimes(total: int, parts: int) -> int:
    """Integer division rounded to nearest, half away from zero.

    Averaging or apportioning money still has to land on whole centimes, and
    `//` alone drifts the wrong way for negative amounts — which is all of
    spending. `parts <= 0` yields 0 rather than raising: every caller is an
    average over a window that can legitimately be empty.
    """
    if parts <= 0:
        return 0
    sign = -1 if total < 0 else 1
    return sign * ((abs(total) * 2 + parts) // (parts * 2))
