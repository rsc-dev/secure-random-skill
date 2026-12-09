"""The ``bytes`` subcommand."""

from __future__ import annotations

import base64
import re
from pathlib import Path

import pytest
from conftest import Cli, metadata


def test_default_is_lowercase_hex_with_newline(cli: Cli) -> None:
    result = cli("bytes", "32")
    assert result.code == 0
    assert re.fullmatch(r"[0-9a-f]{64}\n", result.out)


def test_two_invocations_differ(cli: Cli) -> None:
    assert cli("bytes", "32").out != cli("bytes", "32").out


@pytest.mark.parametrize("length", [1, 7, 33])
def test_hex_decodes_to_requested_length(cli: Cli, length: int) -> None:
    result = cli("bytes", str(length))
    assert len(bytes.fromhex(result.out.strip())) == length


@pytest.mark.parametrize("length", ["0", "-1", "1048577", "abc", "1.5", "0x10", "٣٢", ""])
def test_invalid_length_is_a_usage_error(cli: Cli, length: str) -> None:
    result = cli("bytes", length)
    assert result.code == 2
    assert result.out == ""


def test_missing_length_is_a_usage_error(cli: Cli) -> None:
    result = cli("bytes")
    assert result.code == 2
    assert result.out == ""


def test_base64url_is_unpadded_and_url_safe(cli: Cli) -> None:
    result = cli("bytes", "32", "--encoding", "base64url")
    text = result.out.rstrip("\n")
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", text)
    assert len(base64.urlsafe_b64decode(text + "=")) == 32


def test_base64_is_standard_and_padded(cli: Cli) -> None:
    result = cli("bytes", "16", "--encoding", "base64")
    text = result.out.rstrip("\n")
    assert re.fullmatch(r"[A-Za-z0-9+/]{22}==", text)
    assert len(base64.b64decode(text, validate=True)) == 16


def test_unknown_encoding_is_a_usage_error(cli: Cli) -> None:
    result = cli("bytes", "16", "--encoding", "base32")
    assert result.code == 2
    assert result.out == ""


def test_raw_without_out_is_a_usage_error(cli: Cli) -> None:
    result = cli("bytes", "32", "--encoding", "raw")
    assert result.code == 2
    assert result.out == ""


def test_raw_file_holds_exactly_the_bytes(
    cli: Cli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    result = cli("bytes", "32", "--encoding", "raw", "--out", "key.bin")
    assert result.code == 0
    assert (tmp_path / "key.bin").stat().st_size == 32
    assert metadata(result.out)["bytes_written"] == 32


def test_more_than_4096_bytes_requires_out(cli: Cli) -> None:
    result = cli("bytes", "4097")
    assert result.code == 2
    assert result.out == ""
    assert "--out is required above 4096 bytes" in result.err


def test_4096_bytes_may_go_to_stdout(cli: Cli) -> None:
    result = cli("bytes", "4096")
    assert result.code == 0
    assert re.fullmatch(r"[0-9a-f]{8192}\n", result.out)


def test_large_value_is_written_to_file(cli: Cli, tmp_path: Path) -> None:
    target = tmp_path / "big.bin"
    result = cli("bytes", "1048576", "--encoding", "raw", "--out", str(target))
    assert result.code == 0
    assert target.stat().st_size == 1048576


def test_entropy_is_eight_bits_per_byte(cli: Cli) -> None:
    assert metadata(cli("bytes", "20").err)["entropy_bits"] == 160
