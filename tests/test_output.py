"""How values leave the process: stdout contract, file sink, metadata, cleanup."""

from __future__ import annotations

import os
import re
import resource
import shlex
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import SCRIPT, Cli, Proc, Result, json_lines, metadata


@pytest.fixture
def in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def umask_000() -> Iterator[None]:
    previous = os.umask(0)
    try:
        yield
    finally:
        os.umask(previous)


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.lstat().st_mode)


# --- stdout mode -----------------------------------------------------------------------


def test_stdout_holds_only_the_value(cli: Cli) -> None:
    result = cli("bytes", "16")
    assert re.fullmatch(r"[0-9a-f]{32}\n", result.out)


def test_command_substitution_captures_exactly_the_value() -> None:
    generator = f"{shlex.quote(sys.executable)} -I -S {shlex.quote(str(SCRIPT))} bytes 16"
    done = subprocess.run(
        ["sh", "-c", f'value=$({generator}); printf "%s" "$value"'],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0
    assert re.fullmatch(r"[0-9a-f]{32}", done.stdout)


def test_warning_goes_to_stderr_only(cli: Cli) -> None:
    result = cli("password", "--classes", "digits", "--length", "6")
    assert re.fullmatch(r"[0-9]{6}\n", result.out)
    assert "warning" in result.err


def test_metadata_goes_to_stderr_in_stdout_mode(cli: Cli) -> None:
    result = cli("bytes", "32")
    assert metadata(result.err) == {"kind": "bytes", "count": 1, "entropy_bits": 256}
    assert json_lines(result.out) == []


def test_closed_stdout_is_a_clean_runtime_failure() -> None:
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-S", str(SCRIPT), "bytes", "16"],
            stdout=write_end,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
        )
    finally:
        os.close(write_end)
    assert done.returncode == 1
    assert "cannot write to stdout" in done.stderr
    assert "Traceback" not in done.stderr
    assert "Exception ignored" not in done.stderr


def _close_stdout() -> None:
    os.close(1)


def _close_stderr() -> None:
    os.close(2)


def test_missing_stdout_descriptor_is_a_clean_runtime_failure(proc: Proc) -> None:
    # Started with descriptor 1 closed (``>&-``), Python has no sys.stdout at all.
    result = proc("bytes", "16", preexec_fn=_close_stdout)
    assert result.code == 1
    assert "cannot write to stdout" in result.err
    assert "Traceback" not in result.err


def test_missing_stderr_descriptor_keeps_stdout_value_only(proc: Proc) -> None:
    # With no sys.stderr, metadata and the warning must be dropped, not sent to stdout.
    result = proc("password", "--classes", "digits", "--length", "6", preexec_fn=_close_stderr)
    assert result.code == 0
    assert re.fullmatch(r"[0-9]{6}\n", result.out)


def test_missing_stderr_descriptor_keeps_diagnostics_off_stdout(proc: Proc) -> None:
    result = proc("bytes", "0", preexec_fn=_close_stderr)
    assert result.code == 2
    assert result.out == ""


def test_broken_stderr_does_not_fail_a_delivered_value() -> None:
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-S", str(SCRIPT), "bytes", "16"],
            stdout=subprocess.PIPE,
            stderr=write_end,
            text=True,
            timeout=60,
        )
    finally:
        os.close(write_end)
    assert done.returncode == 0
    assert re.fullmatch(r"[0-9a-f]{32}\n", done.stdout)


# --- file sink -------------------------------------------------------------------------


def test_file_mode_reports_on_stdout_and_keeps_stderr_empty(cli: Cli, in_tmp: Path) -> None:
    result = cli("bytes", "32", "--out", "key.hex")
    assert result.code == 0
    assert result.out.count("\n") == 1
    assert metadata(result.out) == {
        "kind": "bytes",
        "count": 1,
        "entropy_bits": 256,
        "out": "key.hex",
        "bytes_written": 64,
    }
    assert result.err == ""


def test_file_mode_keeps_the_value_off_both_streams(cli: Cli, in_tmp: Path) -> None:
    result = cli("password", "--out", "secret.txt")
    value = (in_tmp / "secret.txt").read_text()
    streams = result.out + result.err
    assert len(value) == 24
    assert value not in streams
    fragments = [value[i : i + 8] for i in range(len(value) - 7)]
    assert not any(fragment in streams for fragment in fragments)


def test_several_values_cannot_share_one_file(cli: Cli, in_tmp: Path) -> None:
    result = cli("password", "--count", "2", "--out", "secret.txt")
    assert result.code == 2
    assert result.out == ""
    assert not (in_tmp / "secret.txt").exists()


