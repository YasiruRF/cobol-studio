# edgecase/: compatibility testing (Owner: Member 2)

Planned modules: `lint.py`, `generator.py`, `adapters.py` (command + COBOL wrapper), `runner.py`, `compare.py`, `regression.py`.

Rules
- Inputs/outputs are **`contracts.edgecase`** models only. Values are exact decimal **strings**; compare with `Decimal`.
- The generator is **deterministic** given `(layout, mapping, seed)`. AI-suggested cases enter as `TestCase(origin="ai_suggested")` and are executed like any other case. **AI never sets a verdict.**
- Adapters run external commands with `subprocess.run([...], timeout=…, input=…)`: list args, **never `shell=True`**, never interpolate user strings into a shell.
- COBOL executions run in the GnuCOBOL docker image with `--network none` and memory/CPU limits (see `docker/gnucobol/Dockerfile`).
- Classification must explain itself (`Discrepancy.detail`): ROUNDING vs TRUNCATION vs OVERFLOW vs SIGN vs PRECISION vs FORMAT vs CRASH.
- Demo assets live in `samples/loancalc/`. `loancalc.py` is **intentionally buggy** (float, round(), no truncation, sign loss). Don't "fix" it. `loancalc_fixed.py` is the corrected version.
