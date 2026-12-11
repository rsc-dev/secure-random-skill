#!/usr/bin/env -S python3 -I -S
# SPDX-License-Identifier: MIT
"""Generate random bytes, passwords and integers from the OS CSPRNG.

Run as ``python3 -I -S secure_random.py <bytes|password|int> ...``: isolated mode and no
``site`` import keep the environment, the working directory and site-packages start-up
hooks from changing what gets loaded.

All randomness comes from ``secrets.SystemRandom`` (the kernel CSPRNG). There is no seed,
no generator state and no fallback source: on any failure the program exits non-zero and
prints no value.

Exit status: 0 success, 2 invalid usage, 1 runtime failure.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import math
import os
import re
import secrets
import sys
from collections.abc import Sequence
from typing import NamedTuple, NoReturn, TextIO, Union

PROG = "secure_random.py"
MIN_PYTHON = (3, 9)

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2

MAX_BYTES = 1_048_576
MAX_STDOUT_BYTES = 4_096
ENCODINGS = ("hex", "base64", "base64url", "raw")

LOWER = "abcdefghijklmnopqrstuvwxyz"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
# No whitespace, quotes, backtick, backslash or dollar sign: safe inside shell quotes,
# YAML and JSON.
DEFAULT_SYMBOLS = "!@#%^&*-_=+.:?~"
AMBIGUOUS = "0Oo1lI|"
CLASS_NAMES = ("lower", "upper", "digits", "symbols")
DEFAULT_PASSWORD_LENGTH = 24
MAX_PASSWORD_LENGTH = 1_024
MAX_PASSWORD_COUNT = 100
LOW_ENTROPY_BITS = 128

INT_LIMIT = 2**4096
MAX_INT_COUNT = 10_000

# Options that consume the next argument; see normalize_argv.
VALUE_OPTIONS = frozenset(
    {
        "--classes",
        "--count",
        "--encoding",
        "--exclude",
        "--length",
        "--max",
        "--min",
        "--out",
        "--symbols",
    }
)

_INTEGER = re.compile(r"-?[0-9]+")
_MAX_INTEGER_TEXT = 1_300  # enough for ±2^4096, which has 1,234 digits


class UsageError(Exception):
    """Invalid arguments. Exit status 2."""


class RuntimeFailure(Exception):
    """Entropy, filesystem, interpreter or platform failure. Exit status 1."""


class BytesRequest(NamedTuple):
    length: int
    encoding: str


class PasswordRequest(NamedTuple):
    classes: tuple[str, ...]  # one string of characters per enabled class, disjoint
    length: int
    require_each: bool
    quantity: int


class IntRequest(NamedTuple):
    low: int
    high: int
    quantity: int
    unique: bool


Request = Union[BytesRequest, PasswordRequest, IntRequest]


class Output(NamedTuple):
    """Generated values, each as the exact bytes to deliver."""

    kind: str
    values: Sequence[bytes]
    entropy_bits: float  # per value


# --- argument handling -------------------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    """ArgumentParser that reports errors by raising instead of exiting."""

    def error(self, message: str) -> NoReturn:
        raise UsageError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog=PROG,
        allow_abbrev=False,
        description="Generate random values from the OS CSPRNG.",
        epilog="Exit status: 0 success, 2 invalid usage, 1 runtime failure.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="{bytes,password,int}")
    out_help = "write the value to a new owner-only file and print no value"

    bytes_parser = commands.add_parser(
        "bytes", allow_abbrev=False, help="random bytes (keys, tokens, salts, nonces)"
    )
    bytes_parser.add_argument("length", help=f"number of bytes, 1 to {MAX_BYTES}")
    bytes_parser.add_argument(
        "--encoding", choices=ENCODINGS, default="hex", help="default: hex; raw requires --out"
    )
    bytes_parser.add_argument("--out", metavar="PATH", help=out_help)

    password_parser = commands.add_parser(
        "password", allow_abbrev=False, help="password from character classes"
    )
    password_parser.add_argument(
        "--length",
        default=str(DEFAULT_PASSWORD_LENGTH),
        help=f"characters, 1 to {MAX_PASSWORD_LENGTH} (default {DEFAULT_PASSWORD_LENGTH})",
    )
    password_parser.add_argument(
        "--classes",
        default=",".join(CLASS_NAMES),
        metavar="LIST",
        help=f"comma-separated subset of {','.join(CLASS_NAMES)} (default: all)",
    )
    password_parser.add_argument(
        "--symbols",
        metavar="SET",
        # argparse applies %-formatting to help text, so a literal % must be doubled.
        help=f"replace the symbol set (default {DEFAULT_SYMBOLS.replace('%', '%%')})",
    )
    password_parser.add_argument(
        "--exclude", metavar="CHARS", default="", help="characters never to use"
    )
    password_parser.add_argument(
        "--exclude-ambiguous", action="store_true", help=f"exclude {AMBIGUOUS}"
    )
    password_parser.add_argument(
        "--no-require-each",
        action="store_true",
        help="do not require a character from every enabled class",
    )
    password_parser.add_argument(
        "--count", default="1", help=f"number of passwords, 1 to {MAX_PASSWORD_COUNT}"
    )
    password_parser.add_argument("--out", metavar="PATH", help=out_help)

    int_parser = commands.add_parser(
        "int", allow_abbrev=False, help="uniform integers in an inclusive range"
    )
    int_parser.add_argument("--min", required=True, help="lowest value (inclusive)")
    int_parser.add_argument("--max", required=True, help="highest value (inclusive)")
    int_parser.add_argument(
        "--count", default="1", help=f"number of integers, 1 to {MAX_INT_COUNT}"
    )
    int_parser.add_argument(
        "--unique", action="store_true", help="draw without replacement (a permutation if full)"
    )
    return parser


def normalize_argv(argv: Sequence[str]) -> list[str]:
    """Join each value-taking option with its value, so a value may begin with ``-``."""
    joined: list[str] = []
    position = 0
    while position < len(argv):
        token = argv[position]
        if token in VALUE_OPTIONS and position + 1 < len(argv):
            joined.append(f"{token}={argv[position + 1]}")
            position += 2
        else:
            joined.append(token)
            position += 1
    return joined


def parse_int(text: str, name: str, low: int, high: int, bounds: str | None = None) -> int:
    """Parse a base-10 ASCII integer and check it lies in ``low``..``high``."""
    shown = text if len(text) <= 40 else text[:40] + "..."
    if not _INTEGER.fullmatch(text):
        raise UsageError(f"{name} must be an integer, got {shown!r}")
    allowed = bounds or f"between {low} and {high}"
    if len(text) > _MAX_INTEGER_TEXT:
        raise UsageError(f"{name} must be {allowed}, got {shown}")
    value = int(text)
    if not low <= value <= high:
        raise UsageError(f"{name} must be {allowed}, got {shown}")
    return value


def bytes_request(args: argparse.Namespace) -> BytesRequest:
    length = parse_int(args.length, "length", 1, MAX_BYTES)
    encoding: str = args.encoding
    to_file = args.out is not None
    if encoding == "raw" and not to_file:
        raise UsageError("--encoding raw requires --out; raw bytes are never written to stdout")
    if length > MAX_STDOUT_BYTES and not to_file:
        raise UsageError(f"--out is required above {MAX_STDOUT_BYTES} bytes")
    return BytesRequest(length, encoding)


def parse_class_names(text: str) -> tuple[str, ...]:
    names = text.split(",")
    if any(name not in CLASS_NAMES for name in names):
        raise UsageError(
            f"--classes takes a comma-separated subset of {','.join(CLASS_NAMES)}, got {text!r}"
        )
    return tuple(name for name in CLASS_NAMES if name in names)


def parse_symbols(text: str) -> str:
    # Printable ASCII, not alphanumeric: keeps the symbol class disjoint from the others,
    # which the entropy calculation relies on.
    if not text or any(not 33 <= ord(char) <= 126 or char.isalnum() for char in text):
        raise UsageError(
            "--symbols takes printable ASCII characters that are not letters, digits or spaces"
        )
    return text


def build_classes(names: Sequence[str], symbols: str, excluded: str) -> tuple[str, ...]:
    """Return the characters of each enabled class after exclusions; never an empty class."""
    catalogue = {"lower": LOWER, "upper": UPPER, "digits": DIGITS, "symbols": symbols}
    classes: list[str] = []
    for name in names:
        members = "".join(sorted(set(catalogue[name]) - set(excluded)))
        if not members:
            raise UsageError(f"exclusions leave the {name} class empty")
        classes.append(members)
    if sum(len(members) for members in classes) < 2:
        raise UsageError("exclusions leave fewer than two characters to choose from")
    return tuple(classes)


def password_request(args: argparse.Namespace) -> PasswordRequest:
    names = parse_class_names(args.classes)
    if args.symbols is not None and "symbols" not in names:
        raise UsageError("--symbols has no effect unless the symbols class is enabled")
    symbols = DEFAULT_SYMBOLS if args.symbols is None else parse_symbols(args.symbols)
    excluded: str = args.exclude + (AMBIGUOUS if args.exclude_ambiguous else "")
    classes = build_classes(names, symbols, excluded)
    length = parse_int(args.length, "--length", 1, MAX_PASSWORD_LENGTH)
    count = parse_int(args.count, "--count", 1, MAX_PASSWORD_COUNT)
    require_each = not args.no_require_each
    if require_each and length < len(classes):
        raise UsageError(
            f"--length {length} cannot satisfy the class requirement: {len(classes)} classes "
            "are enabled (use a longer length or --no-require-each)"
        )
    if args.out is not None and count > 1:
        raise UsageError("--out takes a single value and cannot be combined with --count above 1")
    return PasswordRequest(classes, length, require_each, count)


def int_request(args: argparse.Namespace) -> IntRequest:
    low = parse_int(args.min, "--min", -INT_LIMIT, INT_LIMIT, "within ±2^4096")
    high = parse_int(args.max, "--max", -INT_LIMIT, INT_LIMIT, "within ±2^4096")
    if low > high:
        raise UsageError("--min must not be greater than --max")
    count = parse_int(args.count, "--count", 1, MAX_INT_COUNT)
    unique: bool = args.unique
    size = high - low + 1
    if unique and count > size:
        raise UsageError(
            f"--unique cannot draw {count} distinct values: the range holds only {size} values"
        )
    return IntRequest(low, high, count, unique)


def parse_request(args: argparse.Namespace) -> Request:
    if args.command == "bytes":
        return bytes_request(args)
    if args.command == "password":
        return password_request(args)
    return int_request(args)


# --- generation --------------------------------------------------------------------------


def encode_bytes(data: bytes, encoding: str) -> bytes:
    if encoding == "hex":
        return data.hex().encode("ascii")
    if encoding == "base64":
        return base64.b64encode(data)
    if encoding == "base64url":
        return base64.urlsafe_b64encode(data).rstrip(b"=")
    return data


def generate_password(
    rng: secrets.SystemRandom, classes: Sequence[str], length: int, require_each: bool
) -> str:
    """Draw one password uniformly from all those the arguments allow.

    With ``require_each``, whole candidates are redrawn until one contains a character of
    every class. Rejecting whole candidates keeps the result uniform over the compliant
    passwords; patching a candidate up would not.
    """
    alphabet = "".join(classes)
    while True:
        candidate = "".join(rng.choice(alphabet) for _ in range(length))
        if not require_each or all(any(char in group for char in candidate) for group in classes):
            return candidate


def count_passwords(class_sizes: Sequence[int], length: int, require_each: bool) -> int:
    """Number of distinct passwords, by inclusion-exclusion over the classes left out."""
    total = sum(class_sizes)
    if not require_each:
        return int(total**length)
    count = 0
    for mask in range(1 << len(class_sizes)):
        omitted = [size for index, size in enumerate(class_sizes) if mask >> index & 1]
        sign = -1 if len(omitted) % 2 else 1
        count += sign * (total - sum(omitted)) ** length
    return count


def draw_integers(
    rng: secrets.SystemRandom, low: int, high: int, count: int, unique: bool
) -> list[int]:
    """Draw ``count`` integers uniformly from ``low``..``high`` inclusive.

    With ``unique``, a value already drawn is redrawn, so each result is uniform over the
    values not yet taken: an ordered sample without replacement, and a uniform permutation
    when ``count`` equals the size of the range. The range is never materialised.
    """
    size = high - low + 1
    if not unique:
        return [low + rng.randrange(size) for _ in range(count)]
    taken: set[int] = set()
    drawn: list[int] = []
    while len(drawn) < count:
        value = low + rng.randrange(size)
        if value not in taken:
            taken.add(value)
            drawn.append(value)
    return drawn


def integer_entropy_bits(size: int, count: int, unique: bool) -> float:
    if not unique:
        return math.log2(size)
    return sum(math.log2(size - taken) for taken in range(count)) / count


def fulfil(rng: secrets.SystemRandom, request: Request) -> Output:
    """Generate what ``request`` asks for. The only function that consumes randomness."""
    if isinstance(request, BytesRequest):
        data = rng.randbytes(request.length)
        return Output("bytes", [encode_bytes(data, request.encoding)], 8.0 * request.length)
    if isinstance(request, PasswordRequest):
        passwords = [
            generate_password(rng, request.classes, request.length, request.require_each)
            for _ in range(request.quantity)
        ]
        sizes = [len(group) for group in request.classes]
        bits = math.log2(count_passwords(sizes, request.length, request.require_each))
        return Output("password", [password.encode("ascii") for password in passwords], bits)
    integers = draw_integers(rng, request.low, request.high, request.quantity, request.unique)
    bits = integer_entropy_bits(request.high - request.low + 1, request.quantity, request.unique)
    return Output("int", [str(integer).encode("ascii") for integer in integers], bits)


# --- output ------------------------------------------------------------------------------


def metadata_line(output: Output, out_path: str | None = None) -> str:
    """One JSON object describing the result. It never contains a generated value."""
    record: dict[str, object] = {
        "kind": output.kind,
        "count": len(output.values),
        "entropy_bits": round(output.entropy_bits, 1),
    }
    if out_path is not None:
        record["out"] = out_path
        record["bytes_written"] = len(output.values[0])
    return json.dumps(record)


def warnings_for(output: Output) -> list[str]:
    if output.kind == "password" and output.entropy_bits < LOW_ENTROPY_BITS:
        return [
            f"password entropy is {output.entropy_bits:.1f} bits, below {LOW_ENTROPY_BITS}: "
            "use it only where the destination limits guessing or caps the length"
        ]
    return []


def discard(stream: TextIO) -> None:
    """Point a broken stream at the null device so interpreter shutdown does not retry the flush."""
    os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())


def write_stdout(text: str) -> None:
    # A standard stream is None when the process starts with its descriptor closed.
    stream: TextIO | None = sys.stdout
    if stream is None:
        raise RuntimeFailure("cannot write to stdout: it is closed")
    try:
        stream.write(text)
        stream.flush()
    except OSError as error:
        discard(stream)
        raise RuntimeFailure(f"cannot write to stdout: {error.strerror}") from error


def write_stderr(line: str) -> None:
    """Write a metadata or diagnostic line if stderr is usable; otherwise drop it.

    It must never be rerouted: ``print(line, file=sys.stderr)`` falls back to stdout when
    stderr is None, which would put the line after the value.
    """
    stream: TextIO | None = sys.stderr
    if stream is None:
        return
    try:
        stream.write(line + "\n")
        stream.flush()
    except OSError:
        discard(stream)


def write_secret_file(path: str, data: bytes) -> None:
    """Create ``path`` exclusively with mode 0600 and write ``data``; never overwrite."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags, 0o600)
    except OSError as error:
        raise RuntimeFailure(f"cannot create {path!r}: {error.strerror}") from error
    try:
        try:
            remaining = memoryview(data)
            while remaining:
                remaining = remaining[os.write(descriptor, remaining) :]
        finally:
            os.close(descriptor)
    except OSError as error:
        with contextlib.suppress(OSError):
            os.unlink(path)
        raise RuntimeFailure(f"cannot write {path!r}: {error.strerror}; file removed") from error


