## 1. Project scaffolding

- [x] 1.1 Create `pyproject.toml` with uv: Python `>=3.9`, no runtime dependencies, dev group with pytest, ruff and mypy; configure mypy strict and ruff
- [x] 1.2 Create the layout `skills/secure-random/scripts/` and `tests/`, plus a `.gitignore` (virtualenv, caches, common secret-file patterns)
- [x] 1.3 Make `secure_random.py` importable in tests by path (pytest `pythonpath`) and add `tests/conftest.py` fixtures that run it in-process and as a `python3 -I` subprocess with separate stdout/stderr capture
- [x] 1.4 Confirm `uv run pytest`, `uv run ruff check` and `uv run mypy` all execute on the empty skeleton

## 2. CLI core and entropy source

- [x] 2.1 Write tests for the exit status contract (0 / 2 / 1), unknown subcommands and options, and rejection of `--seed`
- [x] 2.2 Implement `main(argv) -> int` with an `argparse` parser exposing `bytes`, `password` and `int`, mapping usage errors to 2 and runtime errors to 1 with nothing on stdout
- [x] 2.3 Write the test and implement the interpreter version check (below 3.9 exits 1 with a diagnostic)
- [x] 2.4 Write the AST source-policy test: the only randomness calls are `secrets` APIs or `SystemRandom` methods, and only standard-library modules are imported
- [x] 2.5 Write the test and implement fail-closed handling when the OS randomness call raises (exit 1, empty stdout, no output file)
- [x] 2.6 Write the subprocess test that a hostile `secrets.py` on `PYTHONPATH` is not imported under `python3 -I`
- [x] 2.7 Write the test that a run without `--out` creates or modifies no files in an empty working directory and home directory

## 3. Output and file sink

- [x] 3.1 Write tests for value-only stdout and for the single JSON metadata line (stderr in stdout mode; stdout with `out` and `bytes_written` in file mode; value never present)
- [x] 3.2 Implement the metadata emitter and stdout writer
- [x] 3.3 Write tests for `--out`: mode 0600 under umask 000, refusal on existing file / directory / symlink / dangling symlink with targets untouched, missing parent directory, exact content with no trailing newline
- [x] 3.4 Implement the file sink with `O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW` and mode `0600`
- [x] 3.5 Write the test and implement cleanup on write failure (file unlinked, exit 1)
- [x] 3.6 Write the test and implement refusal of `--out` when `os.name` is not `posix`

## 4. `bytes` subcommand

- [x] 4.1 Write tests for length validation (1 to 1,048,576) and the default hex output
- [x] 4.2 Write tests for `base64`, `base64url` (unpadded) and `raw` round-tripping to exactly the requested length
- [x] 4.3 Write tests for the `raw`-requires-`--out` rule and the 4,096-byte stdout limit, including the boundary
- [x] 4.4 Implement `bytes` and make the section's tests pass

## 5. `password` subcommand

- [x] 5.1 Write tests for `--length` and `--classes` validation and for default output shape
- [x] 5.2 Write tests for the default symbol set and for `--symbols` validation (printable ASCII, non-alphanumeric, non-whitespace)
- [x] 5.3 Write tests for the class requirement: every class present over 1,000 samples, length-below-class-count error, `--no-require-each`, and a stub-generator test proving a non-compliant draw is discarded whole
- [x] 5.4 Write tests for `--exclude` and `--exclude-ambiguous`, including the emptied-class and under-two-character errors
- [x] 5.5 Write tests for exact entropy (default between 150.0 and 150.5 bits; six digits 19.9 bits) and the below-80-bit warning with exit 0
- [x] 5.6 Write tests for `--count` (1 to 100) and its rejection in combination with `--out`
- [x] 5.7 Implement alphabet construction, whole-password rejection sampling and inclusion–exclusion entropy as pure typed functions; make the section's tests pass

## 6. `int` subcommand

- [x] 6.1 Write tests for bound validation (both required, min ≤ max, ±2^4096 limit, non-integer input) and the degenerate range
- [x] 6.2 Write tests for small, negative and 256-bit ranges and for `--count` (1 to 10,000)
- [x] 6.3 Write tests for `--unique`: full-range permutation, count-exceeds-range error, sparse sample from a 128-bit range completing within one second
- [x] 6.4 Implement `int` with `randrange` and set-based rejection sampling for `--unique` (`SystemRandom.sample` cannot take a range above `sys.maxsize`); make the section's tests pass

## 7. Statistical checks

- [x] 7.1 Add a dependency-free chi-square helper with hardcoded critical values for α = 1e-6 at the degrees of freedom used
- [x] 7.2 Add uniformity tests: integers 1–6 (60,000 draws), characters over a 10-character alphabet (200,000 characters), orderings of a 3-element permutation (60,000 draws)

## 8. SKILL.md

- [x] 8.1 Run the baseline: give the `agent-skill` scenario prompts to fresh agent sessions without the skill and record what the agent does and how it justifies it
- [x] 8.2 Check current Claude Code documentation for `allowed-tools` frontmatter syntax and for how the skill base directory is exposed; record the outcome in design.md's Open Questions
- [x] 8.3 Write `skills/secure-random/SKILL.md`: frontmatter with a triggers-only description, the hard rules (never fabricate, route not display, unmodified and single-use, fail closed), command reference with pipe / redirect / `--out` patterns, sizing table, and the note on language CSPRNG APIs for program code
- [x] 8.4 Add tests that the frontmatter parses (`name` is `secure-random`, description non-empty) and that every generator command in SKILL.md's code blocks exits 0
- [x] 8.5 Rerun the 8.1 scenarios with the skill installed; tighten SKILL.md wording for any scenario where the agent still fabricates, displays a secret unprompted, edits a value, or improvises after a failure

## 9. Documentation and final verification

- [x] 9.1 Write `README.md`: purpose, security properties and limits (transcript exposure, parent-directory symlinks, POSIX-only `--out`), install by copy or symlink, CLI reference, development commands with uv
- [x] 9.2 Run `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` and `uv run mypy`; all pass with no skips other than platform-gated tests
- [x] 9.3 Install the skill into `~/.claude/skills/` by symlink and, in a fresh session, confirm it triggers on a password request and that an end-to-end `>> .env` flow leaves the secret out of the transcript
- [x] 9.4 Run `openspec validate add-secure-random-skill --strict` and confirm every spec scenario has a corresponding test or recorded agent run
