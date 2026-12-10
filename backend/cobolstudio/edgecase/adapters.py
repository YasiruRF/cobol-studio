"""Run a command adapter or a COBOL program inside the GnuCOBOL sandbox.

Commands are a list passed to subprocess. shell is never enabled, and the
program path is a docker argument, not interpolated text. A COBOL program is
compiled once per source hash (with its own timeout); each case then only
starts the compiled binary in a network-less container.
"""

from __future__ import annotations

import atexit
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cobolstudio.contracts.edgecase import AdapterSpec, CobolTarget, ExecStatus, Execution, Mapping
from cobolstudio.contracts.layout import RecordLayout
from cobolstudio.core.datamodel.codec import decode
from cobolstudio.core.datamodel.store import store

Runner = Callable[..., subprocess.CompletedProcess[bytes]]

_REPO = Path(__file__).resolve().parents[3]
_COMPILE_TIMEOUT_S = 120
_KILL_TIMEOUT_S = 10
# I-05: no network, capped memory (no extra swap) / CPU / processes, read-only root with a small
# writable /tmp, no Linux capabilities and no privilege escalation. The image runs as `runner`.
_SANDBOX = [
    "--network", "none",
    "--memory", "256m", "--memory-swap", "256m", "--cpus", "1", "--pids-limit", "64",
    "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m",
    "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
]  # fmt: skip
# uid of `runner` in docker/gnucobol/Dockerfile (first `useradd` on Debian).
_SANDBOX_UID = 1000
# Host variables a command adapter may see. Anything else (API keys, cloud credentials) is dropped.
# Defence in depth only: command adapters still run on the host and can read host files, so
# api/guard.py allowlisting `samples/*.py` is the real boundary (#94). Arbitrary candidates
# would have to run inside the container sandbox like COBOL does.
_ENV_ALLOWED = {
    "PATH", "SYSTEMROOT", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE",
    "LANG", "LC_ALL", "LC_CTYPE", "PYTHONIOENCODING", "PYTHONUTF8",
}  # fmt: skip
_compiled: dict[tuple[str, str], Path] = {}


class CompileError(ValueError):
    """cobc rejected the program."""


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
    completed = _spawn(runner, list(spec.command), _stdin_json(mapping, inputs), spec, env=_clean_env())
    return _from_process(completed, mapping)


def _clean_env() -> dict[str, str]:
    """The host environment minus secrets (I-05). Filters variables only, not host files (#94)."""
    return {k: v for k, v in os.environ.items() if k.upper() in _ENV_ALLOWED}


def _run_cobol(
    spec: AdapterSpec,
    mapping: Mapping,
    inputs: dict[str, str | None],
    runner: Runner,
) -> tuple[ExecStatus, dict[str, str | None] | None, str]:
    assert spec.cobol is not None
    for path in (spec.cobol.program, *spec.cobol.copybook_dirs):
        if Path(path).is_absolute() or ".." in Path(path).parts:
            raise ValueError("cobol paths must stay inside the project")
    payload = _pack(mapping.input_layout, mapping, inputs) + b"\n"
    bin_dir = _compile(spec.cobol, runner)
    name = _container_name()
    argv = [
        "docker", "run", "--rm", "-i", "--name", name, *_SANDBOX,
        "-v", f"{bin_dir}:/out:ro", _image(), "/out/prog",
    ]  # fmt: skip
    completed = _killing_on_timeout(runner, name, lambda: _spawn(runner, argv, payload, spec))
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


def _image() -> str:
    return os.environ.get("COBC_DOCKER_IMAGE", "cobolstudio/gnucobol:latest")


def _container_name() -> str:
    return f"cobolstudio-{uuid.uuid4().hex[:16]}"


def _killing_on_timeout(
    runner: Runner,
    name: str,
    start: Callable[[], subprocess.CompletedProcess[bytes]],
) -> subprocess.CompletedProcess[bytes]:
    """Run `start`; on timeout also kill the container.

    The subprocess timeout only kills the docker CLI client: the container itself (a runaway
    COBOL loop) would keep running at full CPU until it ended on its own.
    """
    try:
        return start()
    except subprocess.TimeoutExpired:
        # Best effort: the timeout re-raised below is what the caller reports.
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            runner(["docker", "kill", name], capture_output=True, timeout=_KILL_TIMEOUT_S, shell=False)
        raise


