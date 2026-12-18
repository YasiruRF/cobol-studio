"""Intentionally buggy modern port of REMIT.cbl.

It reads like a faithful rewrite, but: float arithmetic, Python round()
(half to even), no high-order truncation, inputs not fitted to their PIC.
Do not "fix" this file. The corrected port is remit_fixed.py.
"""

from __future__ import annotations

import json
import sys

FLAT_FEE = 2.50


def fee_for(amount: float) -> float:
    if amount < 100:
        return FLAT_FEE
    if amount < 1000:
        return round(amount * 0.015, 2)
    return round(amount * 0.0075, 2)


def main() -> None:
    data = json.load(sys.stdin)
    amount = float(data["send_amount"])
    rate = float(data["fx_rate"])
    fee = fee_for(amount)
    lkr = round((amount - fee) * rate, 2) if amount > fee else 0.0
    sys.stdout.write(f'{{"fee": {fee:.2f}, "lkr_credited": {lkr:.2f}}}')


if __name__ == "__main__":
    main()
