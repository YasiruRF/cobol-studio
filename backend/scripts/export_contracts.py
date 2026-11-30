"""Export all contracts to one JSON Schema: contracts/schema/cobolstudio.schema.json.

Run via `make contracts` (also regenerates web types). CI fails if output drifts.
"""

import json
import pathlib

from cobolstudio.contracts.schema import build_schema

OUT = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "schema" / "cobolstudio.schema.json"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build_schema(), indent=2, sort_keys=True) + "\n")
    print(f"wrote {OUT.name}")


if __name__ == "__main__":
    main()
