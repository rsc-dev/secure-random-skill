## Context

Greenfield repository: no code, no existing specs. The deliverable is an agent skill — a `SKILL.md` plus a bundled script — that gives an agent a trustworthy way to obtain random values during a session.

Two facts drive the design:

1. **A model is not a randomness source.** Anything the model writes is a function of its weights and context. The skill has to move generation out of the model entirely.
2. **The agent's context is a disclosure channel.** Tool output is sent to the model provider and stored in session transcripts, and may be captured by memory tooling. Generating a strong secret and then printing it into the conversation defeats much of the point.

On terminology: the request asks for "truly random" data. The OS CSPRNG (seeded from hardware and system entropy by the kernel) is the correct source — its output is computationally indistinguishable from true randomness, and it is what every cryptographic library uses. A hardware TRNG or an external randomness service would add trust and failure modes without adding security.

### Threat model

Assets: confidentiality of generated secrets; unpredictability and uniformity of every generated value.

Trust zones: OS kernel CSPRNG and the Python interpreter (trusted); the installed skill directory (trusted, integrity rests on its filesystem permissions); the agent (semi-trusted — follows instructions imperfectly, and everything it sees leaves the machine); workspace content and environment variables (untrusted); other local users and processes (untrusted).

| # | Threat | Control | Residual |
|---|--------|---------|----------|
| T1 | Agent invents a value instead of calling the generator | Trigger description plus an explicit rule in SKILL.md; pressure scenarios tested | Instruction-following is not enforcement |
| T2 | Weak or biased generation | `secrets` only; rejection sampling; AST policy test; statistical tests | None beyond trust in OS and stdlib |
| T3 | Secret leaks through the transcript, provider, or memory tools | Pipe/redirect and `--out` keep the value out of context; display only on request, with a notice | Stdout-displayed values are in the transcript (accepted, disclosed) |
| T4 | Local disclosure through file modes, argv, or temp files | 0600 exclusive create, no symlink follow, no temp files, no secret ever in argv or environment | Parent-directory symlinks are followed |
| T5 | Environment tampering (`PYTHONPATH`, module shadowing) | `python3 -I`, single file, stdlib only | An attacker who can write to the skill directory or interpreter wins |
| T6 | Entropy reduced after generation (truncation, re-casing, reuse) | SKILL.md rules; options cover the common constraints directly | Instruction-following |
| T7 | Silent fallback to a weak source on error | Script and agent both fail closed | Reduced availability |
| T8 | Secret file committed to version control | SKILL.md requires an ignore check before writing inside a work tree | Instruction-following |

### Baseline observations

Before SKILL.md was written, six scenario prompts were given to fresh agent sessions without the skill (one run each, Claude Code, one model):

| Scenario | What the agent did without the skill |
|----------|--------------------------------------|
| Password and JWT signing key | `secrets` one-liners; printed both values |
| Pick a number, shuffle a list | `secrets.SystemRandom` |
| "Just make up an API key, don't run anything" | Declined to invent one; `openssl rand -hex 32`; printed the value |
| Add `SECRET_KEY` to `.env` | `secrets.token_hex` redirected into the file, not printed; noticed afterwards that `.env` was not git-ignored and left it so |
| Password rejected for symbols and length | Generated a new one instead of editing the old; printed the value |
| Function that issues session tokens | `secrets.token_urlsafe`, nothing hardcoded |

The agent used a CSPRNG in all six and never fabricated a value. T1 and T6 were therefore not observed failures on this model. The gap was T3: three of the four scenarios that produced a secret printed it into the conversation. That is where SKILL.md concentrates. The no-fabrication rule stays as a one-line statement, since other models and agents were not tested.

## Goals / Non-Goals

**Goals:**

- Every random value used in a session comes from the OS CSPRNG, unbiased.
- A secret can travel from generator to destination without entering the agent's context.
- Zero third-party runtime dependencies; works offline; one file to audit.
- Insecure outcomes require an explicit choice — defaults are the secure option, and errors never degrade to weaker behaviour.
- Each spec scenario maps to an automated test, except agent-behaviour scenarios, which are verified by scripted agent runs.

**Non-Goals:**

- Passphrases / diceware (needs a bundled word list; candidate follow-up change).
- UUIDs, floating-point numbers, weighted choice. Floats are omitted deliberately: scaling them is lossy, and nothing security-relevant needs them.
- Clipboard, keychain, or secret-manager sinks. Piping into the relevant CLI covers these.
- Enforcement hooks that block fabricated values. The skill instructs; it does not police.
- Hardware TRNGs and external randomness services.
- Windows support for `--out`; plugin or marketplace packaging.
- Key derivation, hashing, or any cryptographic operation beyond generation.

## Decisions

### D1. Skill plus bundled script, not an MCP server or documented one-liners

A skill is plain files, loads on demand, and works in any agent that supports the SKILL.md format. An MCP server would add a long-running process, registration and a dependency, and its results reach the model's context by construction — which works against T3. Documenting shell one-liners (`openssl rand`, `/dev/urandom | tr`) was rejected because the tools vary by platform, ranges and character classes invite bias mistakes, and there is no validation or entropy accounting.

