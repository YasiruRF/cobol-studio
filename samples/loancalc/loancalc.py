"""Intentionally buggy modern port of LOANCALC.cbl.

Bugs, on purpose: float arithmetic, Python round() (half to even),
no high-order truncation, sign dropped on a negative balance.
Do not "fix" this file. The corrected port is loancalc_fixed.py.
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    data = json.load(sys.stdin)
    balance = abs(float(data["balance"]))
    rate = float(data["rate"])
    days_late = int(data["days_late"])
    interest = round(balance * rate, 2)
    late_fee = round(balance * 0.02, 2) if days_late > 30 else 0.0
    new_balance = balance + interest + late_fee
    sys.stdout.write(
        "{"
        f'"interest": {interest:.2f}, '
        f'"late_fee": {late_fee:.2f}, '
        f'"new_balance": {new_balance:.2f}'
        "}"
    )


if __name__ == "__main__":
    main()
