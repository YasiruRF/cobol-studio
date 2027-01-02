"""Command and COBOL adapters (E-04)."""

import json
import subprocess
import sys
import threading
from decimal import Decimal
from pathlib import Path

import pytest

from cobolstudio.contracts.edgecase import AdapterSpec, CobolTarget, Mapping
from cobolstudio.core.datamodel.store import store
from cobolstudio.edgecase import adapters
from cobolstudio.edgecase.__main__ import main
from cobolstudio.edgecase.adapters import execute

ROOT = Path(__file__).resolve().parents[3]


def _mapping() -> Mapping:
    path = ROOT / "samples" / "loancalc" / "mapping.json"
    return Mapping.model_validate_json(path.read_text(encoding="utf-8"))


def _loan(script: str) -> AdapterSpec:
    return AdapterSpec(
        name=script,
        kind="command",
        command=[sys.executable, str(ROOT / "samples" / "loancalc" / script)],
        timeout_ms=10000,
    )


def test_loancalc_py_returns_execution() -> None:
    result = execute(
        _loan("loancalc.py"),
        _mapping(),
        {"balance": "9.00", "rate": "0.125", "days_late": "0"},
    )
    assert result.status == "ok"
    assert result.outputs is not None
    assert result.outputs["interest"] == "1.12"


def test_command_is_not_a_shell() -> None:
    seen: dict[str, object] = {}

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        seen["shell"] = kwargs.get("shell")
        seen["argv"] = argv
        body = b'{"interest": "0.00", "late_fee": "0.00", "new_balance": "0.00"}'
        return subprocess.CompletedProcess(argv, 0, body, b"")

    spec = AdapterSpec(name="stub", kind="command", command=["python", "loancalc.py"])
    result = execute(spec, _mapping(), {"balance": "1", "rate": "0", "days_late": "0"}, runner=fake)
    assert seen["shell"] is False
    assert seen["argv"] == ["python", "loancalc.py"]
    assert result.status == "ok"


def _zeros(mapping: Mapping) -> bytes:
    layout = mapping.output_layout
    buf = bytearray(layout.length)
    for field in layout.fields:
        if field.pic is None or field.is_group or field.redefines:
            continue
        raw, _err = store(field, Decimal(0) if field.pic.category == "NUMERIC" else "", False)
        buf[field.offset : field.offset + field.length] = raw
    return bytes(buf)


def test_cobol_wrapper_uses_sandbox_flags() -> None:
    mapping = _mapping()
    seen: dict[str, object] = {}
    record = _zeros(mapping)

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if "cobc" in argv:
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        seen["argv"] = argv
        seen["shell"] = kwargs.get("shell")
        payload = kwargs.get("input")
        assert isinstance(payload, bytes)
        assert len(payload) >= mapping.input_layout.length
        return subprocess.CompletedProcess(argv, 0, record, b"")

    spec = AdapterSpec(
        name="LOANCALC (COBOL)",
        kind="cobol",
        cobol=CobolTarget(
            program="samples/loancalc/LOANCALC.cbl",
            input_record="LOAN-IN",
            output_record="LOAN-OUT",
        ),
    )
    adapters._compiled.clear()
    result = execute(spec, mapping, {"balance": "9.00", "rate": "0.125", "days_late": "0"}, runner=fake)
    argv = seen["argv"]
    assert isinstance(argv, list)
    assert argv[0] == "docker"
    assert seen["shell"] is False
    assert "--network" in argv and "none" in argv
    assert "--memory" in argv and "--cpus" in argv
    assert result.status == "ok"
    assert result.outputs is not None
    assert result.outputs["interest"] == "0.00"


def test_cobol_local_mode_skips_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COBC_LOCAL", "1")
    mapping = _mapping()
    calls: list[list[str]] = []

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        assert kwargs.get("shell") is False
        return subprocess.CompletedProcess(argv, 0, b"" if argv[0] == "cobc" else _zeros(mapping), b"")

    spec = AdapterSpec(
        name="LOANCALC (COBOL)",
        kind="cobol",
        cobol=CobolTarget(
            program="samples/loancalc/LOANCALC.cbl", input_record="LOAN-IN", output_record="LOAN-OUT"
        ),
    )
    adapters._compiled.clear()
    result = execute(spec, mapping, {"balance": "9.00", "rate": "0.125", "days_late": "0"}, runner=fake)
    adapters._compiled.clear()
    assert calls[0][0] == "cobc" and calls[1][0].endswith("prog")
    assert all("docker" not in argv for argv in calls)
    assert result.status == "ok"


