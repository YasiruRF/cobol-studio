"""Build the single JSON Schema for all contracts (used by export script + tests)."""

from typing import Any

from pydantic.json_schema import models_json_schema

from . import ROOT_MODELS
from .common import CONTRACTS_VERSION


def _strip_property_titles(node: Any) -> Any:
    """Pydantic titles every property; json2ts turns those into clashing type aliases."""
    if isinstance(node, dict):
        out = {k: _strip_property_titles(v) for k, v in node.items()}
        if isinstance(out.get("properties"), dict):
            for prop in out["properties"].values():
                if isinstance(prop, dict):
                    prop.pop("title", None)
        return out
    if isinstance(node, list):
        return [_strip_property_titles(v) for v in node]
    return node


def build_schema() -> dict[str, Any]:
    _, schema = models_json_schema(
        [(m, "validation") for m in ROOT_MODELS], title=f"COBOL Studio contracts v{CONTRACTS_VERSION}"
    )
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **_strip_property_titles(schema)}
