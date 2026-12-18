"""Corrected SAVINGS port: Decimal, half away from zero, COBOL truncation.

Inputs are first stored into the ACCT-IN pictures (extra decimals and
high-order digits dropped, sign dropped on unsigned fields), exactly as the
COBOL program sees them after ACCEPT ACCT-IN.
"""

from __future__ import annotations

import json
import sys
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal


def fit(value: Decimal, digits: int, scale: int, signed: bool, rounded: bool) -> Decimal:
    """Store value into PIC [S]9(digits-scale)V9(scale) like COBOL MOVE / COMPUTE."""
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


def main() -> None:
    data = json.load(sys.stdin, parse_float=Decimal, parse_int=Decimal)
    balance = fit(Decimal(data["balance"]), 11, 2, True, False)  # S9(9)V99
    annual_rate = fit(Decimal(data["annual_rate"]), 4, 2, False, False)  # 99V99
    days = fit(Decimal(data["days_in_month"]), 2, 0, False, False)  # 99
    customer_type = fit(Decimal(data["customer_type"]), 1, 0, False, False)  # 9
    rate = annual_rate
    if customer_type == 2:
        rate = fit(rate + Decimal("1.50"), 4, 2, False, False)  # ADD 1.50 TO WS-RATE (99V99)
    gross = Decimal("0.00")
    if balance > 0:
        gross = fit(balance * rate * days / Decimal(36500), 9, 2, True, True)  # S9(7)V99
    tax = Decimal("0.00")
    if customer_type != 3 and gross > 0:
        tax = fit(gross * Decimal("0.05"), 9, 2, True, True)
    new_balance = fit(balance + gross - tax, 11, 2, True, False)  # S9(9)V99
    sys.stdout.write(
        f'{{"gross_interest": {gross:f}, "tax_withheld": {tax:f}, "new_balance": {new_balance:f}}}'
    )


if __name__ == "__main__":
    main()
