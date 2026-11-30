# core/: compiler + interpreter (Owner: Lead · datamodel/: Member 2)

Pipeline: `preprocessor → lexer → parser (AST) → semantic → lower (IR) → interpreter (trace)`.
Planned modules: `preprocess.py`, `lexer.py`, `ast.py`, `parser.py`, `pic.py`, `layout.py`, `semantic.py`, `lower.py`, `interpreter.py`, `datamodel/`.

Rules
- **Output is `contracts.ir.Program` / `CompileResult`; the interpreter emits `contracts.trace.Trace`.** AST types are internal (`ast.py`) and never leave core.
- Parser is **hand-written recursive descent**. No ANTLR/Lark/parser generators.
- Only the subset in `docs/plan.md` §3.1. Anything else → `Diagnostic(code="CS9001", severity="error", message="unsupported: …")`, never a crash.
- Every IR instruction and diagnostic carries an accurate `SrcLoc` mapped back through COPY expansion.
- Storage is a `bytearray`. All value logic goes through `datamodel/` (encode/decode/store). Never compute with `float`.
- Interpreter must enforce `step_limit` and never `exec`/`eval` anything.
- Conformance: every feature gets a `.cbl` in `samples/conformance/` + expected stdout produced by GnuCOBOL, checked by `backend/tests/core/test_conformance.py`.

datamodel/ (Member 2)
- `encode(value: Decimal|str, field) -> bytes`, `decode(bytes, field) -> Decimal|str`, `store(target, value, rounded) -> (bytes, size_error)`.
- COBOL rules: high-order truncation, ROUNDED = half away from zero, unsigned fields drop sign, COMP-3 sign nibbles C/D/F.
- Every rule has a GnuCOBOL-verified test.
