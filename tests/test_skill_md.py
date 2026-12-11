"""SKILL.md: frontmatter, required guidance, and every documented command actually runs."""

from __future__ import annotations

import os
import re
import secrets
import stat
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest
from conftest import SKILL_DIR

SKILL_MD = SKILL_DIR / "SKILL.md"
INVOCATION = 'python3 -I -S "${CLAUDE_SKILL_DIR}/scripts/secure_random.py"'
MAX_BODY_WORDS = 725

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
    "program-code rule is scoped": "security-relevant randomness",
    "minimum strength": "128 bits",
    "capture before delivering": "delivers an empty secret",
    "no display of secret files": "Never display a file that holds secrets",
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


def inline_command(prefix: str) -> str:
    """The one inline-code command in SKILL.md that starts with ``prefix``."""
    found: list[str] = re.findall(rf"`({re.escape(prefix)}[^`]*)`", skill_text())
    assert len(found) == 1, found
    return found[0]


COMMANDS = generator_commands(skill_text())
# Commands that hand the value to something else: a config file or another program.
DELIVERY = [command for command in COMMANDS if ">>" in command or "|" in command]


@dataclass(frozen=True)
class Sandbox:
    work: Path
    home: Path
    received: Path  # what the stand-in stdin CLI was given; absent if it never ran
    env: dict[str, str]


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    work, home, stubs = tmp_path / "work", tmp_path / "home", tmp_path / "stubs"
    for directory in (work, home, stubs):
        directory.mkdir()
    # Stand-in for CLIs that read a secret from stdin: record what arrives, send nothing out.
    received = tmp_path / "received"
    stub = stubs / "gh"
    stub.write_text(f'#!/bin/sh\ncat > "{received}"\n')
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    env = {name: value for name, value in os.environ.items() if name != "CLAUDE_SKILL_DIR"}
    env.update(HOME=str(home), PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}")
    return Sandbox(work, home, received, env)


@pytest.fixture
def failing_skill_dir(tmp_path: Path) -> Path:
    """A skill directory whose generator always exits 1 and prints nothing."""
    scripts = tmp_path / "failing-skill" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "secure_random.py").write_text("import sys\n\nsys.exit(1)\n")
    return scripts.parent


def run_documented(
    command: str, sandbox: Sandbox, skill_dir: Path | None = SKILL_DIR
) -> subprocess.CompletedProcess[str]:
    """Run a documented command under umask 022; ``skill_dir=None`` leaves the placeholder in."""
    if skill_dir is not None:
        command = command.replace("${CLAUDE_SKILL_DIR}", str(skill_dir))
    return subprocess.run(
        ["sh", "-c", f"umask 022; {command}"],
        capture_output=True,
        text=True,
        cwd=sandbox.work,
        env=sandbox.env,
        timeout=60,
    )


def test_frontmatter_names_the_skill() -> None:
    assert frontmatter(skill_text())["name"] == "secure-random"


def test_frontmatter_is_accepted_by_standard_skill_tooling() -> None:
    # The checks skill packagers and uploaders apply: a fixed set of top-level keys and
    # values that a YAML parser reads as the plain strings they look like.
    match = re.match(r"---\n(.*?)\n---\n", skill_text(), re.DOTALL)
    assert match is not None
    top_level = [line for line in match.group(1).splitlines() if not line.startswith(" ")]
    keys = [line.partition(":")[0] for line in top_level]
    assert len(keys) == len(set(keys))
    assert set(keys) <= {
        "name",
        "description",
        "license",
        "allowed-tools",
        "metadata",
        "compatibility",
    }
    for line in top_level:
        value = line.partition(":")[2].strip()
        assert ": " not in value and " #" not in value, line
        assert not value.startswith(("'", '"', "[", "{", "|", ">", "*", "&", "!", "%", "@", "`"))
    assert len(frontmatter(skill_text())["compatibility"]) <= 500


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
        "UUID",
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
def test_documented_command_runs(command: str, sandbox: Sandbox) -> None:
    assert "${CLAUDE_SKILL_DIR}" in command
    done = run_documented(command, sandbox)
    assert done.returncode == 0, done.stderr


def test_a_file_pattern_and_a_stdin_pattern_are_among_the_delivery_commands() -> None:
    assert sum(">>" in command for command in DELIVERY) == 1
    assert sum("|" in command for command in DELIVERY) == 1


@pytest.mark.parametrize("command", DELIVERY)
def test_delivery_command_delivers_nothing_when_the_generator_fails(
    command: str, sandbox: Sandbox, failing_skill_dir: Path
) -> None:
    done = run_documented(command, sandbox, failing_skill_dir)
    assert done.returncode != 0
    assert not (sandbox.work / ".env").exists()
    assert not sandbox.received.exists()


