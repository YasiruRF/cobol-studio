"""Compiler entry point: SourceBundle -> contracts.ir.CompileResult.

Pipeline: preprocess -> lex -> parse -> semantic -> lower. Syntax errors stop
the pipeline before semantic analysis (to avoid cascades); semantic errors
stop it before lowering. Warnings never stop it. Never raises.
"""

from __future__ import annotations

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.common import Diagnostic
from cobolstudio.contracts.ir import CompileResult
from cobolstudio.contracts.layout import RecordLayout
from cobolstudio.core.layout import MAX_STORAGE_BYTES
from cobolstudio.core.lexer import tokenize
from cobolstudio.core.lower import lower
from cobolstudio.core.parser import parse
from cobolstudio.core.preprocess import preprocess
from cobolstudio.core.semantic import analyze


def compile_bundle(bundle: SourceBundle) -> CompileResult:
    """Compile a program and its copybooks to IR."""
    pre = preprocess(bundle)
    lexed = tokenize(pre.lines)
    parsed = parse(lexed.tokens)
    diagnostics = [*pre.diagnostics, *lexed.diagnostics, *parsed.diagnostics]
    if parsed.program is None or _has_error(diagnostics):
        return CompileResult(ok=False, diagnostics=diagnostics)

    checked = analyze(parsed.program)
    diagnostics += checked.diagnostics
    if not checked.ok:
        return CompileResult(ok=False, diagnostics=diagnostics)

    source_files = list(dict.fromkeys([bundle.main, *(line.src.file for line in pre.lines)]))
    lowered = lower(checked, source_files)
    diagnostics += lowered.diagnostics
    if lowered.program.storage_size > MAX_STORAGE_BYTES:
        size = lowered.program.storage_size
        msg = f"unsupported: program storage ({size} bytes) exceeds limit of {MAX_STORAGE_BYTES} bytes"
        diagnostics.append(Diagnostic(code="CS9001", severity="error", message=msg))
    ok = not _has_error(diagnostics)
    return CompileResult(ok=ok, program=lowered.program if ok else None, diagnostics=diagnostics)


def record_layouts(bundle: SourceBundle) -> tuple[list[RecordLayout] | None, list[Diagnostic]]:
    """Run the compiler front end up to the Data Division layout.

    Returns (None, diagnostics) when the source does not parse or the layout itself has errors.
    Procedure Division errors do not block the layout, but their diagnostics are returned.
    """
    pre = preprocess(bundle)
    lexed = tokenize(pre.lines)
    parsed = parse(lexed.tokens)
    diagnostics = [*pre.diagnostics, *lexed.diagnostics, *parsed.diagnostics]
    if parsed.program is None or _has_error(diagnostics):
        return None, diagnostics
    checked = analyze(parsed.program)
    diagnostics += checked.diagnostics
    if not checked.layout.ok:
        return None, diagnostics
    return checked.layout.records, diagnostics


def _has_error(diagnostics: list[Diagnostic]) -> bool:
    return any(d.severity == "error" for d in diagnostics)