def test_cobol_compiles_once_per_source() -> None:
    mapping = _mapping()
    record = _zeros(mapping)
    compiles: list[list[str]] = []

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if "cobc" in argv:
            compiles.append(argv)
            mount = next(arg for arg in argv if arg.endswith(":/out"))
            (Path(mount.removesuffix(":/out")) / "prog").write_bytes(b"")
        return subprocess.CompletedProcess(argv, 0, record, b"")

    spec = AdapterSpec(
        name="LOANCALC (COBOL)",
        kind="cobol",
        cobol=CobolTarget(
            program="samples/loancalc/LOANCALC.cbl",
            input_record="LOAN-IN",
            output_record="LOAN-OUT",
        ),
    )
    adapters._compiled.clear()
    for _ in range(3):
        assert (
            execute(spec, mapping, {"balance": "1", "rate": "0", "days_late": "0"}, runner=fake).status
            == "ok"
        )
    adapters._compiled.clear()
    assert len(compiles) == 1


def test_cobol_compile_error_is_a_crash() -> None:
    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 1, b"", b"error: syntax")

    spec = AdapterSpec(
        name="broken",
        kind="cobol",
        cobol=CobolTarget(
            program="samples/loancalc/LOANCALC.cbl", input_record="LOAN-IN", output_record="LOAN-OUT"
        ),
    )
    adapters._compiled.clear()
    result = execute(spec, _mapping(), {"balance": "1"}, runner=fake)
    assert result.status == "crash"
    assert "syntax" in result.stderr


def test_cli_runs_generator_by_default(capsys: pytest.CaptureFixture[str]) -> None:
    loan = ROOT / "samples" / "loancalc"
    code = main(
        [
            "--mapping",
            str(loan / "mapping.json"),
            "--reference",
            sys.executable,
            str(loan / "loancalc_fixed.py"),
            "--candidate",
            sys.executable,
            str(loan / "loancalc.py"),
        ]
    )
    summary = json.loads(capsys.readouterr().out)["summary"]
    assert code == 1
    assert summary["total"] > 50
    assert summary["by_class"]["ROUNDING"] > 0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+10", Decimal(10)),
        ("01", Decimal(1)),
        (".5", Decimal("0.5")),
        ("5.", Decimal(5)),
        ("-0.50", Decimal("-0.50")),
    ],
)
def test_stdin_numbers_are_canonical_json(raw: str, expected: Decimal) -> None:
    # Issue #37: Decimal-valid but JSON-invalid spellings were spliced in raw.
    mapping = _mapping()
    path = next(m.json_path for m in mapping.fields if m.direction == "in" and m.json_type == "number")
    payload = json.loads(adapters._stdin_json(mapping, {path: raw}), parse_float=Decimal, parse_int=Decimal)
    assert payload[path] == expected


@pytest.mark.parametrize("raw", ["NaN", "Infinity", "-Infinity"])
def test_stdin_non_finite_number_is_rejected(raw: str) -> None:
    mapping = _mapping()
    path = next(m.json_path for m in mapping.fields if m.direction == "in" and m.json_type == "number")
    with pytest.raises(ValueError, match="non-finite"):
        adapters._stdin_json(mapping, {path: raw})


@pytest.mark.parametrize("constant", [b"NaN", b"Infinity", b"-Infinity"])
def test_non_finite_json_number_is_invalid_output(constant: bytes) -> None:
    # Issue #36: json.loads accepted these as Python floats.
    completed = subprocess.CompletedProcess(["x"], 0, b'{"interest": ' + constant + b"}", b"")
    status, outputs, detail = adapters._from_process(completed, _mapping())
    assert (status, outputs) == ("invalid_output", None)
    assert "non-finite" in detail