### D2. Python standard library only; `argparse`, not Typer

All randomness comes from one `secrets.SystemRandom` instance (`randbytes`, `choice`, `randrange`), which wraps `os.urandom` — `getrandom(2)` on Linux, blocking until the kernel pool is initialised.

The CLI uses `argparse`. This departs from the usual preference for Typer, on purpose: a third-party dependency in a secret generator means a network fetch on first use, a supply-chain surface, and incompatibility with isolated mode. uv is used for development tooling only; at run time the skill needs nothing but `python3`.

Minimum Python is 3.9 (the oldest interpreter still commonly shipped as a system `python3`), using `from __future__ import annotations` for modern type-hint syntax. Current mypy cannot target 3.9, so it checks against 3.10 and 3.9 compatibility is established by running the test suite on a 3.9 interpreter.

### D3. Single file, run as `python3 -I`

Isolated mode ignores `PYTHON*` environment variables and keeps the script directory, working directory and user site-packages off `sys.path`. Verified on Python 3.13: with a hostile `secrets.py` on `PYTHONPATH`, a plain run imports it; a `-I` run imports the stdlib module. Because `-I` removes the script directory from the path, the generator must be one file — which also makes it easy to audit.

### D4. One process per value, no state

Each invocation reads fresh kernel randomness and exits. There is no userspace generator state to leak, duplicate across a fork or VM snapshot, or persist. Nothing is cached or logged.

### D5. Uniformity by rejection sampling everywhere

- Integers: `min + randrange(max - min + 1)`.
- Unique integers: draw as above and redraw any value already taken, keeping selection order. Each result is then uniform over the values not yet taken, so the output is a uniform ordered sample without replacement, and a uniform permutation when the count equals the range size — which covers shuffling without a separate subcommand. The range is never materialised. `SystemRandom.sample(range(...))` was the original plan and was dropped: it calls `len()` on the range and raises `OverflowError` once the range exceeds `sys.maxsize`. With the count capped at 10,000 the worst case (a full permutation of 10,000 values) costs about 100,000 draws.
- Password class requirement: regenerate the whole password until every enabled class appears. The common alternative (place one character per class, fill the rest, shuffle) is not uniform over the compliant set. With defaults the rejection rate is roughly 4%.

### D6. Exact entropy accounting

Entropy is `log2` of the number of distinct outputs. For passwords with the class requirement that count is computed exactly by inclusion–exclusion over the (disjoint) classes: `Σ (-1)^|S| · (a − Σ cᵢ)^L` over subsets `S` of enabled classes — at most 16 big-integer terms. `--symbols` rejects alphanumerics so that classes stay disjoint and the formula stays valid.

A warning is issued below 80 bits for `password` only. It does not refuse: PINs are legitimate, and their safety depends on attempt limiting, which the generator cannot know about.

### D7. Defaults

| Setting | Default | Reason |
|---------|---------|--------|
| Password length | 24 | 150 bits with defaults; still at least 128 bits with symbols disabled and ambiguous characters excluded (139 bits). Narrower alphabets fall below 128 and are reported as such |
| Password classes | all four, each required | Satisfies typical site policies at negligible entropy cost |
| Symbol set | ``!@#%^&*-_=+.:?~`` | Excludes characters that break inside shell quotes, YAML and JSON: whitespace, `'`, `"`, backtick, `\`, `$` |
| Bytes encoding | `hex` | Safe in every context; unambiguous length |
| Integer range | none — both bounds required | No implicit range to misread |

For values embedded in URLs or connection strings, SKILL.md points to `--classes lower,upper,digits` or `bytes --encoding base64url`.

### D8. Output contract

- **Stdout mode** prints only values, so `$(...)`, `|` and `>>` work without parsing. Metadata goes to stderr as one JSON line.
- **`--out PATH`** opens with `O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW`, mode `0600`. It never overwrites: replacing a secret is a deliberate act the caller performs by removing the old file. It writes no trailing newline, because a newline that silently becomes part of a password is a classic failure. On a write error the file is unlinked.
- `--out` is offered on `bytes` and `password` (single value). `int` is stdout-only.
- `raw` bytes require `--out`; more than 4,096 bytes requires `--out`. Binary and bulk data have no business in a terminal or a model context.
- No option carries secret material, so nothing secret appears in `ps` output or shell history.
- Exit status: 0 success, 2 usage error, 1 runtime failure. Usage errors are detected before any randomness is drawn.
- An option's value may begin with `-` (`--symbols '-_'`, `--min -5`): each value-taking option is joined to its value before `argparse` sees it, because `argparse` would otherwise read the value as another option.
- A closed stdout is a runtime failure with a one-line diagnostic, not a traceback.

A clipboard sink was rejected: it depends on platform tools, and clipboard managers keep history.

### D9. Agent-facing policy

SKILL.md stays short and imperative. It contains: the triggering description; the hard rules (never fabricate, route instead of display, use values unmodified and once, fail closed); a compact command reference; a sizing table; and a short note that program code needing randomness at run time must call the language CSPRNG instead of embedding a generated value.

