"""Fixed-precision money handling.

Binary floats are rejected everywhere: every amount entering the posting
engine is converted to ``Decimal`` and rounded once, with an explicit rule.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MINOR_UNITS = Decimal("0.01")  # INR paise; per-currency precision is a later extension
ZERO = Decimal("0.00")


class MoneyError(ValueError):
    """Raised when a value cannot be used as a money amount."""


def to_money(value: object) -> Decimal:
    """Convert ``value`` to a rounded ``Decimal`` amount.

    Accepts ``Decimal``, ``int`` and numeric strings. Floats are refused,
    because ``0.1 + 0.2`` style errors must never reach a ledger.
    """
    if isinstance(value, bool):
        raise MoneyError("booleans are not money")
    if isinstance(value, float):
        raise MoneyError(f"float amounts are not allowed: {value!r}; pass a string or Decimal")
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, (int, str)):
        try:
            amount = Decimal(value)
        except InvalidOperation as exc:
            raise MoneyError(f"not a number: {value!r}") from exc
    else:
        raise MoneyError(f"unsupported amount type: {type(value).__name__}")
    if not amount.is_finite():
        raise MoneyError(f"amount must be finite: {value!r}")
    return amount.quantize(MINOR_UNITS, rounding=ROUND_HALF_UP)


def fmt(amount: Decimal) -> str:
    """Format an amount with Indian digit grouping, e.g. 1,23,456.00."""
    sign = "-" if amount < 0 else ""
    amount = abs(amount).quantize(MINOR_UNITS)
    whole, frac = f"{amount:.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}{whole}.{frac}"
