# entropy-source Specification

## Purpose

Invariants every generator command shares: the OS CSPRNG is the only source of randomness, selection is uniform, entropy failures fail closed, invocations keep no state, and the generator runs as a single file under an isolated interpreter.

## Requirements

### Requirement: OS CSPRNG is the only randomness source
All generated values SHALL be derived exclusively from the operating system CSPRNG through Python's `secrets` module (including `secrets.SystemRandom`). The generator SHALL NOT use the `random` module's default generator, clock values, process identifiers, hashes of predictable inputs, or any caller-supplied seed.

#### Scenario: Static source policy
- **WHEN** the generator source file is parsed and its imports and calls are inspected
- **THEN** every randomness-producing call resolves to a `secrets` API or a method of a `secrets.SystemRandom` instance, and there is no reference to `random.Random`, `random.seed`, or any module-level `random` generator function

#### Scenario: No seed option
- **WHEN** the CLI is invoked with `--seed 1` on any subcommand
- **THEN** it exits with status 2 and emits no value

### Requirement: Uniform selection
Every selection from a finite set (an integer from a range, a character from an alphabet) SHALL be uniformly distributed, using rejection sampling. The generator SHALL NOT use modulo reduction or floating-point scaling to map random bits onto a set.

#### Scenario: Range size is not a power of two
- **WHEN** 60,000 integers are generated in the range 1 to 6
- **THEN** a chi-square goodness-of-fit test against the uniform distribution does not reject at significance level 1e-6

#### Scenario: Alphabet size is not a power of two
- **WHEN** passwords totalling 200,000 characters are generated over a 10-character alphabet
- **THEN** a chi-square goodness-of-fit test on character frequencies does not reject at significance level 1e-6

### Requirement: Fail closed on entropy failure
If the OS CSPRNG is unavailable or raises an error, the generator SHALL exit with status 1, write a diagnostic to stderr, and write nothing to stdout. It SHALL NOT fall back to any other randomness source.

#### Scenario: Entropy source raises
- **WHEN** the underlying OS randomness call raises an error during generation
- **THEN** the process exits with status 1, stdout is empty, stderr names the failure, and no output file exists

### Requirement: Stateless invocation
Each invocation SHALL obtain fresh randomness from the OS and SHALL NOT read or persist generator state, caches, or any record of generated values.

#### Scenario: No filesystem side effects without a file sink
- **WHEN** any subcommand is run without `--out` in an empty working directory with an empty home directory
- **THEN** no file is created or modified in either directory

### Requirement: Isolated single-file execution
The generator SHALL be one file that imports only Python standard-library modules and SHALL run correctly under `python3 -I -S` on Python 3.9 or newer. Run that way, neither `PYTHON*` environment variables, the working directory nor start-up hooks in site-packages SHALL change the modules it loads. The script's shebang SHALL request the same two options. On an older interpreter it SHALL exit with status 1 and a diagnostic stating the minimum version.

#### Scenario: Poisoned PYTHONPATH
- **WHEN** `PYTHONPATH` names a directory containing a hostile `secrets.py` and the generator is run with `python3 -I -S`
- **THEN** the standard-library `secrets` module is used and the hostile module is not imported

#### Scenario: Start-up hook in site-packages
- **WHEN** the interpreter belongs to a virtual environment whose site-packages holds a `.pth` hook that replaces `os.urandom`, and the generator is run with `python3 -I -S` or directly through its shebang
- **THEN** the hook is not executed and the output is not the hook's constant value

#### Scenario: Unsupported interpreter
- **WHEN** the interpreter version check is evaluated for Python 3.8
- **THEN** the generator exits with status 1 and stderr states that Python 3.9 or newer is required