@pytest.mark.parametrize("command", DELIVERY)
def test_delivery_command_delivers_nothing_when_the_placeholder_is_left_in(
    command: str, sandbox: Sandbox
) -> None:
    done = run_documented(command, sandbox, skill_dir=None)
    assert done.returncode != 0
    assert not (sandbox.work / ".env").exists()
    assert not sandbox.received.exists()


def env_command() -> str:
    (command,) = [command for command in DELIVERY if ">>" in command]
    return command


def test_env_pattern_creates_an_owner_only_file_with_one_well_formed_line(
    sandbox: Sandbox,
) -> None:
    assert run_documented(env_command(), sandbox).returncode == 0
    env_file = sandbox.work / ".env"
    assert re.fullmatch(r"SECRET_KEY=[0-9a-f]{64}\n", env_file.read_text())
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600


def test_env_pattern_appends_to_an_existing_file_and_keeps_its_mode(sandbox: Sandbox) -> None:
    env_file = sandbox.work / ".env"
    env_file.write_text("DEBUG=false\n")
    env_file.chmod(0o640)
    assert run_documented(env_command(), sandbox).returncode == 0
    assert re.fullmatch(r"DEBUG=false\nSECRET_KEY=[0-9a-f]{64}\n", env_file.read_text())
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o640


@pytest.mark.parametrize(
    ("existing", "expected"),
    [
        ("DEBUG=false", r"DEBUG=false\nSECRET_KEY=[0-9a-f]{64}\n"),
        ("DEBUG=false\n\n", r"DEBUG=false\n\nSECRET_KEY=[0-9a-f]{64}\n"),
        ("", r"SECRET_KEY=[0-9a-f]{64}\n"),
    ],
    ids=["no final newline", "blank last line", "empty file"],
)
def test_env_pattern_puts_the_assignment_on_a_line_of_its_own(
    existing: str, expected: str, sandbox: Sandbox
) -> None:
    # Appended straight after an unterminated last line, the key would become part of
    # that line's value and SECRET_KEY would stay undefined.
    env_file = sandbox.work / ".env"
    env_file.write_text(existing)
    assert run_documented(env_command(), sandbox).returncode == 0
    assert re.fullmatch(expected, env_file.read_text())


def test_pipe_pattern_passes_the_value_without_a_newline(sandbox: Sandbox) -> None:
    (command,) = [command for command in DELIVERY if "|" in command]
    assert run_documented(command, sandbox).returncode == 0
    assert re.fullmatch(r"[0-9a-f]{64}", sandbox.received.read_text())


def run_in(directory: Path, command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", "-c", command], capture_output=True, text=True, cwd=directory, timeout=60
    )


def test_documented_check_accepts_a_real_key_and_rejects_an_empty_one(tmp_path: Path) -> None:
    check = inline_command("grep -cE")
    env_file = tmp_path / ".env"

    env_file.write_text(f"SECRET_KEY={secrets.token_hex(32)}\n")
    accepted = run_in(tmp_path, check)
    assert (accepted.returncode, accepted.stdout.strip()) == (0, "1")

    env_file.write_text("SECRET_KEY=\n")
    rejected = run_in(tmp_path, check)
    assert (rejected.returncode, rejected.stdout.strip()) == (1, "0")


def test_documented_listing_shows_names_and_no_values(tmp_path: Path) -> None:
    listing = inline_command("sed -nE")
    value = secrets.token_hex(16)
    lines = [f"# rotate {value} soon", "DEBUG=false", f"export API_KEY={value}", value]
    (tmp_path / ".env").write_text("\n".join(lines) + "\n")
    done = run_in(tmp_path, listing)
    # Bare names: a trailing "=" reads as an empty assignment.
    assert done.stdout.splitlines() == ["DEBUG", "API_KEY"]


def test_documented_uuid_command_prints_a_version_4_uuid(tmp_path: Path) -> None:
    done = run_in(tmp_path, inline_command("python3 -I -S -c"))
    assert done.returncode == 0, done.stderr
    assert uuid.UUID(done.stdout.strip()).version == 4


def test_skill_dir_variable_appears_only_inside_commands() -> None:
    # Claude Code expands the variable everywhere in the body, so prose that names it
    # would turn into a sentence about a literal path.
    prose = re.sub(r"```bash\n.*?```", "", skill_text(), flags=re.DOTALL)
    assert "${CLAUDE_SKILL_DIR}" not in prose
    assert "placeholder, replace" in prose


def test_entropy_figure_is_described_as_per_value() -> None:
    assert "`entropy_bits` per value" in skill_text()