@pytest.mark.parametrize("failure", ["exit", "timeout"])
def test_failed_compile_removes_its_temp_dir(
    failure: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Issue #31: failed cobc runs used to leave /tmp/cobolstudio-cobc-* behind.
    out = tmp_path / "build"
    out.mkdir()
    monkeypatch.setattr(adapters.tempfile, "mkdtemp", lambda **_: str(out))

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if failure == "timeout":
            raise subprocess.TimeoutExpired(argv, 1)
        return subprocess.CompletedProcess(argv, 1, b"", b"error: syntax")

    target = CobolTarget(
        program="samples/loancalc/LOANCALC.cbl", input_record="LOAN-IN", output_record="LOAN-OUT"
    )
    adapters._compiled.clear()
    with pytest.raises((adapters.CompileError, subprocess.TimeoutExpired)):
        adapters._compile(target, fake)
    assert not out.exists()


@pytest.mark.parametrize("stdout", [b"", b"   \n"])
def test_empty_stdout_is_invalid_output(stdout: bytes) -> None:
    # Issue #30: exit 0 with no JSON used to parse as {} and report "ok".
    completed = subprocess.CompletedProcess(["x"], 0, stdout, b"")
    status, outputs, detail = adapters._from_process(completed, _mapping())
    assert (status, outputs, detail) == ("invalid_output", None, "stdout is not JSON")


def test_cobol_local_mode_scrubs_secrets_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COBC_LOCAL", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "secret-gemini")
    monkeypatch.setenv("ROAR_API_KEY", "secret-roar")
    mapping = _mapping()
    envs: list[dict[str, str]] = []

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        env = kwargs.get("env")
        assert isinstance(env, dict)
        envs.append(env)
        return subprocess.CompletedProcess(argv, 0, b"" if argv[0] == "cobc" else _zeros(mapping), b"")

    spec = AdapterSpec(
        name="LOANCALC (COBOL)",
        kind="cobol",
        cobol=CobolTarget(
            program="samples/loancalc/LOANCALC.cbl", input_record="LOAN-IN", output_record="LOAN-OUT"
        ),
    )
    adapters._compiled.clear()
    result = execute(spec, mapping, {"balance": "9.00", "rate": "0.125", "days_late": "0"}, runner=fake)
    adapters._compiled.clear()
    assert result.status == "ok"
    assert len(envs) == 2
    for env in envs:
        assert "GEMINI_API_KEY" not in env
        assert "ROAR_API_KEY" not in env


def test_cobol_local_mode_timeout_skips_docker_kill(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COBC_LOCAL", "1")
    calls: list[list[str]] = []

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        if argv[0] == "cobc":
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        raise subprocess.TimeoutExpired(argv, 1)

    spec = AdapterSpec(
        name="LOANCALC (COBOL)",
        kind="cobol",
        cobol=CobolTarget(
            program="samples/loancalc/LOANCALC.cbl", input_record="LOAN-IN", output_record="LOAN-OUT"
        ),
    )
    adapters._compiled.clear()
    result = execute(spec, _mapping(), {"balance": "9.00", "rate": "0.125", "days_late": "0"}, runner=fake)
    adapters._compiled.clear()
    assert result.status == "timeout"
    assert all(argv[0] != "docker" for argv in calls)


def test_cobol_compile_cache_is_thread_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COBC_LOCAL", "1")
    compiles = 0
    lock = threading.Lock()
    entered = threading.Event()
    release = threading.Event()

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        nonlocal compiles
        if argv[0] == "cobc":
            entered.set()
            release.wait(5)
            with lock:
                compiles += 1
            out = Path(argv[argv.index("-o") + 1])
            out.write_bytes(b"")
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    target = CobolTarget(
        program="samples/loancalc/LOANCALC.cbl", input_record="LOAN-IN", output_record="LOAN-OUT"
    )
    adapters._compiled.clear()
    results: list[Path] = []
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            results.append(adapters._compile(target, fake))
        except BaseException as exc:
            errors.append(exc)

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    assert entered.wait(5)
    t2.start()
    release.set()
    t1.join(5)
    t2.join(5)
    adapters._compiled.clear()
    assert not errors
    assert compiles == 1
    assert len(results) == 2 and results[0] == results[1]
