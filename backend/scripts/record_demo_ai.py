"""Record the demo's Gemini answers into the AI cache, then check they replay offline (I-06).

Run once on the demo machine, from backend/, with GEMINI_API_KEY set and the GnuCOBOL image built:

    uv run python scripts/record_demo_ai.py            # record (live Gemini), then verify
    uv run python scripts/record_demo_ai.py --verify   # only check every answer replays offline

It sends the same requests the studio sends for the demo script in docs/plan.md section 4:
the step-2 compile error (DEMO_TYPO), the step-4 rule catalogue and the step-6 explanation of every
discrepancy in the step-5 EDGECASE run. Answers land in COBOLSTUDIO_AI_CACHE_DIR (default
backend/.ai_cache, the dir `make dev-api` reads). On demo day, COBOLSTUDIO_AI_CACHE_ONLY=1 makes the
API answer from that cache only.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from cobolstudio.api.app import app
from cobolstudio.api.state import Workspace

log = logging.getLogger("record_demo_ai")

REPO = Path(__file__).resolve().parents[2]
MAIN = "LOANCALC.cbl"
SOURCE = (REPO / "samples" / "loancalc" / MAIN).read_text(encoding="utf-8")
MAPPING = json.loads((REPO / "samples" / "loancalc" / "mapping.json").read_text(encoding="utf-8"))
# Step 2: the presenter makes exactly this edit in the editor, so the recorded answer matches.
DEMO_TYPO = ("BALANCE * RATE.", "BALANCE * RAET.")
# Same request web/src/lib/samples.ts builds for samples/loancalc (seed 0, 50 cases).
EDGECASE = {
    "reference": {
        "name": "LOANCALC (COBOL)",
        "kind": "cobol",
        "cobol": {
            "program": "samples/loancalc/LOANCALC.cbl",
            "input_record": MAPPING["input_layout"]["name"],
            "output_record": MAPPING["output_layout"]["name"],
        },
    },
    "candidate": {
        "name": "loancalc.py",
        "kind": "command",
        "command": ["python", "samples/loancalc/loancalc.py"],
    },
    "mapping": MAPPING,
    "max_cases": 50,
}


def _bundle(text: str) -> dict[str, Any]:
    return {"main": MAIN, "files": {MAIN: text}}


def _post(client: TestClient, path: str, body: dict[str, Any]) -> dict[str, Any]:
    res = client.post(path, json=body)
    if res.status_code != 200:
        err = res.json()
        raise RuntimeError(f"{path}: HTTP {res.status_code} {err.get('code')}: {err.get('message')}")
    return res.json()


def _send(client: TestClient, label: str, path: str, body: dict[str, Any]) -> bool:
    res = client.post(path, json=body)
    ok = res.status_code == 200
    detail = "" if ok else f" {res.json().get('code')}: {res.json().get('message')}"
    log.info("%s %s%s", "OK  " if ok else "FAIL", label, detail)
    return ok


def replay(cache_only: bool) -> int:
    """Walk the demo in a fresh workspace, in the studio's order; return how many AI requests failed."""
    os.environ["COBOLSTUDIO_AI_CACHE_ONLY"] = "1" if cache_only else "0"
    app.state.workspace = Workspace()
    client = TestClient(app, raise_server_exceptions=False)
    results: list[bool] = []

    # Step 2: compile with the typo, explain each error while that compile is the current one.
    broken = SOURCE.replace(*DEMO_TYPO)
    if broken == SOURCE:
        raise RuntimeError(f"DEMO_TYPO {DEMO_TYPO[0]!r} is no longer in {MAIN}")
    compiled = _post(client, "/api/compile", {"source": _bundle(broken)})
    errors = [d for d in compiled["diagnostics"] if d["severity"] == "error"]
    if not errors:
        raise RuntimeError("the demo typo no longer produces a compile error")
    for d in errors:
        target = f"{d['code']}:{d['src']['line']}" if d.get("src") else d["code"]
        body = {"target_kind": "diagnostic", "target_id": target, "program_id": "LOANCALC"}
        results.append(_send(client, f"step 2 explain {target}", "/api/ai/explain", body))

    # Step 4: typo fixed; rules and discrepancy explains ground on this compile.
    _post(client, "/api/compile", {"source": _bundle(SOURCE)})
    results.append(_send(client, "step 4 rules", "/api/ai/rules", {"program_id": "LOANCALC"}))

    # Steps 5-6: EDGECASE run, then explain every discrepancy (the presenter may click any).
    run = _post(client, "/api/edgecase/run", EDGECASE)
    for result in run["results"]:
        for d in result["discrepancies"]:
            body = {
                "target_kind": "discrepancy",
                "target_id": d["id"],
                "program_id": "LOANCALC",
                "run_id": run["run_id"],
            }
            results.append(_send(client, f"step 6 explain {d['id']}", "/api/ai/explain", body))

    failed = results.count(False)
    mode = "cache only" if cache_only else "live"
    log.info("%d of %d AI requests answered (%s)", len(results) - failed, len(results), mode)
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--verify", action="store_true", help="only replay from the cache, no live calls")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not args.verify:
        if not os.environ.get("GEMINI_API_KEY"):
            log.error("GEMINI_API_KEY is not set; use --verify to check an existing cache")
            return 2
        if replay(cache_only=False):
            return 1
    return 1 if replay(cache_only=True) else 0


if __name__ == "__main__":
    sys.exit(main())
