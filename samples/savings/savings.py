"""Intentionally buggy modern port of SAVINGS.cbl.

It reads like a faithful rewrite, but: float arithmetic, Python round()
(half to even), no high-order truncation, inputs not fitted to their PIC.
Do not "fix" this file. The corrected port is savings_fixed.py.
"""

from __future__ import annotations

import json
import sys

SENIOR, MINOR = 2, 3
SENIOR_BONUS = 1.50
TAX_RATE = 0.05


def main() -> None:
    data = json.load(sys.stdin)
    balance = float(data["balance"])
    rate = float(data["annual_rate"])
    days = int(data["days_in_month"])
    customer_type = int(data["customer_type"])
    if customer_type == SENIOR:
        rate += SENIOR_BONUS
    gross = round(balance * rate * days / 36500, 2) if balance > 0 else 0.0
    tax = 0.0 if customer_type == MINOR or gross <= 0 else round(gross * TAX_RATE, 2)
    new_balance = balance + gross - tax
    sys.stdout.write(
        f'{{"gross_interest": {gross:.2f}, "tax_withheld": {tax:.2f}, "new_balance": {new_balance:.2f}}}'
    )


if __name__ == "__main__":
    main()
