"""I-05: sandbox hardening for COBOL / untrusted executions.

Unit tests use a fake runner. The `docker` tests run the real GnuCOBOL image and are skipped
when docker or the image (`make cobol-image`) is not available.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from cobolstudio.contracts.edgecase import AdapterSpec, CobolTarget, Mapping
from cobolstudio.edgecase import adapters

ROOT = Path(__file__).resolve().parents[3]


def _mapping() -> Mapping:
    path = ROOT / "samples" / "loancalc" / "mapping.json"
    return Mapping.model_validate_json(path.read_text(encoding="utf-8"))


SANDBOX_FLAGS = [
    ("--network", "none"),
    ("--pids-limit", "64"),
    ("--memory-swap", "256m"),
    ("--cap-drop", "ALL"),
    ("--security-opt", "no-new-privileges"),
]


def _cobol_spec(timeout_ms: int = 1000) -> AdapterSpec:
    target = CobolTarget(
        program="samples/loancalc/LOANCALC.cbl", input_record="LOAN-IN", output_record="LOAN-OUT"
    )
    return AdapterSpec(name="cobol", kind="cobol", cobol=target, timeout_ms=timeout_ms)


def _pairs(argv: list[str]) -> set[tuple[str, str]]:
    return set(zip(argv, argv[1:], strict=False))


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Skip the real cobc step: pretend LOANCALC is already compiled into tmp_path."""
    (tmp_path / "prog").write_bytes(b"")
    monkeypatch.setattr(adapters, "_compile", lambda target, runner: tmp_path)
    return tmp_path


def test_cobol_run_is_hardened(built: Path) -> None:
    seen: list[list[str]] = []

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 1, b"", b"boom")

    adapters.execute(_cobol_spec(), _mapping(), {}, runner=fake)
    argv = seen[0]
    for pair in SANDBOX_FLAGS:
        assert pair in _pairs(argv)
    assert "--read-only" in argv
    assert any(a.startswith("/tmp:") for a in argv)
    assert "--name" in argv and argv[argv.index("--name") + 1].startswith("cobolstudio-")


def test_timeout_kills_the_container_and_reports_timeout(built: Path) -> None:
    calls: list[list[str]] = []

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        if argv[:2] == ["docker", "run"]:
            raise subprocess.TimeoutExpired(argv, 1)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    result = adapters.execute(_cobol_spec(), _mapping(), {}, runner=fake)
    assert result.status == "timeout"
    name = calls[0][calls[0].index("--name") + 1]
    assert calls[1] == ["docker", "kill", name]


def test_failed_kill_still_reports_timeout(built: Path) -> None:
    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if argv[:2] == ["docker", "kill"]:
            raise OSError("docker is gone")
        raise subprocess.TimeoutExpired(argv, 1)

    assert adapters.execute(_cobol_spec(), _mapping(), {}, runner=fake).status == "timeout"


def test_compile_timeout_kills_its_container(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(adapters.tempfile, "mkdtemp", lambda **_: str(tmp_path / "b"))
    (tmp_path / "b").mkdir()
    calls: list[list[str]] = []

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        if "cobc" in argv:
            raise subprocess.TimeoutExpired(argv, 1)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    adapters._compiled.clear()
    target = _cobol_spec().cobol
    assert target is not None
    with pytest.raises(subprocess.TimeoutExpired):
        adapters._compile(target, fake)
    assert calls[1][:2] == ["docker", "kill"]
    assert "--read-only" in calls[0] and ("--network", "none") in _pairs(calls[0])


def test_compile_never_runs_as_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # #97: a root API process must not pass `--user 0:0` (it overrides the image's runner user).
    chowned: list[tuple[str, int, int]] = []
    monkeypatch.setattr(adapters.os, "getuid", lambda: 0, raising=False)
    monkeypatch.setattr(adapters.os, "getgid", lambda: 0, raising=False)
    monkeypatch.setattr(adapters.os, "chown", lambda p, u, g: chowned.append((str(p), u, g)), raising=False)
    assert adapters._compile_user(tmp_path) == ["--user", "1000:1000"]
    assert chowned == [(str(tmp_path), 1000, 1000)]


def test_compile_keeps_a_non_root_host_uid(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(adapters.os, "getuid", lambda: 1234, raising=False)
    monkeypatch.setattr(adapters.os, "getgid", lambda: 99, raising=False)
    assert adapters._compile_user(tmp_path) == ["--user", "1234:99"]


def test_command_adapter_gets_no_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret-value")
    monkeypatch.setenv("PATH", "/usr/bin")
    seen: dict[str, object] = {}

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        seen["env"] = kwargs.get("env")
        return subprocess.CompletedProcess(argv, 0, b'{"interest": 1}', b"")

    spec = AdapterSpec(name="py", kind="command", command=["python", "x.py"])
    adapters.execute(spec, _mapping(), {}, runner=fake)
    env = seen["env"]
    assert isinstance(env, dict)
    assert env.get("PATH") == "/usr/bin"
    assert "GEMINI_API_KEY" not in env and "AWS_SECRET_ACCESS_KEY" not in env


def _image_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        probe = subprocess.run(
            ["docker", "image", "inspect", adapters._image()],
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False  # #93: a hung dockerd skips the docker tests instead of failing collection
    return probe.returncode == 0


docker = pytest.mark.skipif(not _image_available(), reason="needs docker + `make cobol-image`")


def _sandboxed(*cmd: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    argv = ["docker", "run", "--rm", *adapters._SANDBOX, adapters._image(), *cmd]
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)


@docker
def test_real_sandbox_has_no_network() -> None:
    # Only the loopback interface exists, so no route out of the container.
    out = _sandboxed("cat", "/proc/net/dev").stdout
    interfaces = {line.split(":")[0].strip() for line in out.splitlines()[2:]}
    assert interfaces == {"lo"}


@docker
def test_real_sandbox_root_is_read_only_and_tmp_is_writable() -> None:
    assert _sandboxed("sh", "-c", "touch /home/runner/x").returncode != 0
    assert _sandboxed("sh", "-c", "touch /tmp/x").returncode == 0


@docker
def test_real_sandbox_runs_as_non_root() -> None:
    assert _sandboxed("id", "-u").stdout.strip() != "0"


@docker
def test_real_timeout_kills_the_runaway_container() -> None:
    name = adapters._container_name()
    argv = ["docker", "run", "--rm", "--name", name, *adapters._SANDBOX, adapters._image()]
    argv += ["sh", "-c", "while :; do :; done"]

    def start() -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(argv, capture_output=True, timeout=3, check=False)

    with pytest.raises(subprocess.TimeoutExpired):
        adapters._killing_on_timeout(subprocess.run, name, start)
    left = subprocess.run(
        ["docker", "ps", "-q", "--filter", f"name={name}"], capture_output=True, text=True, timeout=30
    )
    assert left.stdout.strip() == ""
