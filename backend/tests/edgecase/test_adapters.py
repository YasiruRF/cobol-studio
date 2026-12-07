"""Command and COBOL adapters (E-04)."""

import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from cobolstudio.contracts.edgecase import AdapterSpec, CobolTarget, Mapping
from cobolstudio.core.datamodel.store import store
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
