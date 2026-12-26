"""Indian currency formatting helpers."""

from __future__ import annotations

import math


def format_inr(amount: float | int) -> str:
    """Format a number with Indian comma grouping (e.g., 250000 -> '2,50,000').

    Drops trailing '.00' for whole-rupee values; keeps two decimal digits otherwise.
    """
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise ValueError("amount must be numeric")
    if not math.isfinite(amount):
        raise ValueError("amount must be finite")

    sign = "-" if amount < 0 else ""
    abs_val = abs(amount)

    rounded_2 = round(float(abs_val), 2)
    is_whole = math.isclose(rounded_2, round(rounded_2), abs_tol=1e-9)

    if is_whole:
        integer_part = str(int(round(rounded_2)))
        decimal_part = ""
    else:
        formatted = f"{rounded_2:.2f}"
        integer_part, dec = formatted.split(".")
        decimal_part = f".{dec}"

    if len(integer_part) <= 3:
        grouped = integer_part
    else:
        last_three = integer_part[-3:]
        leading = integer_part[:-3]
        groups: list[str] = []
        while len(leading) > 2:
            groups.append(leading[-2:])
            leading = leading[:-2]
        if leading:
            groups.append(leading)
        groups.reverse()
        grouped = ",".join(groups) + "," + last_three

    return f"{sign}{grouped}{decimal_part}"
