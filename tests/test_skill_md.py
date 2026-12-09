"""SKILL.md: frontmatter, required guidance, and every documented command actually runs."""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest
from conftest import SKILL_DIR

SKILL_MD = SKILL_DIR / "SKILL.md"
INVOCATION = 'python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py"'
MAX_BODY_WORDS = 600

# Phrases that anchor each rule the agent-skill spec requires. A rule cannot be dropped
# from SKILL.md without one of these disappearing.
REQUIRED_ANCHORS = {
    "never fabricate": "Never type a random-looking value yourself",
    "non-cryptographic sources": "$RANDOM",
    "placeholders": "placeholder",
    "display notice": "session transcript",
    "ignore check": "git check-ignore",
    "unmodified": "exactly as generated",
    "one purpose": "one purpose",
    "no copies": "commit messages",
    "fail closed": "give no value",
    "language CSPRNG": "crypto.randomBytes",
    "minimum strength": "128 bits",
}


def skill_text() -> str:
    return SKILL_MD.read_text() if SKILL_MD.exists() else ""


def frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        return {}
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def body(text: str) -> str:
    return re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.DOTALL)


def generator_commands(text: str) -> list[str]:
    """Every line inside a fenced bash block that invokes the generator."""
    commands: list[str] = []
    for block in re.findall(r"```bash\n(.*?)```", text, re.DOTALL):
        commands += [line.strip() for line in block.splitlines() if "secure_random.py" in line]
    return commands


COMMANDS = generator_commands(skill_text())


def test_frontmatter_names_the_skill() -> None:
    assert frontmatter(skill_text())["name"] == "secure-random"


def test_description_states_triggering_conditions() -> None:
    description = frontmatter(skill_text())["description"]
    assert description.startswith("Use when")
    assert len(description) <= 1024
    assert "<" not in description and ">" not in description


@pytest.mark.parametrize(
    "keyword",
    [
        "password",
        "API key",
        "token",
        "secret",
        "salt",
        "nonce",
        "key",
        "PIN",
        "random number",
        "pick",
        "shuffle",
    ],
)
def test_description_covers_trigger(keyword: str) -> None:
    assert keyword.lower() in frontmatter(skill_text())["description"].lower()


def test_invocation_form_is_documented() -> None:
    assert INVOCATION in skill_text()


@pytest.mark.parametrize("subcommand", ["bytes", "password", "int"])
def test_each_subcommand_has_an_example(subcommand: str) -> None:
    assert any(f"{INVOCATION} {subcommand}" in command for command in COMMANDS)


def test_a_redirect_pattern_a_pipe_pattern_and_an_out_pattern_are_shown() -> None:
    assert any(">>" in command for command in COMMANDS)
    assert any("|" in command for command in COMMANDS)
    assert any("--out" in command for command in COMMANDS)


def test_sizing_guidance_is_given() -> None:
    text = skill_text()
    assert "128 bits" in text
    assert any(f"{INVOCATION} bytes 32" in command for command in COMMANDS)
    assert any(f"{INVOCATION} bytes 16" in command for command in COMMANDS)


@pytest.mark.parametrize("rule", sorted(REQUIRED_ANCHORS))
def test_required_rule_is_stated(rule: str) -> None:
    assert REQUIRED_ANCHORS[rule] in skill_text()


def test_body_stays_concise() -> None:
    assert 0 < len(body(skill_text()).split()) <= MAX_BODY_WORDS


def test_documented_commands_exist() -> None:
    assert len(COMMANDS) >= 6


@pytest.mark.parametrize("command", COMMANDS)
def test_documented_command_runs(command: str, tmp_path: Path) -> None:
    work = tmp_path / "work"
    home = tmp_path / "home"
    stubs = tmp_path / "stubs"
    for directory in (work, home, stubs):
        directory.mkdir()
    # Stand-in for CLIs that read a secret from stdin: record what arrives, send nothing out.
    received = tmp_path / "received"
    stub = stubs / "gh"
    stub.write_text(f'#!/bin/sh\ncat > "{received}"\n')
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)

    assert "${CLAUDE_SKILL_DIR}" in command
    done = subprocess.run(
        ["sh", "-c", command.replace("${CLAUDE_SKILL_DIR}", str(SKILL_DIR))],
        capture_output=True,
        text=True,
        cwd=work,
        env={**os.environ, "HOME": str(home), "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}"},
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    if "| gh " in command:
        assert re.fullmatch(r"[0-9a-f]{64}\n", received.read_text())


def test_skill_dir_variable_appears_only_inside_commands() -> None:
    # Claude Code expands the variable everywhere in the body, so prose that names it
    # would turn into a sentence about a literal path.
    prose = re.sub(r"```bash\n.*?```", "", skill_text(), flags=re.DOTALL)
    assert "${CLAUDE_SKILL_DIR}" not in prose
    assert "placeholder, replace" in prose


def test_entropy_figure_is_described_as_per_value() -> None:
    assert "`entropy_bits` per value" in skill_text()
