"""The ``password`` subcommand."""

from __future__ import annotations

import itertools
import math
import secrets
import string
from collections.abc import Sequence
from typing import Any

import pytest
import secure_random as sr
from conftest import Cli, metadata

LOWER = set(string.ascii_lowercase)
UPPER = set(string.ascii_uppercase)
DIGITS = set(string.digits)
SYMBOLS = set("!@#%^&*-_=+.:?~")
DEFAULT_ALPHABET = LOWER | UPPER | DIGITS | SYMBOLS


def sample(cli: Cli, *options: str, total: int = 1000) -> list[str]:
    """Generate ``total`` passwords with ``options``, 100 per invocation."""
    passwords: list[str] = []
    for _ in range(total // 100):
        result = cli("password", "--count", "100", *options)
        assert result.code == 0, result.err
        passwords += result.lines
    return passwords


# --- classes and length ----------------------------------------------------------------


def test_default_is_24_characters_from_the_default_alphabet(cli: Cli) -> None:
    result = cli("password")
    assert result.code == 0
    assert result.out.endswith("\n")
    assert len(result.lines) == 1
    assert len(result.lines[0]) == 24
    assert set(result.lines[0]) <= DEFAULT_ALPHABET


def test_digits_only_yields_fixed_width_digit_strings(cli: Cli) -> None:
    passwords = sample(cli, "--classes", "digits", "--length", "6", total=100)
    assert all(len(p) == 6 and set(p) <= DIGITS for p in passwords)


def test_class_subset_restricts_the_alphabet(cli: Cli) -> None:
    passwords = sample(cli, "--classes", "lower,upper,digits", total=200)
    assert all(set(p) <= LOWER | UPPER | DIGITS for p in passwords)


@pytest.mark.parametrize(
    "options",
    [
        ["--classes", "lower,emoji"],
        ["--classes", ""],
        ["--classes", "lower,,upper"],
        ["--length", "0"],
        ["--length", "1025"],
        ["--length", "abc"],
    ],
)
def test_invalid_class_or_length_is_a_usage_error(cli: Cli, options: list[str]) -> None:
    result = cli("password", *options)
    assert result.code == 2
    assert result.out == ""


def test_maximum_length_is_accepted(cli: Cli) -> None:
    result = cli("password", "--length", "1024")
    assert result.code == 0
    assert len(result.lines[0]) == 1024


# --- symbols ---------------------------------------------------------------------------


def test_default_symbols_are_exactly_the_documented_set(cli: Cli) -> None:
    passwords = sample(cli)
    seen = set("".join(passwords)) - LOWER - UPPER - DIGITS
    assert seen == SYMBOLS
    assert not seen & set(" \t'\"`\\$")


@pytest.mark.parametrize("form", [["--symbols", "-_"], ["--symbols=-_"]])
def test_custom_symbol_set_replaces_the_default(cli: Cli, form: list[str]) -> None:
    passwords = sample(cli, *form, total=200)
    assert set("".join(passwords)) - LOWER - UPPER - DIGITS == {"-", "_"}


@pytest.mark.parametrize("symbols", ["a-", " ", "é", "", "\t-", "7"])
def test_invalid_custom_symbol_is_a_usage_error(cli: Cli, symbols: str) -> None:
    result = cli("password", "--symbols", symbols)
    assert result.code == 2
    assert result.out == ""


def test_symbols_option_without_symbols_class_is_a_usage_error(cli: Cli) -> None:
    result = cli("password", "--classes", "lower,digits", "--symbols", "-_")
    assert result.code == 2
    assert result.out == ""


# --- class requirement -----------------------------------------------------------------


def test_every_enabled_class_is_represented(cli: Cli) -> None:
    for password in sample(cli):
        characters = set(password)
        assert characters & LOWER
        assert characters & UPPER
        assert characters & DIGITS
        assert characters & SYMBOLS


def test_length_below_class_count_is_a_usage_error(cli: Cli) -> None:
    result = cli("password", "--length", "3")
    assert result.code == 2
    assert result.out == ""
    assert "cannot satisfy the class requirement" in result.err


def test_length_equal_to_class_count_is_accepted(cli: Cli) -> None:
    result = cli("password", "--length", "4")
    assert result.code == 0
    characters = set(result.lines[0])
    assert all(characters & group for group in (LOWER, UPPER, DIGITS, SYMBOLS))


def test_requirement_can_be_disabled(cli: Cli) -> None:
    result = cli("password", "--length", "3", "--no-require-each")
    assert result.code == 0
    assert len(result.lines[0]) == 3


class ScriptedRandom(secrets.SystemRandom):
    """A SystemRandom whose ``choice`` replays a fixed script, to drive rejection paths."""

    def __init__(self, picks: str) -> None:
        super().__init__()
        self.picks = list(picks)

    def choice(self, seq: Any) -> Any:
        return self.picks.pop(0)


def test_non_compliant_draw_is_discarded_whole() -> None:
    rng = ScriptedRandom("aaa" + "b0a")
    password = sr.generate_password(rng, ("ab", "01"), length=3, require_each=True)
    assert password == "b0a"
    assert rng.picks == []


def test_compliant_first_draw_is_returned_unchanged() -> None:
    rng = ScriptedRandom("a0b" + "bbb")
    assert sr.generate_password(rng, ("ab", "01"), length=3, require_each=True) == "a0b"
    assert rng.picks == list("bbb")


def test_without_requirement_the_first_draw_is_returned() -> None:
    rng = ScriptedRandom("aaa")
    assert sr.generate_password(rng, ("ab", "01"), length=3, require_each=False) == "aaa"


# --- exclusions ------------------------------------------------------------------------


def test_ambiguous_characters_can_be_excluded(cli: Cli) -> None:
    passwords = sample(cli, "--exclude-ambiguous")
    assert not set("".join(passwords)) & set("0Oo1lI|")


@pytest.mark.parametrize("form", [["--exclude", "-_abc"], ["--exclude=-_abc"]])
def test_excluded_characters_never_appear(cli: Cli, form: list[str]) -> None:
    passwords = sample(cli, *form, total=200)
    assert not set("".join(passwords)) & set("-_abc")


def test_exclusion_that_empties_a_class_is_a_usage_error(cli: Cli) -> None:
    result = cli("password", "--classes", "lower,digits", "--exclude", "0123456789")
    assert result.code == 2
    assert result.out == ""
    assert "digits" in result.err


def test_alphabet_of_one_character_is_a_usage_error(cli: Cli) -> None:
    result = cli("password", "--classes", "digits", "--exclude", "123456789")
    assert result.code == 2
    assert result.out == ""


# --- entropy ---------------------------------------------------------------------------


def brute_force_count(classes: Sequence[str], length: int) -> int:
    alphabet = "".join(classes)
    return sum(
        all(set(candidate) & set(group) for group in classes)
        for candidate in itertools.product(alphabet, repeat=length)
    )


@pytest.mark.parametrize(
    ("classes", "length"),
    [
        (("ab", "01"), 2),
        (("ab", "01"), 5),
        (("abc", "0", "-_"), 3),
        (("abc", "0", "-_"), 6),
        (("ab", "AB", "01", "-"), 4),
        (("ab", "AB", "01", "-"), 6),
        (("abcdef",), 3),
    ],
)
def test_count_matches_brute_force_enumeration(classes: tuple[str, ...], length: int) -> None:
    sizes = [len(group) for group in classes]
    assert sr.count_passwords(sizes, length, require_each=True) == brute_force_count(
        classes, length
    )


def test_count_without_requirement_is_alphabet_to_the_length() -> None:
    assert sr.count_passwords([26, 26, 10, 15], 24, require_each=False) == 77**24


def test_default_entropy_is_about_150_bits_without_warning(cli: Cli) -> None:
    result = cli("password")
    assert 150.0 <= metadata(result.err)["entropy_bits"] <= 150.5
    assert "warning" not in result.err


def test_entropy_without_requirement_is_length_times_log2_alphabet(cli: Cli) -> None:
    result = cli("password", "--no-require-each")
    assert metadata(result.err)["entropy_bits"] == round(24 * math.log2(77), 1)


def test_low_entropy_request_warns_and_still_succeeds(cli: Cli) -> None:
    result = cli("password", "--classes", "digits", "--length", "6")
    assert result.code == 0
    assert metadata(result.err)["entropy_bits"] == 19.9
    assert "warning" in result.err
    assert "19.9 bits, below 128" in result.err


@pytest.mark.parametrize(("length", "warns"), [("21", True), ("22", False)])
def test_warning_threshold_is_128_bits(cli: Cli, length: str, warns: bool) -> None:
    # 62 characters: 21 give 125.0 bits, 22 give 131.0 bits.
    result = cli(
        "password", "--classes", "lower,upper,digits", "--no-require-each", "--length", length
    )
    assert ("warning" in result.err) is warns


# --- count -----------------------------------------------------------------------------


def test_count_yields_independent_passwords(cli: Cli) -> None:
    result = cli("password", "--count", "5")
    assert len(result.lines) == 5
    assert all(len(line) == 24 for line in result.lines)
    assert len(set(result.lines)) == 5
    assert metadata(result.err)["count"] == 5


@pytest.mark.parametrize("count", ["0", "101", "x"])
def test_count_out_of_range_is_a_usage_error(cli: Cli, count: str) -> None:
    result = cli("password", "--count", count)
    assert result.code == 2
    assert result.out == ""
