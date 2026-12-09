# secure-random

An agent skill that gives an AI coding agent a trustworthy source of random values and a way to hand secrets over without printing them. It is a `SKILL.md` plus one standard-library Python script that reads the OS CSPRNG.

## What it does

- **Generates** random bytes, passwords and integers from the OS CSPRNG, without bias.
- **Delivers** secrets without putting them in the conversation: pipe or redirect into the destination, or write a new owner-only file with `--out`.
- **Instructs the agent**: never invent a random value, never edit or reuse a generated one, and give no value if the generator fails.

A value an agent prints is sent to the model provider and stored in the session transcript. Keeping secrets out of that channel is the main thing this skill changes; see [How it was tested](#how-it-was-tested).

## Requirements

- `python3` 3.9 or newer. No third-party packages, no network access.
- Linux or macOS for `--out`. On other systems stdout mode works and `--out` refuses to run.
- An agent that loads `SKILL.md` skills. Written for and tested with Claude Code.

## Install

Personal install, available in every project:

```sh
ln -s "$PWD/skills/secure-random" ~/.claude/skills/secure-random
```

A symlink means the installed skill is whatever this checkout contains. Copy instead if you want it pinned:

```sh
cp -r skills/secure-random ~/.claude/skills/secure-random
```

For one project only, use that project's `.claude/skills/` directory. Claude Code picks up a new skill in a running session; run `/reload-skills` if it does not appear.

To remove it, delete `~/.claude/skills/secure-random`.

### Optional: skip the permission prompt

Claude Code asks before running each generator command. To pre-approve the generator and nothing else, add this line to the frontmatter of the installed `SKILL.md`:

```yaml
allowed-tools: Bash(python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" *)
```

It is off by default because a skill should not grant itself permissions. Claude Code checks each part of a compound command separately, so the rule covers the generator but not whatever its output is piped or redirected into. The line follows the pattern in the Claude Code skills documentation; this project's tests do not exercise it.

## Using it from an agent

Ask for what you need. The skill triggers on requests for passwords, keys, tokens, salts, PINs, random numbers, picks and shuffles.

| You ask | The agent does |
|---|---|
| "Add a SECRET_KEY to .env" | Confirms `.env` is git-ignored, appends the key by redirection, reports the location |
| "Generate a password for the new database user" | Writes it to a new mode-0600 file and gives you the path |
| "Show me a password" | Prints it and notes that it is now in the transcript |
| "Pick a number from 1 to 10", "shuffle these names" | Prints the result |

## Command reference

```sh
python3 -I skills/secure-random/scripts/secure_random.py <bytes|password|int> [options]
```

Run with `-I` (isolated mode): Python then ignores `PYTHONPATH` and similar variables and does not import modules from the working directory.

### `bytes LENGTH`

`LENGTH` random bytes, 1 to 1,048,576.

| Option | Meaning |
|---|---|
| `--encoding hex\|base64\|base64url\|raw` | Default `hex`. `base64url` is unpadded. `raw` requires `--out`. |
| `--out PATH` | Write to a new file instead of stdout. Required above 4,096 bytes. |

### `password`

A password drawn uniformly from the chosen character classes.

| Option | Meaning |
|---|---|
| `--length N` | 1 to 1,024. Default 24. |
| `--classes LIST` | Comma-separated subset of `lower,upper,digits,symbols`. Default: all four. |
| `--symbols SET` | Replace the symbol set. Default ``!@#%^&*-_=+.:?~`` (no quotes, backslash, backtick, `$` or spaces). |
| `--exclude CHARS` | Characters never to use. |
| `--exclude-ambiguous` | Exclude `0Oo1lI\|`. |
| `--no-require-each` | Do not require a character from every enabled class. |
| `--count N` | 1 to 100 passwords, one per line. Not with `--out`. |
| `--out PATH` | Write to a new file instead of stdout. |

Exclusions that would empty a class are an error, not a silently weaker password. Entropy below 80 bits produces a warning and still succeeds, so PINs work.

### `int --min A --max B`

Integers uniform over the inclusive range. Bounds may be negative and up to ±2^4096.

| Option | Meaning |
|---|---|
| `--count N` | 1 to 10,000 integers, one per line. |
| `--unique` | Draw without replacement. With `--count` equal to the range size the output is a random permutation. |

### Output

- **Stdout** carries only the value or values, one per line, so `$(...)`, `|` and `>>` need no parsing.
- **Metadata** is one JSON line with `kind`, `count` and `entropy_bits` (per value). It goes to stderr, or to stdout with `--out`, where it also has `out` and `bytes_written`. It never contains the value.
- **`--out PATH`** creates the file exclusively with mode 0600, writes exactly the value with no trailing newline, and refuses any existing path, including a symlink. On a write error the file is removed.
- **Exit status**: 0 success, 2 invalid usage, 1 runtime failure. On failure nothing is written to stdout.

### Examples

These work in bash and fish:

```sh
alias gen='python3 -I skills/secure-random/scripts/secure_random.py'

gen bytes 32                                   # 256-bit key, hex
gen bytes 32 --encoding base64url              # URL-safe token
gen password --classes lower,upper,digits      # no symbols
gen int --min 1 --max 6 --count 5              # five dice
gen int --min 1 --max 52 --count 52 --unique   # shuffle a deck

printf 'SECRET_KEY=%s\n' "$(gen bytes 32)" >> .env   # straight into a file
gen bytes 32 | gh secret set SIGNING_KEY             # straight into a CLI
gen password --out ~/db-password.txt                 # new 0600 file
```

The script is also executable; its shebang runs `python3 -I`.

## Security properties

- **Source**: every value comes from one `secrets.SystemRandom` instance, which reads the kernel CSPRNG. There is no seed option, no generator state and nothing persisted.
- **Uniformity**: selection uses rejection sampling throughout. A password that must contain every class is redrawn whole until it does, which keeps it uniform over all compliant passwords.
- **Entropy is exact**: the reported figure is log2 of the number of possible outputs, including the effect of the class requirement.
- **Fail closed**: an entropy, file or platform error exits non-zero with no value and no partial file. There is no fallback source.
- **No secret in arguments**: no option carries secret material, so nothing appears in `ps` output or shell history.

"Truly random" here means the OS CSPRNG. That is the right source for keys and passwords; a hardware generator or an online randomness service would add trust without adding security.

## Limits

- **Instructions are not enforcement.** `SKILL.md` tells the agent what to do. Nothing stops an agent that ignores it.
- **A displayed secret is exposed.** If you ask to see a value, it is in the transcript and with the model provider.
- **`--out` protects the final path component only.** Symlinks in parent directories are followed, so write secrets to directories you own.
- **`--out` is POSIX-only.**
- **A symlink install trusts this checkout.** Anything that can modify the checkout changes the installed skill.
- **Not included**: passphrases, UUIDs, floating-point numbers, clipboard or keychain sinks.

## How it was tested

- **Automated tests** cover every CLI requirement in the specs, run both in-process and through a real `python3 -I` subprocess, on Python 3.14 and 3.9.
- **A static policy test** parses the generator and fails if it imports anything outside an allowlist or draws randomness from anything but `secrets`.
- **Statistical tests** catch gross selection errors (a missing endpoint, a skewed choice). They are too coarse to detect a small bias and say nothing about cryptographic strength; that rests on using `secrets` exclusively.
- **Agent scenarios** were run in fresh agent sessions with and without the skill, once per scenario, on one model. Without the skill the agent already used a CSPRNG in all six scenarios and never invented a value, but it printed the secret in three of the four scenarios that produced one. With the skill it routed all of them to a file, and a search of the session transcripts found none of the generated values. In a further scenario where the user asked to see the password, it printed it and said it was now in the transcript. One run per scenario is weak evidence; other models and agents were not tested.

## Development

```sh
uv sync                                         # install pytest, ruff, mypy
uv run pytest                                   # tests
uv run ruff check && uv run ruff format --check # lint and formatting
uv run mypy                                     # types (strict)
uv run --isolated --python 3.9 pytest           # oldest supported interpreter
```

uv is for development only; the skill itself needs nothing but `python3`. The generator must stay a single file that imports only the standard library, because isolated mode keeps its own directory off the import path.

## Layout

```
skills/secure-random/SKILL.md                    agent-facing instructions
skills/secure-random/scripts/secure_random.py    the generator
tests/                                           pytest suite
openspec/                                        specs, design and threat model
```
