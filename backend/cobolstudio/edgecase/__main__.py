"""CLI: python -m cobolstudio.edgecase --mapping ... --reference ... --candidate ..."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cobolstudio.contracts.edgecase import AdapterSpec, Mapping

from .runner import demo_probe_cases, run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cobolstudio.edgecase")
    parser.add_argument("--mapping", required=True, type=Path)
    parser.add_argument("--reference", nargs="+", required=True)
    parser.add_argument("--candidate", nargs="+", required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-cases", type=int, default=50)
    parser.add_argument("--probes", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)

    mapping = Mapping.model_validate_json(args.mapping.read_text(encoding="utf-8"))
    paths = {item.json_path for item in mapping.fields if item.direction == "in"}
    cases = None
    if args.probes and {"balance", "rate", "days_late"} <= paths:
        cases = demo_probe_cases()
    result = run(
        _spec(args.reference),
        _spec(args.candidate),
        mapping,
        seed=args.seed,
        max_cases=args.max_cases,
        cases=cases,
    )
    json.dump({"summary": result.summary.model_dump()}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 1 if result.summary.mismatched or result.summary.errored else 0


def _spec(command: list[str]) -> AdapterSpec:
    return AdapterSpec(name=" ".join(command), kind="command", command=command)


if __name__ == "__main__":
    raise SystemExit(main())
