"""Run a command adapter or a COBOL program inside the GnuCOBOL sandbox.

Commands are a list passed to subprocess. shell is never enabled, and the
program path is an argument to a fixed script, not interpolated text.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cobolstudio.contracts.edgecase import AdapterSpec, ExecStatus, Execution, Mapping
from cobolstudio.contracts.layout import RecordLayout
from cobolstudio.core.datamodel.codec import decode
from cobolstudio.core.datamodel.store import store

Runner = Callable[..., subprocess.CompletedProcess[bytes]]

_RUNNER_SH = '#!/bin/sh\nset -eu\ncobc -x -free -o /tmp/prog "$1"\nexec /tmp/prog\n'
_REPO = Path(__file__).resolve().parents[3]


def execute(
    spec: AdapterSpec,
    mapping: Mapping,
    inputs: dict[str, str | None],
    *,
    runner: Runner = subprocess.run,
) -> Execution:
    started = time.perf_counter()
    try:
        if spec.kind == "command":
            return _finish(spec, started, _run_command(spec, mapping, inputs, runner))
        if spec.cobol is None:
            return _done(spec, started, "crash", stderr="cobol adapter is missing a CobolTarget")
        if spec.cobol.executor == "interpreter":
            return _done(spec, started, "crash", stderr="interpreter executor is not available")
        return _finish(spec, started, _run_cobol(spec, mapping, inputs, runner))
    except subprocess.TimeoutExpired as exc:
        return _done(spec, started, "timeout", stderr=_text(exc.stderr))
    except (OSError, ValueError, InvalidOperation) as exc:
        return _done(spec, started, "crash", stderr=str(exc))


def _run_command(
    spec: AdapterSpec,
    mapping: Mapping,
    inputs: dict[str, str | None],
    runner: Runner,
) -> tuple[ExecStatus, dict[str, str | None] | None, str]:
    if not spec.command:
        return "crash", None, "command adapter has an empty command"
    completed = _spawn(runner, list(spec.command), _stdin_json(mapping, inputs), spec)
    return _from_process(completed, mapping)


def _run_cobol(
    spec: AdapterSpec,
    mapping: Mapping,
    inputs: dict[str, str | None],
    runner: Runner,
) -> tuple[ExecStatus, dict[str, str | None] | None, str]:
    assert spec.cobol is not None
    program = spec.cobol.program
    if Path(program).is_absolute() or ".." in Path(program).parts:
        raise ValueError("cobol program path must stay inside the project")
    payload = _pack(mapping.input_layout, mapping, inputs) + b"\n"
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "runner.sh"
        script.write_text(_RUNNER_SH, encoding="utf-8")
        image = os.environ.get("COBC_DOCKER_IMAGE", "cobolstudio/gnucobol:latest")
        argv = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--memory",
            "256m",
            "--cpus",
            "1",
            "-i",
            "-v",
            f"{_REPO}:/work:ro",
            "-v",
            f"{script}:/runner.sh:ro",
            "-w",
            "/work",
            image,
            "sh",
            "/runner.sh",
            f"/work/{program}",
        ]
        completed = _spawn(runner, argv, payload, spec)
    if completed.returncode != 0:
        return "crash", None, _text(completed.stderr)
    stdout = completed.stdout or b""
    if len(stdout) < mapping.output_layout.length:
        return "invalid_output", None, _text(completed.stderr) or "short COBOL record"
    try:
        outputs = _unpack(mapping.output_layout, mapping, stdout[: mapping.output_layout.length])
    except (ValueError, InvalidOperation) as exc:
        return "invalid_output", None, str(exc)
    return "ok", outputs, _text(completed.stderr)


def _spawn(
    runner: Runner,
    argv: list[str],
    payload: bytes,
    spec: AdapterSpec,
) -> subprocess.CompletedProcess[bytes]:
    return runner(
        argv,
        input=payload,
        capture_output=True,
        timeout=spec.timeout_ms / 1000,
        cwd=spec.cwd,
        shell=False,
    )


def _from_process(
    completed: subprocess.CompletedProcess[bytes],
    mapping: Mapping,
) -> tuple[ExecStatus, dict[str, str | None] | None, str]:
    stderr = _text(completed.stderr)
    if completed.returncode != 0:
        return "crash", None, stderr
    try:
        parsed = json.loads(completed.stdout or b"{}", parse_float=Decimal, parse_int=Decimal)
    except json.JSONDecodeError:
        return "invalid_output", None, stderr or "stdout is not JSON"
    if not isinstance(parsed, dict):
        return "invalid_output", None, "stdout JSON is not an object"
    outputs: dict[str, str | None] = {}
    for mapped in mapping.fields:
        if mapped.direction != "out":
            continue
        outputs[mapped.json_path] = _as_text(parsed.get(mapped.json_path))
    return "ok", outputs, stderr


def _stdin_json(mapping: Mapping, inputs: dict[str, str | None]) -> bytes:
    parts: list[str] = []
    for mapped in mapping.fields:
        if mapped.direction != "in":
            continue
        value = inputs.get(mapped.json_path)
        if value is None:
            continue
        if mapped.json_type in ("number", "integer"):
            Decimal(value)
            rendered = value
        elif mapped.json_type == "boolean":
            rendered = "true" if value == "true" else "false"
        else:
            rendered = json.dumps(value)
        parts.append(f"{json.dumps(mapped.json_path)}: {rendered}")
    return ("{" + ", ".join(parts) + "}").encode()


def _pack(layout: RecordLayout, mapping: Mapping, inputs: dict[str, str | None]) -> bytes:
    buf = bytearray(layout.length)
    by_path = {field.path: field for field in layout.fields}
    for field in layout.fields:
        if field.pic is None or field.is_group or field.redefines:
            continue
        raw, _ = store(field, Decimal(0) if field.pic.category == "NUMERIC" else "", False)
        buf[field.offset : field.offset + field.length] = raw
    for mapped in mapping.fields:
        if mapped.direction != "in":
            continue
        value = inputs.get(mapped.json_path)
        if value is None:
            continue
        field = by_path.get(mapped.cobol_path)
        if field is None or field.pic is None:
            continue
        raw, _ = store(field, value, False)
        buf[field.offset : field.offset + field.length] = raw
    return bytes(buf)


def _unpack(layout: RecordLayout, mapping: Mapping, raw: bytes) -> dict[str, str | None]:
    by_path = {field.path: field for field in layout.fields}
    outputs: dict[str, str | None] = {}
    for mapped in mapping.fields:
        if mapped.direction != "out":
            continue
        field = by_path.get(mapped.cobol_path)
        if field is None:
            outputs[mapped.json_path] = None
            continue
        value = decode(raw[field.offset : field.offset + field.length], field)
        outputs[mapped.json_path] = value if isinstance(value, str) else format(value, "f")
    return outputs


def _as_text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def _text(raw: bytes | str | None) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    return raw[:4000]


def _finish(
    spec: AdapterSpec,
    started: float,
    outcome: tuple[ExecStatus, dict[str, str | None] | None, str],
) -> Execution:
    status, outputs, stderr = outcome
    return _done(spec, started, status, outputs=outputs, stderr=stderr)


def _done(
    spec: AdapterSpec,
    started: float,
    status: ExecStatus,
    *,
    outputs: dict[str, str | None] | None = None,
    stderr: str = "",
) -> Execution:
    return Execution(
        implementation=spec.name,
        status=status,
        outputs=outputs,
        stderr=stderr,
        duration_ms=max(0, int((time.perf_counter() - started) * 1000)),
    )