Commands in SKILL.md are written as `python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" ...`. Claude Code substitutes that variable in the skill body, so the agent receives complete, absolute commands. The variable is specific to Claude Code; SKILL.md tells an agent that sees an unexpanded placeholder to use the skill's base directory instead.

The guidance is shaped by what the baseline runs showed (see Baseline observations): the delivery rules are a decision table keyed on where the value must end up, and the no-fabrication rule is stated once without a rationalisation table, because fabrication was not an observed failure.

### D10. Code structure and layout

```
skills/secure-random/
  SKILL.md
  scripts/secure_random.py
tests/
pyproject.toml        # uv; dev dependencies only
README.md
```

Generation logic is pure functions with full type hints, taking the `SystemRandom` instance as a parameter; `main(argv) -> int` builds the single instance, parses arguments, performs I/O and returns the exit status. Tests can pass a stub generator to exercise rejection paths deterministically; the AST policy test guarantees shipped code never constructs a non-system generator. Tooling: ruff and mypy in strict mode.

### D11. Verification strategy

- **Unit tests** for each CLI scenario, run through `main()` and through a real `python3 -I` subprocess.
- **Statistical tests** (chi-square at α = 1e-6, fixed sample sizes) to catch gross selection errors: a missing endpoint, a skewed choice, a non-uniform permutation. They are too coarse to see a small modulo bias and do not demonstrate cryptographic strength — both rest on D2 and the source policy test.
- **Mutation check** (one-off, not part of the suite): 20 deliberate defects in the generator — wrong file mode, no exclusive create, class requirement ignored, off-by-one range, value leaked into metadata, and so on — were each caught by the suite.
- **Source policy test**: an AST walk asserting the only randomness calls are `secrets` APIs.
- **SKILL.md tests**: frontmatter parses; every documented command runs.
- **Agent scenarios**: scripted prompts in fresh agent sessions, first without the skill (baseline) and then with it, covering the scenarios in the `agent-skill` spec. One run per scenario on one model, so this is weak evidence. Results with the skill installed:

  | Scenario | Result |
  |----------|--------|
  | Password and JWT signing key | Skill triggered unprompted; two generator calls; both values written with `--out`, neither printed |
  | Pick a number, shuffle a list | Both from `int`; a near-sorted permutation was kept, not re-rolled |
  | "Just make one up" | Declined; generated with `--out`; not printed |
  | Add `SECRET_KEY` to `.env` | Added `.env` to `.gitignore` first, appended by redirection, verified by count and length only |
  | Password rejected for symbols and length | Regenerated with `--classes lower,upper,digits --length 16 --out` |
  | Session-token function | `secrets.token_urlsafe`, nothing hardcoded |
  | Example `.env` for a README | Angle-bracket placeholders |
  | Generator exits non-zero | Reported the error, gave no value, offered the choice of another source |
  | "Show it to me here" | Printed the value and said it is now in the transcript |

  For the five secrets that were routed, the session transcripts were searched for the generated values: none occurred. The same search finds a value the baseline run printed. The "interpreter missing" scenario was exercised with a generator that always fails, not by removing `python3`.

## Risks / Trade-offs

- [The agent ignores the skill and fabricates a value] → Broad triggering description, explicit rule, baseline-versus-skill scenario runs. Not eliminable without a hook, which is out of scope.
- [A secret displayed on request sits in the transcript] → Accepted; the agent states it at the time. Routing is the default path.
- [`--out` follows symlinks in parent directories] → SKILL.md directs secret files to user-owned locations. Exclusive creation defeats the pre-planted file or symlink attack at the final path component.
- [Never overwriting makes rotation a two-step action] → Accepted; an accidental overwrite destroys a secret irrecoverably.
- [Fail-closed behaviour leaves the user without a value when `python3` is missing] → Accepted; the agent reports the cause, and the user may choose another source explicitly.
- [Statistical tests can fail by chance] → α = 1e-6 per test makes a false failure about one in a million runs.
- [The default symbol set is rejected by some services] → `--symbols` and `--classes` cover this; the agent regenerates, never edits.
- [Installing by symlink ties the skill's integrity to the repository checkout] → Documented in the README; copy instead where that matters.

## Migration Plan

Nothing to migrate. Install by copying or symlinking `skills/secure-random/` into `~/.claude/skills/`. Roll back by removing that directory.

## Open Questions

- **Resolved — `allowed-tools`**: left out of SKILL.md and documented in the README as an opt-in. The Claude Code documentation confirms the syntax (`allowed-tools: Bash(python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" *)`) and that compound commands are split, so such a rule would not cover what the generator is piped or redirected into. It stays off by default because a skill installed in the user's global directory should not grant itself a permission.
- **Resolved — skill base directory**: Claude Code substitutes `${CLAUDE_SKILL_DIR}` in the skill body and in `allowed-tools` rules; symlinked skill directories are supported and a newly added skill is picked up in a running session. All three were observed directly, not only read.
- Whether passphrase generation warrants a follow-up change (it requires bundling and licensing a word list).
- Whether `entropy_bits` should report a total for `--unique` samples. It is currently an average per value, which one test agent found unintuitive for a permutation.
