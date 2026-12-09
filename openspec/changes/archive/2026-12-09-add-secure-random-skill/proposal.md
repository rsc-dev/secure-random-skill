## Why

An LLM cannot produce random data: values a model "makes up" are biased, repeat across sessions, and are predictable to anyone with the same model. Agents are still asked for passwords, keys, tokens and random numbers mid-session. An agent that fabricates one, or improvises a one-liner with a weak source or a modulo bias, produces a secret that only looks strong. Nothing in a session guarantees it will not.

The larger problem is delivery: a secret printed into the session is sent to the model provider and persisted in transcripts and memory tools. Baseline runs for this change bore that out — the agent already reached for a CSPRNG unprompted, but printed the secret in three of the four scenarios that produced one. A generator for agent use has to address delivery, not just generation.

## What Changes

- New agent skill `secure-random` (`skills/secure-random/SKILL.md`) that triggers whenever a session needs a random or unpredictable value and directs the agent to a bundled generator instead of inventing one.
- New single-file, standard-library-only Python CLI (`skills/secure-random/scripts/secure_random.py`) with three subcommands, all drawing exclusively from the OS CSPRNG:
  - `bytes` — N random bytes as hex, base64, base64url, or raw.
  - `password` — character-class passwords with exact entropy reporting.
  - `int` — unbiased integers in an inclusive range, optionally unique (which also yields permutations).
- Two delivery modes: value-only stdout (pipeable straight into a destination) and `--out FILE` (owner-only, never overwrites), both usable without the secret entering the agent's context.
- Agent rules in SKILL.md: never fabricate random values, route secrets instead of displaying them, never post-process or reuse a generated value, fail closed when the generator cannot run.
- Project scaffolding: uv-managed `pyproject.toml` (development tooling only), pytest suite, `README.md` with install and usage.

## Capabilities

### New Capabilities

- `entropy-source`: Invariants shared by every generator — OS CSPRNG only, uniform selection, fail closed, stateless, isolated-interpreter execution.
- `random-bytes`: Generating a fixed number of random bytes and encoding them.
- `random-passwords`: Generating passwords from character classes, with class constraints, exclusions and entropy reporting.
- `random-numbers`: Generating uniform integers in an inclusive range, with or without replacement.
- `secret-output`: How generated values leave the process — stdout contract, file sink semantics, metadata, exit status.
- `agent-skill`: The agent-facing contract in SKILL.md — when the skill triggers and how the agent must handle generated values.

### Modified Capabilities

None. `openspec/specs/` is empty.

## Impact

- **New files only**: `skills/secure-random/`, `tests/`, `pyproject.toml`, `README.md`, `.gitignore`. No existing code is touched.
- **Runtime dependency**: `python3` ≥ 3.9 on the machine running the agent. No third-party packages, no network access.
- **Development dependencies**: pytest, ruff, mypy, managed with uv.
- **Platforms**: Linux and macOS. On non-POSIX systems stdout mode works; `--out` refuses to run.
- **Install**: copy or symlink `skills/secure-random/` into `~/.claude/skills/` (personal) or `.claude/skills/` (per project).
