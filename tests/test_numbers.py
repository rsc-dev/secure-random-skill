"""The ``int`` subcommand."""

from __future__ import annotations

import re
import time

import pytest
from conftest import Cli, metadata

LIMIT = 2**4096


def integers(cli: Cli, *options: str) -> list[int]:
    result = cli("int", *options)
    assert result.code == 0, result.err
    return [int(line) for line in result.lines]


# --- range -----------------------------------------------------------------------------


def test_single_draw_is_one_base10_line(cli: Cli) -> None:
    result = cli("int", "--min", "1", "--max", "6")
    assert result.code == 0
    assert re.fullmatch(r"[1-6]\n", result.out)


def test_small_range_covers_every_value_and_nothing_else(cli: Cli) -> None:
    values = integers(cli, "--min", "1", "--max", "6", "--count", "1000")
    assert set(values) == {1, 2, 3, 4, 5, 6}


@pytest.mark.parametrize("form", [["--min", "-5"], ["--min=-5"]])
def test_negative_bounds_are_accepted(cli: Cli, form: list[str]) -> None:
    values = integers(cli, *form, "--max", "5", "--count", "200")
    assert set(values) == set(range(-5, 6))


def test_256_bit_range_uses_the_whole_width(cli: Cli) -> None:
    values = integers(cli, "--min", "0", "--max", str(2**256 - 1), "--count", "50")
    assert all(0 <= value < 2**256 for value in values)
    assert max(value.bit_length() for value in values) > 240


def test_degenerate_range_returns_its_only_value(cli: Cli) -> None:
    result = cli("int", "--min", "7", "--max", "7")
    assert result.code == 0
    assert result.out == "7\n"


def test_limit_bounds_are_accepted(cli: Cli) -> None:
    values = integers(cli, "--min", str(-LIMIT), "--max", str(LIMIT))
    assert -LIMIT <= values[0] <= LIMIT


@pytest.mark.parametrize(
    "options",
    [
        ["--min", "6", "--max", "1"],
        ["--max", "6"],
        ["--min", "1"],
        ["--min", "1.5", "--max", "6"],
        ["--min", "1", "--max", "abc"],
        ["--min", "1", "--max", "1e3"],
        ["--min", "1", "--max", "٦"],
        ["--min", "1", "--max", "1_000"],
        ["--min", "0", "--max", str(LIMIT + 1)],
        ["--min", str(-LIMIT - 1), "--max", "0"],
        ["--min", "0", "--max", "9" * 5000],
    ],
)
def test_invalid_bounds_are_a_usage_error(cli: Cli, options: list[str]) -> None:
    result = cli("int", *options)
    assert result.code == 2
    assert result.out == ""


# --- count -----------------------------------------------------------------------------


def test_count_yields_that_many_draws_in_range(cli: Cli) -> None:
    values = integers(cli, "--min", "1", "--max", "100", "--count", "50")
    assert len(values) == 50
    assert all(1 <= value <= 100 for value in values)


def test_draws_are_with_replacement_by_default(cli: Cli) -> None:
    values = integers(cli, "--min", "1", "--max", "2", "--count", "100")
    assert len(values) == 100
    assert set(values) == {1, 2}


def test_maximum_count_is_accepted(cli: Cli) -> None:
    assert len(integers(cli, "--min", "1", "--max", "6", "--count", "10000")) == 10000


@pytest.mark.parametrize("count", ["0", "10001", "x"])
def test_count_out_of_range_is_a_usage_error(cli: Cli, count: str) -> None:
    result = cli("int", "--min", "1", "--max", "6", "--count", count)
    assert result.code == 2
    assert result.out == ""


# --- unique ----------------------------------------------------------------------------


def test_full_range_unique_sample_is_a_permutation(cli: Cli) -> None:
    values = integers(cli, "--min", "0", "--max", "9", "--count", "10", "--unique")
    assert sorted(values) == list(range(10))


def test_unique_sample_at_negative_offset(cli: Cli) -> None:
    values = integers(cli, "--min", "-3", "--max", "3", "--count", "7", "--unique")
    assert sorted(values) == list(range(-3, 4))


def test_unique_values_are_distinct(cli: Cli) -> None:
    values = integers(cli, "--min", "0", "--max", "1999", "--count", "1000", "--unique")
    assert len(set(values)) == 1000
    assert all(0 <= value <= 1999 for value in values)


def test_unique_count_above_range_size_is_a_usage_error(cli: Cli) -> None:
    result = cli("int", "--min", "1", "--max", "5", "--count", "6", "--unique")
    assert result.code == 2
    assert result.out == ""
    assert "the range holds only 5 values" in result.err


def test_sparse_unique_sample_from_128_bit_range_is_fast(cli: Cli) -> None:
    started = time.monotonic()
    values = integers(cli, "--min", "0", "--max", str(2**128 - 1), "--count", "5", "--unique")
    assert time.monotonic() - started < 1.0
    assert len(set(values)) == 5
    assert all(0 <= value < 2**128 for value in values)


# --- entropy ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("options", "bits"),
    [
        (["--min", "1", "--max", "6"], 2.6),
        (["--min", "0", "--max", "255"], 8.0),
        (["--min", "7", "--max", "7"], 0.0),
        # log2(10!) / 10
        (["--min", "0", "--max", "9", "--count", "10", "--unique"], 2.2),
    ],
)
def test_entropy_per_value(cli: Cli, options: list[str], bits: float) -> None:
    result = cli("int", *options)
    record = metadata(result.err)
    assert record["kind"] == "int"
    assert record["entropy_bits"] == bits
