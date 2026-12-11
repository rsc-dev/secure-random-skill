# secure-random

An agent skill that gives an AI coding agent a trustworthy source of random values and a way to hand secrets over without printing them. It is a `SKILL.md` plus one standard-library Python script that reads the OS CSPRNG.

## What it does

- **Generates** random bytes, passwords and integers from the OS CSPRNG, without bias.
- **Delivers** secrets without putting them in the conversation: a new owner-only file with `--out`, or a capture-then-append or capture-then-pipe command that writes nothing if generation fails.
- **Instructs the agent**: never invent a random value, never edit or reuse a generated one, never display a file that holds secrets, and give no value if the generator fails.

A value an agent prints is sent to the model provider and stored in the session transcript. Keeping secrets out of that channel is the main thing this skill changes; see [How it was tested](#how-it-was-tested).

## Requirements

- `python3` 3.9 or newer. No third-party packages, no network access.
- Linux or macOS for `--out`. On other systems stdout mode works and `--out` refuses to run.
- An agent that loads `SKILL.md` skills. Written for and tested with Claude Code.

## Install

Personal install, available in every project. Download a release archive and its checksum, check the download, and unpack it into your skills directory:

```sh
gh release download v0.1.0 --repo rsc-dev/secure-random-skill
sha256sum -c secure-random-0.1.0.zip.sha256     # macOS: shasum -a 256 -c
unzip secure-random-0.1.0.zip -d ~/.claude/skills/
```

Without `gh`, take both files from the [releases page](https://github.com/rsc-dev/secure-random-skill/releases). The archive holds one folder, `secure-random/`, with `SKILL.md`, the generator and the licence.

The checksum file sits next to the archive, so it catches a damaged download, not a tampered release. To check a release against the source, build it from the tag. The build is reproducible, so the SHA-256 it prints must equal the published one:

```sh
git clone --branch v0.1.0 https://github.com/rsc-dev/secure-random-skill.git
python3 secure-random-skill/tools/build_package.py
```

Or skip the archive and install from that clone:

```sh
cp -r secure-random-skill/skills/secure-random ~/.claude/skills/secure-random
```

An installed copy is pinned: nothing that edits a checkout can change the generator your sessions run. To update, delete the installed directory and install the new version; `SKILL.md` records its version in the frontmatter (`metadata.version`). The skill is one `SKILL.md` and one script of about 500 lines; read both before installing, as with anything an agent will run for you.

While working on the skill itself, a symlink keeps the installed skill in step with the checkout:

```sh
ln -s "$PWD/skills/secure-random" ~/.claude/skills/secure-random
```

With a symlink, anything that can modify the checkout changes the skill for every session. `git status` in the checkout shows whether something has.

For one project only, use that project's `.claude/skills/` directory. Claude Code picks up a new skill in a running session; run `/reload-skills` if it does not appear.

To remove it, delete `~/.claude/skills/secure-random`.

### Optional: skip the permission prompt

Claude Code asks before running each generator command. To pre-approve the generator and nothing else, add this line to the frontmatter of the installed `SKILL.md`:

```yaml
allowed-tools: Bash(python3 -I -S "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" *)
```

It is off by default because a skill should not grant itself permissions. The rule pre-approves every generator invocation, including `--out PATH`, which creates a new owner-only file at any path you can write to (it never overwrites one). Claude Code checks each part of a compound command separately, so the rule does not cover whatever the output is appended or piped into. The line follows the pattern in the Claude Code skills documentation; this project's tests do not exercise it.

## Using it from an agent

Ask for what you need. The skill triggers on requests for passwords, keys, tokens, salts, PINs, UUIDs, random numbers, picks and shuffles.

| You ask | The agent does |
|---|---|
| "Add a SECRET_KEY to .env" | Confirms `.env` is git-ignored, appends the key without displaying it or the rest of the file, reports the location |
| "Generate a password for the new database user", "create the key file the service reads" | Writes it to a new mode-0600 file and gives you the path |
| "Show me a password" | Prints it and notes that it is now in the transcript |
| "Pick a number from 1 to 10", "shuffle these names" | Prints the result |

## Command reference

```sh
python3 -I -S skills/secure-random/scripts/secure_random.py <bytes|password|int> [options]
```

Run with `-I -S`. Isolated mode (`-I`) makes Python ignore `PYTHONPATH` and similar variables and keeps the working directory off the import path. `-S` skips site-packages, so a start-up hook (a `.pth` file) in an active virtual environment cannot run inside the generator; with `-I` alone it does.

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

Exclusions that would empty a class are an error, not a silently weaker password. Entropy below 128 bits, the level the skill asks of any secret, produces a warning and still succeeds, so PINs and length-capped passwords work.

### `int --min A --max B`

Integers uniform over the inclusive range. Bounds may be negative and up to ±2^4096.

| Option | Meaning |
|---|---|
| `--count N` | 1 to 10,000 integers, one per line. |
| `--unique` | Draw without replacement. With `--count` equal to the range size the output is a random permutation. |

### Output

- **Stdout** carries only the value or values, one per line, so `$(...)`, `|` and `>>` need no parsing.
- **Metadata** is one JSON line with `kind`, `count` and `entropy_bits` (per value). It goes to stderr, or to stdout with `--out`, where it also has `out` and `bytes_written`. It never contains the value. If stderr is closed, metadata, warnings and error messages are dropped; they never go to stdout.
- **`--out PATH`** creates the file exclusively with mode 0600, writes exactly the value with no trailing newline, and refuses any existing path, including a symlink. On a write error, or if stdout is closed so the result cannot be reported, the file is removed.
- **Exit status**: 0 success, 2 invalid usage, 1 runtime failure. On failure nothing is written to stdout. A closed stdout is a runtime failure with a one-line message.

### Examples

Generating, in bash or fish:

```sh
alias gen='python3 -I -S skills/secure-random/scripts/secure_random.py'

gen bytes 32                                   # 256-bit key, hex
gen bytes 32 --encoding base64url              # URL-safe token
gen password --classes lower,upper,digits      # no symbols
gen int --min 1 --max 6 --count 5              # five dice
gen int --min 1 --max 52 --count 52 --unique   # shuffle a deck
gen password --out ~/db-password.txt           # new 0600 file, no trailing newline
```

Handing a value to a config file or another program, in bash or any POSIX shell:

```sh
# Append to .env; a new .env gets mode 0600
v="$(gen bytes 32)" && (umask 077; [ -n "$(tail -c1 .env 2>/dev/null)" ] && echo >> .env; printf 'SECRET_KEY=%s\n' "$v" >> .env)
# Pipe to a command that reads stdin, with no trailing newline
v="$(gen bytes 32)" && printf '%s' "$v" | gh secret set SIGNING_KEY
```

Capture first and chain with `&&`. The shorter forms fail open: `printf 'SECRET_KEY=%s\n' "$(gen bytes 32)" >> .env` discards the generator's exit status, so a failed run appends an empty `SECRET_KEY=` and exits 0, and `gen bytes 32 | command` hands the command empty input the same way.

The `tail -c1` test ends the file's last line first if it has no final newline. Without it the assignment is joined onto that line: the key becomes part of another variable's value and `SECRET_KEY` stays undefined.

In fish, which has no `( … )` subshell to scope the `umask`, set the mode of a new `.env` yourself:

```fish
set v (gen bytes 32); and begin; test -n "$(tail -c1 .env 2>/dev/null)"; and echo >> .env; printf 'SECRET_KEY=%s\n' $v >> .env; end
```

The script is also executable; its shebang runs `python3 -I -S`.

## Security properties

- **Source**: every value comes from one `secrets.SystemRandom` instance, which reads the kernel CSPRNG. There is no seed option, no generator state and nothing persisted.
- **Uniformity**: selection uses rejection sampling throughout. A password that must contain every class is redrawn whole until it does, which keeps it uniform over all compliant passwords.
- **Entropy is exact**: the reported figure is log2 of the number of possible outputs, including the effect of the class requirement.
- **Isolation**: run as `python3 -I -S`, the generator loads only the standard library. Environment variables, the working directory and site-packages start-up hooks cannot substitute a module or patch the entropy source.
- **Fail closed**: an entropy, file or platform error exits non-zero with no value and no file left behind. There is no fallback source. The delivery commands in `SKILL.md` keep that property: when the generator fails they write nothing and exit non-zero.
- **No secret in arguments**: no option carries secret material, so nothing appears in `ps` output or shell history. The delivery commands pass the value only to `printf`, a shell builtin, which starts no process.

"Truly random" here means the OS CSPRNG. That is the right source for keys and passwords; a hardware generator or an online randomness service would add trust without adding security.

## Limits

- **Instructions are not enforcement.** `SKILL.md` tells the agent what to do. Nothing stops an agent that ignores it.
- **Nothing applies before the skill loads.** An agent that reads `.env` while exploring, before it knows it needs a random value, has already put the existing secrets in the transcript. The skill's description asks to be loaded before the destination file is opened. In testing the agent did so in five of seven runs; in one of the other two it ran `cat .env` first and the file's existing secrets went into the transcript. The description is a request, not a guarantee. To enforce it, keep the agent away from secret files with the agent's own controls, such as permission rules, a sandbox or hooks.
- **A displayed secret is exposed.** If you ask to see a value, it is in the transcript and with the model provider.
- **The interpreter is trusted.** `python3` is whatever `PATH` resolves to. `-I -S` keeps the environment, the working directory and site-packages out; it cannot help if the interpreter or its standard library has been replaced.
- **`--out` protects the final path component only.** Symlinks in parent directories are followed, so write secrets to directories you own.
- **`--out` is POSIX-only.**
- **A symlink install trusts this checkout.** Anything that can modify the checkout changes the installed skill.
- **Appending is the only documented way into an existing file.** Replacing or rotating a value that a config file already defines is not documented or tested; an agent asked to do that improvises. Appending a name the file already defines leaves two assignments, and which one wins depends on the program that reads the file.
- **macOS is covered by the automated tests only.** The agent scenarios ran on Linux.
- **Not included**: passphrases, floating-point numbers, clipboard or keychain sinks. The generator has no UUID mode; `SKILL.md` points the agent to `uuid.uuid4()`.

## How it was tested

- **Automated tests** cover every CLI requirement in the specs, run both in-process and through a real `python3 -I -S` subprocess. CI runs them on Linux and macOS with Python 3.9 and 3.14.
- **Delivery tests** run every delivery command in `SKILL.md` against a generator that fails and against an unsubstituted placeholder, and assert that nothing reaches the destination. They run the append command against a new file, an empty file and files with and without a final newline, and the documented checks against an empty value.
- **An isolation test** builds a virtual environment whose site-packages hook zeroes `os.urandom`, confirms the hook takes effect under `-I` alone, and confirms it does not under `-I -S` or through the shebang.
- **Package tests** build the release archive and check that it holds exactly the skill directory and the licence, that it depends only on the contents of those files, and that the unpacked generator runs.
- **A static policy test** parses the generator and fails if it imports anything outside an allowlist or draws randomness from anything but `secrets`.
- **Statistical tests** catch gross selection errors (a missing endpoint, a skewed choice). They are too coarse to detect a small bias and say nothing about cryptographic strength; that rests on using `secrets` exclusively.
- **Agent scenarios, first round**: fresh agent sessions with and without the skill, once per scenario, on one model. Without the skill the agent already used a CSPRNG in all six scenarios and never invented a value, but it printed the secret in three of the four scenarios that produced one. With the skill it routed all of them to a file, and a search of the session transcripts found none of the generated values. The prompts of that round were not recorded.
- **Agent scenarios, second round** (after the delivery and isolation fixes): prompts, fixtures, checks and results are in [tests/agent-scenarios.md](tests/agent-scenarios.md). With the previous `SKILL.md`, an agent asked to add a key to a `.env` that already held secrets ran `cat .env` before it loaded the skill, which put both existing secrets in the transcript. With the current one, seven runs of the same prompt never displayed the new key, and six of them left no existing value in the transcript either; in the seventh the agent again ran `cat .env` before loading the skill. Two of the seven used a `.env` with no final newline, and both appended the key on a line of its own. Key-file, stdin-CLI, UUID and two-secret scenarios passed once each.

Both rounds are a handful of runs on one model each, which is weak evidence; other agents were not tested.

## Development

```sh
uv sync                                         # install pytest, ruff, mypy
uv run pytest                                   # tests
uv run ruff check && uv run ruff format --check # lint and formatting
uv run mypy                                     # types (strict)
uv run --isolated --python 3.9 pytest           # oldest supported interpreter
python3 tools/build_package.py                  # release archive and checksum in dist/
```

CI (`.github/workflows/ci.yml`) runs the same commands on every push and pull request. uv is for development only; the skill itself needs nothing but `python3`. The generator must stay a single file that imports only the standard library, because isolated mode keeps its own directory off the import path.

### Releasing

1. Set the version in `pyproject.toml` and in `SKILL.md` (`metadata.version`), then run `uv lock`. A test keeps the two versions equal.
2. Push and wait for CI. Each test job builds the archive and prints its SHA-256; the Linux and macOS jobs must print the same one.
3. Tag that commit `vX.Y.Z`, push the tag, and run `python3 tools/build_package.py`. Its SHA-256 must equal the one CI printed.
4. Publish: `gh release create vX.Y.Z dist/secure-random-X.Y.Z.zip dist/secure-random-X.Y.Z.zip.sha256 --verify-tag`.

## Layout

```
skills/secure-random/SKILL.md                    agent-facing instructions
skills/secure-random/scripts/secure_random.py    the generator
tests/                                           pytest suite
tests/agent-scenarios.md                         agent scenario prompts, checks and results
tools/build_package.py                           builds the release archive
openspec/specs/                                  current requirements
openspec/changes/archive/                        original proposal, design and threat model
```

The archived design is a record of the first version. It predates the changes to isolation (`-I -S`), delivery commands and the warning threshold; where it differs from `openspec/specs/` and this README, those are current.

## License

[MIT](LICENSE)
