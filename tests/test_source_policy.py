"""Static policy: the generator draws randomness only from ``secrets`` / ``SystemRandom``.

The checker relies on one naming convention to stay decidable: the generator object is
always called ``rng`` and is always a ``secrets.SystemRandom``.
"""

from __future__ import annotations

import ast

import pytest
from conftest import SCRIPT

ALLOWED_IMPORTS = frozenset(
    {
        "__future__",
        "argparse",
        "base64",
        "collections.abc",
        "contextlib",
        "json",
        "math",
        "os",
        "re",
        "secrets",
        "sys",
        "typing",
    }
)
# Method names that produce randomness on a ``random.Random``-like object.
GENERATOR_METHODS = frozenset(
    {
        "betavariate",
        "choice",
        "choices",
        "expovariate",
        "gauss",
        "getrandbits",
        "randbelow",
        "randbytes",
        "randint",
        "random",
        "randrange",
        "sample",
        "shuffle",
        "triangular",
        "uniform",
    }
)
# Identifiers that would bypass ``secrets`` or introduce seeding or generator state.
FORBIDDEN_IDENTIFIERS = frozenset(
    {"Random", "getrandom", "getstate", "seed", "setstate", "urandom"}
)
RNG_TYPE = "secrets.SystemRandom"


def policy_violations(source: str) -> list[str]:
    """Return a description of every way ``source`` breaks the randomness policy."""
    tree = ast.parse(source)
    found: list[str] = []
    constructs_system_random = False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [f"import {a.name}" for a in node.names if a.name not in ALLOWED_IMPORTS]
        elif isinstance(node, ast.ImportFrom):
            if node.module not in ALLOWED_IMPORTS:
                found.append(f"from {node.module} import ...")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_IDENTIFIERS:
            found.append(f"forbidden identifier {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_IDENTIFIERS:
            found.append(f"forbidden identifier {node.attr}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            arguments = node.args
            for arg in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]:
                if arg.arg != "rng":
                    continue
                annotation = ast.unparse(arg.annotation) if arg.annotation else None
                if annotation != RNG_TYPE:
                    found.append(f"rng parameter annotated {annotation}, not {RNG_TYPE}")
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            binds_rng = any(isinstance(t, ast.Name) and t.id == "rng" for t in targets)
            value = ast.unparse(node.value) if node.value else None
            if binds_rng and value != f"{RNG_TYPE}()":
                found.append(f"rng bound to {value}, not {RNG_TYPE}()")

        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = ast.unparse(node.func.value)
            if node.func.attr in GENERATOR_METHODS and owner not in {"rng", "secrets"}:
                found.append(f"generator method {owner}.{node.func.attr}() not on rng or secrets")
            if ast.unparse(node.func) == RNG_TYPE:
                constructs_system_random = True
                if node.args or node.keywords:
                    found.append(f"{RNG_TYPE} constructed with arguments")

    if not constructs_system_random:
        found.append(f"no {RNG_TYPE}() is constructed")
    return found


def test_generator_source_meets_randomness_policy() -> None:
    assert policy_violations(SCRIPT.read_text()) == []


GOOD = "import secrets\nrng = secrets.SystemRandom()\n"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import random\n" + GOOD, "import random"),
        ("import time\n" + GOOD, "import time"),
        ("from hashlib import sha256\n" + GOOD, "from hashlib import"),
        ("import os\nx = os.urandom(8)\n" + GOOD, "forbidden identifier urandom"),
        (GOOD + "rng.seed(1)\n", "forbidden identifier seed"),
        (GOOD + "other = rng\nother.choice('ab')\n", "generator method other.choice()"),
        (GOOD + "def pick(rng):\n    return rng.choice('ab')\n", "rng parameter annotated None"),
        ("import secrets\nrng = make()\nsecrets.SystemRandom()\n", "rng bound to make()"),
        ("import secrets\nrng = secrets.SystemRandom(7)\n", "constructed with arguments"),
        ("import secrets\n", "no secrets.SystemRandom() is constructed"),
    ],
)
def test_policy_checker_detects(source: str, expected: str) -> None:
    assert any(expected in violation for violation in policy_violations(source))


def test_policy_checker_accepts_compliant_source() -> None:
    source = (
        GOOD
        + "def pick(rng: secrets.SystemRandom) -> str:\n    return rng.choice('ab')\n"
        + "token = secrets.token_bytes(8)\n"
    )
    assert policy_violations(source) == []