def test_int_has_no_file_sink(cli: Cli, in_tmp: Path) -> None:
    result = cli("int", "--min", "1", "--max", "6", "--out", "n.txt")
    assert result.code == 2
    assert not (in_tmp / "n.txt").exists()


def test_new_file_is_owner_only_under_permissive_umask(
    cli: Cli, in_tmp: Path, umask_000: None
) -> None:
    result = cli("bytes", "32", "--out", "key.hex")
    assert result.code == 0
    assert mode_of(in_tmp / "key.hex") == 0o600


def test_existing_file_is_refused_and_left_unchanged(cli: Cli, in_tmp: Path) -> None:
    target = in_tmp / "key.hex"
    target.write_text("keep me")
    target.chmod(0o644)
    result = cli("bytes", "32", "--out", "key.hex")
    assert result.code == 1
    assert result.out == ""
    assert target.read_text() == "keep me"
    assert mode_of(target) == 0o644


def test_existing_directory_is_refused(cli: Cli, in_tmp: Path) -> None:
    (in_tmp / "key.hex").mkdir()
    result = cli("bytes", "32", "--out", "key.hex")
    assert result.code == 1
    assert (in_tmp / "key.hex").is_dir()
    assert list((in_tmp / "key.hex").iterdir()) == []


def test_symlink_target_is_refused_and_victim_unchanged(cli: Cli, in_tmp: Path) -> None:
    victim = in_tmp / "victim.txt"
    victim.write_text("precious")
    (in_tmp / "link").symlink_to(victim)
    result = cli("bytes", "32", "--out", "link")
    assert result.code == 1
    assert result.out == ""
    assert victim.read_text() == "precious"
    assert (in_tmp / "link").is_symlink()


def test_dangling_symlink_is_refused_and_victim_stays_absent(cli: Cli, in_tmp: Path) -> None:
    victim = in_tmp / "victim.txt"
    (in_tmp / "link").symlink_to(victim)
    result = cli("bytes", "32", "--out", "link")
    assert result.code == 1
    assert not victim.exists()


def test_missing_parent_directory_is_not_created(cli: Cli, in_tmp: Path) -> None:
    result = cli("bytes", "32", "--out", "missing/key.hex")
    assert result.code == 1
    assert result.out == ""
    assert not (in_tmp / "missing").exists()


def test_password_file_holds_exactly_the_password(cli: Cli, in_tmp: Path) -> None:
    cli("password", "--length", "24", "--out", "pw.txt")
    assert (in_tmp / "pw.txt").stat().st_size == 24


def test_hex_file_has_no_trailing_newline(cli: Cli, in_tmp: Path) -> None:
    cli("bytes", "32", "--out", "key.hex")
    content = (in_tmp / "key.hex").read_bytes()
    assert re.fullmatch(rb"[0-9a-f]{64}", content)


def _forbid_file_growth() -> None:
    _soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, hard))


def test_write_failure_removes_the_file(proc: Proc, tmp_path: Path) -> None:
    # A zero file-size limit lets the file be created but makes the write fail for real.
    result = proc("bytes", "32", "--out", "key.hex", cwd=tmp_path, preexec_fn=_forbid_file_growth)
    assert result.code == 1
    assert result.out == ""
    assert "key.hex" in result.err
    assert not (tmp_path / "key.hex").exists()


def test_file_is_removed_when_the_result_cannot_be_reported(proc: Proc, tmp_path: Path) -> None:
    # The value was written, but stdout is unusable, so the run fails: no file may remain.
    result = proc("bytes", "32", "--out", "key.hex", cwd=tmp_path, preexec_fn=_close_stdout)
    assert result.code == 1
    assert "cannot write to stdout" in result.err
    assert "Traceback" not in result.err
    assert not (tmp_path / "key.hex").exists()


def run_as_non_posix(cli: Cli, monkeypatch: pytest.MonkeyPatch, *args: str) -> Result:
    # Patch only for the duration of the call: pathlib and pytest also consult os.name.
    with monkeypatch.context() as patch:
        patch.setattr(os, "name", "nt")
        return cli(*args)


def test_file_sink_refuses_non_posix_platform(
    cli: Cli, in_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = run_as_non_posix(cli, monkeypatch, "bytes", "32", "--out", "key.hex")
    assert result.code == 1
    assert result.out == ""
    assert "--out requires a POSIX system" in result.err
    assert not (in_tmp / "key.hex").exists()


def test_stdout_mode_still_works_on_non_posix_platform(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = run_as_non_posix(cli, monkeypatch, "bytes", "16")
    assert result.code == 0
    assert re.fullmatch(r"[0-9a-f]{32}\n", result.out)
