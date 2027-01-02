"""Corrected LOANCALC port: Decimal, half away from zero, COBOL truncation.

Inputs are first stored into the LOAN-IN pictures (extra decimals and
high-order digits dropped, sign dropped on unsigned fields), exactly as the
COBOL program sees them after ACCEPT LOAN-IN.
"""

from __future__ import annotations

import json
import sys
from decimal import ROUND_DOWN, ROUND_HALF_UP, Context, Decimal, localcontext


def _exact_context(value: Decimal, scale: int) -> Context:
    return Context(prec=max(64, value.adjusted() + scale + 8))


def fit(value: Decimal, digits: int, scale: int, signed: bool, rounded: bool) -> Decimal:
    """Store value into PIC [S]9(digits-scale)V9(scale) like COBOL MOVE / COMPUTE."""
    with localcontext(_exact_context(value, scale)):
        quantum = Decimal(10) ** -scale
        number = value.quantize(quantum, rounding=ROUND_HALF_UP if rounded else ROUND_DOWN)
        if not signed and number < 0:
            number = -number
        factor = Decimal(10) ** scale
        scaled = int(number * factor)
        limit = 10**digits
        if abs(scaled) >= limit:
            sign = -1 if scaled < 0 else 1
            scaled = sign * (abs(scaled) % limit)
            number = (Decimal(scaled) / factor).quantize(quantum)
        return number


def money(value: Decimal) -> str:
    return format(value, "f")


def main() -> None:
    data = json.load(sys.stdin, parse_float=Decimal, parse_int=Decimal)
    balance = fit(Decimal(data["balance"]), 9, 2, True, False)  # S9(7)V99
    rate = fit(Decimal(data["rate"]), 4, 3, False, False)  # 9V999
    days_late = fit(Decimal(data["days_late"]), 4, 0, False, False)  # 9(4)
    interest = fit(balance * rate, 9, 2, True, True)
    late_fee = fit(balance * Decimal("0.02"), 9, 2, True, True) if days_late > 30 else Decimal("0.00")
    new_balance = fit(balance + interest + late_fee, 7, 2, True, True)
    sys.stdout.write(
        "{"
        f'"interest": {money(interest)}, '
        f'"late_fee": {money(late_fee)}, '
        f'"new_balance": {money(new_balance)}'
        "}"
    )


if __name__ == "__main__":
    main()
