"""Corrected LOANCALC port: Decimal, half away from zero, COBOL truncation."""

from __future__ import annotations

import json
import sys
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal


def fit(value: Decimal, digits: int, scale: int, signed: bool) -> Decimal:
    quantum = Decimal(10) ** -scale
    number = value.quantize(quantum, rounding=ROUND_HALF_UP)
    if not signed and number < 0:
        number = -number
    factor = Decimal(10) ** scale
    scaled = int(number * factor)
    limit = 10**digits
    if abs(scaled) >= limit:
        sign = -1 if scaled < 0 else 1
        scaled = sign * (abs(scaled) % limit)
        number = (Decimal(scaled) / factor).quantize(quantum, rounding=ROUND_DOWN)
    return number


def money(value: Decimal) -> str:
    return format(value, "f")


def main() -> None:
    data = json.load(sys.stdin, parse_float=Decimal, parse_int=Decimal)
    balance = Decimal(data["balance"])
    rate = Decimal(data["rate"])
    days_late = int(data["days_late"])
    interest = fit(balance * rate, 9, 2, True)
    late_fee = fit(balance * Decimal("0.02"), 9, 2, True) if days_late > 30 else Decimal("0.00")
    new_balance = fit(balance + interest + late_fee, 7, 2, True)
    sys.stdout.write(
        "{"
        f'"interest": {money(interest)}, '
        f'"late_fee": {money(late_fee)}, '
        f'"new_balance": {money(new_balance)}'
        "}"
    )


if __name__ == "__main__":
    main()