def _compile(target: CobolTarget, runner: Runner) -> Path:
    """Compile once per (program, source hash); return the dir holding `prog`."""
    source = _REPO / target.program
    key = (target.program, hashlib.sha256(source.read_bytes()).hexdigest())
    cached = _compiled.get(key)
    if cached is not None and (cached / "prog").exists():
        return cached
    out = Path(tempfile.mkdtemp(prefix="cobolstudio-cobc-"))
    includes = [arg for folder in target.copybook_dirs for arg in ("-I", f"/work/{folder}")]
    user = _compile_user(out)
    name = _container_name()
    argv = [
        "docker", "run", "--rm", "--name", name, *_SANDBOX, *user,
        "-v", f"{_REPO}:/work:ro", "-v", f"{out}:/out", "-w", "/work", _image(),
        "cobc", "-x", "-free", *includes, "-o", "/out/prog", f"/work/{target.program}",
    ]  # fmt: skip
    try:
        completed = _killing_on_timeout(
            runner,
            name,
            lambda: runner(argv, input=b"", capture_output=True, timeout=_COMPILE_TIMEOUT_S, shell=False),
        )
        if completed.returncode != 0:
            raise CompileError(f"cobc failed: {_text(completed.stderr)}")
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)  # #31: don't leak failed build dirs
        raise
    _compiled[key] = out
    atexit.register(shutil.rmtree, out, ignore_errors=True)
    return out


def _compile_user(out: Path) -> list[str]:
    """`--user` for the compile container: the host uid so /out is writable, never root (#97).

    `--user` overrides the image's `USER runner`. A root API process (in a container, under sudo)
    would otherwise run cobc as uid 0, so it hands the build dir to the image's runner uid instead.
    """
    if not hasattr(os, "getuid"):
        return []  # Windows: Docker Desktop keeps the image's non-root `runner` user
    uid, gid = os.getuid(), os.getgid()
    if uid == 0:
        os.chown(out, _SANDBOX_UID, _SANDBOX_UID)
        uid = gid = _SANDBOX_UID
    return ["--user", f"{uid}:{gid}"]


def _spawn(
    runner: Runner,
    argv: list[str],
    payload: bytes,
    spec: AdapterSpec,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    return runner(
        argv,
        input=payload,
        capture_output=True,
        timeout=spec.timeout_ms / 1000,
        cwd=spec.cwd,
        env=env,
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
        parsed = json.loads(
            completed.stdout, parse_float=Decimal, parse_int=Decimal, parse_constant=_reject_constant
        )
    except json.JSONDecodeError:
        return "invalid_output", None, stderr or "stdout is not JSON"
    except ValueError as exc:
        return "invalid_output", None, str(exc)
    if not isinstance(parsed, dict):
        return "invalid_output", None, "stdout JSON is not an object"
    outputs: dict[str, str | None] = {}
    for mapped in mapping.fields:
        if mapped.direction != "out":
            continue
        outputs[mapped.json_path] = _as_text(parsed.get(mapped.json_path))
    return "ok", outputs, stderr


def _reject_constant(name: str) -> object:
    """NaN / Infinity are not JSON (RFC 8259); a candidate emitting them is invalid output (#36)."""
    raise ValueError(f"stdout JSON contains non-finite number {name}")


def _stdin_json(mapping: Mapping, inputs: dict[str, str | None]) -> bytes:
    parts: list[str] = []
    for mapped in mapping.fields:
        if mapped.direction != "in":
            continue
        value = inputs.get(mapped.json_path)
        if value is None:
            continue
        if mapped.json_type in ("number", "integer"):
            number = Decimal(value)
            if not number.is_finite():
                raise ValueError(f"non-finite numeric input for {mapped.json_path!r}: {value!r}")
            rendered = format(number, "f")  # canonical JSON number: "+10" -> "10", ".5" -> "0.5" (#37)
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
