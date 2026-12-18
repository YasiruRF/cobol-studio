"""Corrected REMIT port: Decimal, half away from zero, COBOL truncation.

Inputs are first stored into the REMIT-IN pictures (extra decimals and
high-order digits dropped, sign dropped on unsigned fields), exactly as the
COBOL program sees them after ACCEPT REMIT-IN.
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
    amount = fit(Decimal(data["send_amount"]), 9, 2, False, False)  # 9(7)V99
    rate = fit(Decimal(data["fx_rate"]), 7, 4, False, False)  # 9(3)V9(4)
    if amount < 100:
        fee = Decimal("2.50")
    elif amount < 1000:
        fee = fit(amount * Decimal("0.015"), 7, 2, False, True)  # 9(5)V99
    else:
        fee = fit(amount * Decimal("0.0075"), 7, 2, False, True)
    lkr = Decimal("0.00")
    if amount > fee:
        net = fit(amount - fee, 9, 2, True, False)  # WS-NET S9(7)V99
        lkr = fit(net * rate, 11, 2, False, True)  # 9(9)V99
    sys.stdout.write(f'{{"fee": {fee:f}, "lkr_credited": {lkr:f}}}')


if __name__ == "__main__":
    main()
