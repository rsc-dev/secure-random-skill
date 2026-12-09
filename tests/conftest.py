"""Shared fixtures: run the generator in-process or as a real ``python3 -I -S`` subprocess."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

import pytest

# The skill directory is installed as it stands (symlink or copy); importing the
# generator from the tests must not leave a __pycache__ inside it.
sys.dont_write_bytecode = True

import secure_random as sr  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "secure-random"
SCRIPT = SKILL_DIR / "scripts" / "secure_random.py"


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()


def json_lines(text: str) -> list[dict[str, Any]]:
    """Return every line of ``text`` that is a JSON object."""
    found: list[dict[str, Any]] = []
    for line in text.splitlines():
        if line.startswith("{"):
            found.append(json.loads(line))
    return found


def metadata(text: str) -> dict[str, Any]:
    """Return the single metadata object in ``text``; fail unless there is exactly one."""
    found = json_lines(text)
    assert len(found) == 1, f"expected exactly one metadata line, got {len(found)}: {text!r}"
    return found[0]


class Cli(Protocol):
    def __call__(self, *args: str) -> Result: ...


class Proc(Protocol):
    def __call__(
        self,
        *args: str,
        env: Mapping[str, str] | None = None,
        cwd: Path | None = None,
        isolated: bool = True,
        preexec_fn: Callable[[], None] | None = None,
    ) -> Result: ...


@pytest.fixture
def cli(capsys: pytest.CaptureFixture[str]) -> Cli:
    """Run the generator in-process through ``main``."""

    def run(*args: str) -> Result:
        code = sr.main(list(args))
        captured = capsys.readouterr()
        return Result(code, captured.out, captured.err)

    return run


@pytest.fixture
def proc() -> Proc:
    """Run the generator as a separate interpreter, isolated (``-I -S``) by default."""

    def run(
        *args: str,
        env: Mapping[str, str] | None = None,
        cwd: Path | None = None,
        isolated: bool = True,
        preexec_fn: Callable[[], None] | None = None,
    ) -> Result:
        command = [sys.executable, *(["-I", "-S"] if isolated else []), str(SCRIPT), *args]
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            env={**os.environ, **(env or {})},
            cwd=cwd,
            timeout=60,
            preexec_fn=preexec_fn,
        )
        return Result(done.returncode, done.stdout, done.stderr)

    return run
