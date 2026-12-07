"""CLI: python -m cobolstudio.edgecase --mapping ... --reference ... --candidate ...

The reference is a command (--reference) or a COBOL program run in the
GnuCOBOL sandbox (--reference-cobol). Cases come from the generator unless
--cases names a JSON list of TestCase objects.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import TypeAdapter

from cobolstudio.contracts.edgecase import AdapterSpec, CobolTarget, Mapping, TestCase

from .runner import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cobolstudio.edgecase")
    parser.add_argument("--mapping", required=True, type=Path)
    reference = parser.add_mutually_exclusive_group(required=True)
    reference.add_argument("--reference", nargs="+", help="reference command")
    reference.add_argument("--reference-cobol", help=".cbl path relative to the project root")
    parser.add_argument("--candidate", nargs="+", required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-cases", type=int, default=200)
    parser.add_argument("--cases", type=Path, help="JSON list of TestCase to run instead of generating")
    parser.add_argument("--timeout-ms", type=int, default=5000)
    args = parser.parse_args(argv)

    mapping = Mapping.model_validate_json(args.mapping.read_text(encoding="utf-8"))
    cases = None
    if args.cases is not None:
        cases = TypeAdapter(list[TestCase]).validate_json(args.cases.read_text(encoding="utf-8"))
    if args.reference_cobol:
        ref = _cobol_spec(args.reference_cobol, mapping, args.timeout_ms)
    else:
        ref = _spec(args.reference, args.timeout_ms)
    result = run(
        ref,
        _spec(args.candidate, args.timeout_ms),
        mapping,
        seed=args.seed,
        max_cases=args.max_cases,
        cases=cases,
    )
    json.dump({"summary": result.summary.model_dump()}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 1 if result.summary.mismatched or result.summary.errored else 0


def _spec(command: list[str], timeout_ms: int) -> AdapterSpec:
    return AdapterSpec(name=" ".join(command), kind="command", command=command, timeout_ms=timeout_ms)


def _cobol_spec(program: str, mapping: Mapping, timeout_ms: int) -> AdapterSpec:
    return AdapterSpec(
        name=f"{Path(program).name} (GnuCOBOL)",
        kind="cobol",
        cobol=CobolTarget(
            program=program,
            input_record=mapping.input_layout.name,
            output_record=mapping.output_layout.name,
        ),
        timeout_ms=timeout_ms,
    )


if __name__ == "__main__":
    raise SystemExit(main())
