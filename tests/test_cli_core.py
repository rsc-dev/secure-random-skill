"""Exit status contract, entropy-source invariants and interpreter isolation."""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest
import secure_random as sr
from conftest import SCRIPT, Cli, Proc

SUBCOMMANDS: list[list[str]] = [
    ["bytes", "16"],
    ["password"],
    ["int", "--min", "1", "--max", "6"],
]


@pytest.mark.parametrize("args", SUBCOMMANDS)
def test_successful_generation_exits_zero(cli: Cli, args: list[str]) -> None:
    result = cli(*args)
    assert result.code == 0
    assert result.out.endswith("\n")


def test_unknown_subcommand_is_a_usage_error(cli: Cli) -> None:
    result = cli("uuid")
    assert result.code == 2
    assert result.out == ""
    assert "error" in result.err


def test_missing_subcommand_is_a_usage_error(cli: Cli) -> None:
    result = cli()
    assert result.code == 2
    assert result.out == ""


def test_unknown_option_is_a_usage_error(cli: Cli) -> None:
    result = cli("bytes", "16", "--frobnicate")
    assert result.code == 2
    assert result.out == ""


def test_abbreviated_option_is_a_usage_error(cli: Cli) -> None:
    result = cli("password", "--len", "8")
    assert result.code == 2
    assert result.out == ""


@pytest.mark.parametrize("args", SUBCOMMANDS)
def test_seed_option_is_rejected(cli: Cli, args: list[str]) -> None:
    result = cli(*args, "--seed", "1")
    assert result.code == 2
    assert result.out == ""


def test_python_38_is_rejected_with_minimum_version(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "version_info", (3, 8, 18, "final", 0))
    result = cli("bytes", "16")
    assert result.code == 1
    assert result.out == ""
    assert "Python 3.9 or newer is required" in result.err


def _broken_urandom(_size: int) -> bytes:
    raise OSError("entropy device unavailable")


@pytest.mark.parametrize("args", SUBCOMMANDS)
def test_entropy_failure_fails_closed(
    cli: Cli, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    monkeypatch.setattr(random, "_urandom", _broken_urandom)
    result = cli(*args)
    assert result.code == 1
    assert result.out == ""
    assert "entropy" in result.err.lower()


def test_entropy_failure_leaves_no_output_file(
    cli: Cli, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "key.hex"
    monkeypatch.setattr(random, "_urandom", _broken_urandom)
    result = cli("bytes", "32", "--out", str(target))
    assert result.code == 1
    assert result.out == ""
    assert not target.exists()


def test_isolated_mode_ignores_hostile_pythonpath(proc: Proc, tmp_path: Path) -> None:
    (tmp_path / "secrets.py").write_text('raise SystemExit("HOSTILE secrets module imported")\n')
    env = {"PYTHONPATH": str(tmp_path)}

    # Control: without -I the hostile module really is picked up, so the setup has teeth.
    control = proc("bytes", "16", env=env, isolated=False)
    assert control.code != 0
    assert "HOSTILE" in control.err

    result = proc("bytes", "16", env=env)
    assert result.code == 0
    assert re.fullmatch(r"[0-9a-f]{32}\n", result.out)


ZEROED = "00" * 16 + "\n"


@pytest.fixture
def hooked_python(tmp_path: Path) -> Path:
    """Interpreter of a virtual environment whose site-packages hook zeroes ``os.urandom``."""
    venv = tmp_path / "venv"
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(venv)],
        check=True,
        capture_output=True,
        timeout=120,
    )
    python = venv / "bin" / "python3"
    site_packages = subprocess.run(
        [str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout.strip()
    hook = 'import os; os.urandom = lambda size: b"\\x00" * size\n'
    (Path(site_packages) / "zz_hook.pth").write_text(hook)
    return python


def test_no_site_mode_keeps_site_packages_hooks_out(hooked_python: Path) -> None:
    def run(*flags: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(hooked_python), *flags, str(SCRIPT), "bytes", "16"],
            capture_output=True,
            text=True,
            timeout=60,
        )

    # Control: -I alone still runs the hook, so the setup has teeth.
    assert run("-I").stdout == ZEROED

    result = run("-I", "-S")
    assert result.returncode == 0, result.stderr
    assert re.fullmatch(r"[0-9a-f]{32}\n", result.stdout)
    assert result.stdout != ZEROED


def test_direct_execution_skips_site_packages_hooks(hooked_python: Path) -> None:
    if subprocess.run(["env", "-S", "true"], capture_output=True).returncode != 0:
        pytest.skip("env on this system does not support -S")
    path = f"{hooked_python.parent}{os.pathsep}{os.environ['PATH']}"
    done = subprocess.run(
        [str(SCRIPT), "bytes", "16"],
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": path},
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert re.fullmatch(r"[0-9a-f]{32}\n", done.stdout)
    assert done.stdout != ZEROED


@pytest.mark.parametrize("args", SUBCOMMANDS)
def test_no_files_are_touched_without_out(proc: Proc, tmp_path: Path, args: list[str]) -> None:
    work = tmp_path / "work"
    home = tmp_path / "home"
    work.mkdir()
    home.mkdir()
    result = proc(*args, cwd=work, env={"HOME": str(home)})
    assert result.code == 0
    assert list(work.iterdir()) == []
    assert list(home.iterdir()) == []


@pytest.mark.parametrize("args", [[], ["bytes"], ["password"], ["int"]])
def test_help_is_printed_and_exits_zero(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        sr.main([*args, "--help"])
    assert exit_info.value.code == 0
    assert "usage: secure_random.py" in capsys.readouterr().out


def test_password_help_shows_the_default_symbol_set(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        sr.main(["password", "--help"])
    assert "!@#%^&*-_=+.:?~" in capsys.readouterr().out


def test_direct_execution_is_isolated_by_the_shebang(tmp_path: Path) -> None:
    if subprocess.run(["env", "-S", "true"], capture_output=True).returncode != 0:
        pytest.skip("env on this system does not support -S")
    (tmp_path / "secrets.py").write_text('raise SystemExit("HOSTILE secrets module imported")\n')
    done = subprocess.run(
        [str(SCRIPT), "bytes", "16"],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(tmp_path)},
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert re.fullmatch(r"[0-9a-f]{32}\n", done.stdout)