# --- entry point -------------------------------------------------------------------------


def python_too_old(version: Sequence[object]) -> bool:
    return tuple(version[:2]) < MIN_PYTHON


def run(argv: Sequence[str]) -> None:
    if python_too_old(sys.version_info):
        raise RuntimeFailure("Python 3.9 or newer is required")

    # Everything that can be rejected is rejected before any randomness is drawn.
    args = build_parser().parse_args(normalize_argv(argv))
    request = parse_request(args)
    out_path: str | None = getattr(args, "out", None)
    if out_path is not None and os.name != "posix":
        raise RuntimeFailure(
            "--out requires a POSIX system: owner-only permissions cannot be enforced here"
        )

    rng = secrets.SystemRandom()
    try:
        output = fulfil(rng, request)
    except (OSError, NotImplementedError) as error:
        raise RuntimeFailure(f"OS entropy source failed: {error}") from error

    if out_path is None:
        write_stdout("".join(value.decode("ascii") + "\n" for value in output.values))
        write_stderr(metadata_line(output))
    else:
        write_secret_file(out_path, output.values[0])
        try:
            write_stdout(metadata_line(output, out_path) + "\n")
        except RuntimeFailure as error:
            # A failed run leaves no value behind, and the caller was never told of this one.
            with contextlib.suppress(OSError):
                os.unlink(out_path)
            raise RuntimeFailure(f"{error}; {out_path!r} removed") from error
    for warning in warnings_for(output):
        write_stderr(f"{PROG}: warning: {warning}")


def main(argv: Sequence[str] | None = None) -> int:
    try:
        run(sys.argv[1:] if argv is None else argv)
    except UsageError as error:
        write_stderr(f"{PROG}: error: {error}")
        return EXIT_USAGE
    except RuntimeFailure as error:
        write_stderr(f"{PROG}: error: {error}")
        return EXIT_FAILURE
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
