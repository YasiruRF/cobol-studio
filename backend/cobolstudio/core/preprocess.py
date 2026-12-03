"""Fixed-format preprocessor and COPY expansion.

Parses COBOL fixed-format source (cols 1-6 sequence area, col 7 indicator,
cols 8-72 code area), removes comments and blank lines, joins continuation
lines, expands COPY directives recursively, and stamps every output line
with a SrcLoc mapping back to the original program source or copybook.

Owner: Lead. Output is internal to core; feeds the lexer (C-02).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from cobolstudio.contracts.api import SourceBundle
from cobolstudio.contracts.common import Diagnostic, SrcLoc

# Fixed-format columns (1-based).
INDICATOR_COL: Final = 7  # indicator area column
CODE_START: Final = 8  # first column of the code area
CODE_END: Final = 72  # last column of the code area

# A COPY directive at the start of a code line:
#   COPY <name>
# where <name> is a double-quoted string, single-quoted string, or COBOL word.
_COPY_RE = re.compile(
    r'^COPY\s+(?:"([^"]*)"|\'([^\']*)\'|([A-Za-z0-9][A-Za-z0-9-]*))',
    re.IGNORECASE,
)

# Copybook extensions tried, in order, when resolving a COPY name.
_COPY_EXTENSIONS: tuple[str, ...] = ("", ".cpy", ".COPY", ".cbl", ".CBL", ".cob", ".COB")


@dataclass(frozen=True)
class ProcessedLine:
    """One logical line of preprocessed code with its original location."""

    text: str
    """Code text (cols 8-72, continuations joined)."""

    src: SrcLoc
    """Location in the ORIGINAL source (program or copybook)."""


@dataclass(frozen=True)
class PreprocessResult:
    """Result of preprocessing a SourceBundle."""

    ok: bool
    """False when any error diagnostic (e.g. CS1001 missing copybook) was emitted."""

    lines: list[ProcessedLine]
    """Logical code lines in order, each with an original SrcLoc."""

    diagnostics: list[Diagnostic]
    """Diagnostics produced during parsing / COPY expansion."""


def preprocess(bundle: SourceBundle) -> PreprocessResult:
    """Preprocess a SourceBundle: fixed-format parse + recursive COPY expansion.

    The main program is parsed first; every COPY directive is replaced by the
    (recursively expanded) contents of the named copybook. Missing or circular
    copybooks emit CS1001 diagnostics and the original COPY line is kept.
    """
    main_text = bundle.files.get(bundle.main, "")
    diagnostics: list[Diagnostic] = []
    lines = _parse_fixed_format(main_text, bundle.main, diagnostics)
    expanded = _expand_copy(lines, bundle.files, diagnostics)
    return PreprocessResult(
        ok=not any(d.severity == "error" for d in diagnostics),
        lines=expanded,
        diagnostics=diagnostics,
    )


def _parse_fixed_format(text: str, file: str, diagnostics: list[Diagnostic]) -> list[ProcessedLine]:
    """Split raw source into logical fixed-format code lines.

    - Cols 1-6 (sequence area) are dropped.
    - Col 7 indicator: '*' or '/' = comment (dropped); 'D'/'d' = debugging
      line (dropped, GnuCOBOL default); '-' = continuation; else normal code.
    - Tabs expand to 8-column stops (GnuCOBOL default) before slicing columns.
    - Cols 8-72 (code area) are kept; blank code areas are dropped.
    - Continuation (ISO/IBM rule): if the previous line ends inside an open
      literal, the literal runs to col 72 and resumes after the continuation
      line's first quote; otherwise the first non-blank char of the
      continuation line directly follows the previous last non-blank char.
      A continuation with no previous line is kept as a normal line with a
      CS1004 warning (GnuCOBOL warns and does the same).
    - Every kept line keeps a SrcLoc pointing at its original file:line:col 8.
      Known limit: text joined from a continuation line maps to the first
      line's SrcLoc (no per-character column map).
    """
    width = CODE_END - CODE_START + 1
    lines: list[ProcessedLine] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        raw = raw.expandtabs(8)
        if len(raw) < CODE_START:
            # No code area at all; nothing to keep.
            continue

        indicator = raw[INDICATOR_COL - 1]
        # Padded to col 72 so an open literal keeps its trailing spaces.
        code_area = raw[CODE_START - 1 : CODE_END].ljust(width)

        if indicator in ("*", "/", "D", "d"):
            continue

        # Blank code area -> skip (even if the indicator col is non-blank).
        if not code_area.strip():
            continue

        if indicator == "-":
            if not lines:
                loc = SrcLoc(file=file, line=lineno, col=INDICATOR_COL)
                diagnostics.append(
                    Diagnostic(
                        code="CS1004",
                        severity="warning",
                        message="continuation line has no preceding line",
                        src=loc,
                        hint="remove the '-' in column 7",
                    )
                )
            else:
                previous = lines[-1]
                cont = code_area.lstrip()
                quote = _open_quote(previous.text)
                if quote is not None and cont.startswith(quote):
                    joined = previous.text + cont[1:]
                else:
                    joined = previous.text.rstrip() + cont
                lines[-1] = ProcessedLine(text=joined, src=previous.src)
                continue

        lines.append(ProcessedLine(text=code_area, src=SrcLoc(file=file, line=lineno, col=CODE_START)))

    return [ProcessedLine(text=line.text.rstrip(), src=line.src) for line in lines]


def _open_quote(code: str) -> str | None:
    """Return the quote char of a literal left open at the end of ``code``."""
    quote: str | None = None
    for ch in code:
        if quote is None:
            if ch in ('"', "'"):
                quote = ch
        elif ch == quote:
            quote = None  # a doubled quote toggles twice, staying inside
    return quote


def _expand_copy(
    lines: list[ProcessedLine],
    files: dict[str, str],
    diagnostics: list[Diagnostic],
) -> list[ProcessedLine]:
    """Expand COPY directives recursively, appending problems to ``diagnostics``.

    ``expanding`` tracks copybooks currently on the expansion stack so that
    circular COPY references are detected and reported as CS1001.
    """
    expanding: set[str] = set()

    def _expand(lines_list: list[ProcessedLine]) -> list[ProcessedLine]:
        result: list[ProcessedLine] = []
        for line in lines_list:
            name = _copy_name(line.text)
            if name is None:
                result.append(line)
                continue

            copybook_text = _find_copybook(name, files)
            if copybook_text is None:
                diagnostics.append(
                    Diagnostic(
                        code="CS1001",
                        severity="error",
                        message=f"Copybook not found: {name}",
                        src=line.src,
                    )
                )
                result.append(line)  # keep the original COPY line
                continue

            resolved_name, copybook_text = copybook_text
            copy_key = resolved_name.lower()
            if copy_key in expanding:
                diagnostics.append(
                    Diagnostic(
                        code="CS1001",
                        severity="error",
                        message=f"Circular COPY reference: {name}",
                        src=line.src,
                    )
                )
                result.append(line)
                continue

            expanding.add(copy_key)
            try:
                copybook_lines = _parse_fixed_format(copybook_text, resolved_name, diagnostics)
                result.extend(_expand(copybook_lines))
            finally:
                expanding.discard(copy_key)

        return result

    return _expand(lines)


def _copy_name(code: str) -> str | None:
    """Return the copybook name if ``code`` is a COPY line, else None."""
    stripped = code.strip()
    match = _COPY_RE.match(stripped)
    if match is None:
        return None
    # Group 1: double-quoted, 2: single-quoted, 3: unquoted COBOL word.
    return match.group(1) or match.group(2) or match.group(3)


def _find_copybook(name: str, files: dict[str, str]) -> tuple[str, str] | None:
    """Look up a copybook in the source bundle, trying common extensions.

    Returns (resolved_filename, content) or None when not found.
    """
    for ext in _COPY_EXTENSIONS:
        candidate = name + ext
        if candidate in files:
            return candidate, files[candidate]

    # Case-insensitive fallback: match by filename or by stem (without ext).
    name_lower = name.lower()
    for fname in files:
        if fname.lower() == name_lower:
            return fname, files[fname]
        stem = fname.rsplit(".", 1)[0].lower()
        if stem == name_lower:
            return fname, files[fname]

    return None
