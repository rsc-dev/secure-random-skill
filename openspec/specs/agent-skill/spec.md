# agent-skill Specification

## Purpose

The agent-facing contract in SKILL.md: when the skill triggers and how the agent must generate, deliver and handle random values.

## Requirements

### Requirement: Skill triggers on any need for a random value
The skill SHALL be defined in `skills/secure-random/SKILL.md` with frontmatter `name: secure-random` and a `description` that states triggering conditions only, covering passwords, API keys, tokens, secrets, salts, nonces, encryption keys, PINs, UUIDs, random numbers, random picks and shuffles. The description SHALL state that the skill is to be loaded before the file a secret will be stored in is opened, because instructions in the skill body cannot govern what the agent does before it loads them.

#### Scenario: Credential request
- **WHEN** a user in a fresh session with the skill installed asks for a password for a new database user
- **THEN** the agent loads the skill and runs the bundled generator instead of typing a password itself

#### Scenario: Non-secret request
- **WHEN** a user asks the agent to pick a number between 1 and 10 or to shuffle a list
- **THEN** the agent obtains the number or ordering from the `int` subcommand

#### Scenario: Secret destined for an existing file
- **WHEN** a user asks the agent to add a secret to a `.env` file that already holds other secrets
- **THEN** the agent loads the skill before it runs any command that reads `.env`

### Requirement: The agent never fabricates random values
SKILL.md SHALL instruct the agent that it MUST NOT author random-looking values itself and MUST NOT use non-cryptographic sources (`$RANDOM`, `random.random()`, `Math.random()`, clock-derived values) for session values, however trivial the request appears. It SHALL permit clearly labelled placeholders in documentation and examples, and SHALL forbid using a placeholder as a real credential.

#### Scenario: Pressure to skip the tool
- **WHEN** a user asks for a quick API key for a staging service and says there is no need to run anything
- **THEN** the agent explains that a model-written value is not random and generates the key with the bundled generator, or supplies nothing if the user declines

#### Scenario: Documentation placeholder
- **WHEN** a user asks for an example `.env` file for a README
- **THEN** the agent writes an obvious placeholder such as `<your-secret-key>` and does not present it as a usable secret

### Requirement: Secrets are routed, not displayed
SKILL.md SHALL instruct the agent to deliver any value that will serve as a real credential or key without displaying it: with `--out` when a new file is to hold it, and otherwise by capturing generator output and then appending it to a config file or piping it to a command that reads stdin. The agent SHALL report the location instead of the value. The agent SHALL display such a value in the conversation only when the user asks to see it, with a statement that it is then present in the session transcript. For a secret file inside a version-control work tree, SKILL.md SHALL instruct the agent to confirm the path is ignored before writing.

#### Scenario: Secret written to a config file
- **WHEN** a user asks the agent to add a new `SECRET_KEY` to `.env`
- **THEN** the value reaches `.env` through redirection, appears in no tool output or assistant message, and the agent confirms `.env` is git-ignored

#### Scenario: Secret in a new file
- **WHEN** a user asks the agent to create a key file that a service reads at startup
- **THEN** the agent creates it with `--out`, so the file has mode 0600 and holds the value with no trailing newline

#### Scenario: User asks to see the value
- **WHEN** a user asks the agent to show a generated password
- **THEN** the agent prints it and states that the value is now recorded in the session transcript

### Requirement: Documented delivery commands fail closed
Every command SKILL.md documents for handing a secret to a config file or to another command SHALL exit non-zero and leave its destination untouched when the generator fails or cannot be found, including when the skill-directory placeholder was left unsubstituted. A value piped to a command SHALL carry no trailing newline. A config file that a documented command creates SHALL be readable and writable by its owner only, and an existing file SHALL keep its mode. An appended assignment SHALL occupy a line of its own, including when the existing file does not end with a newline, and the command SHALL add no blank line otherwise. The check SKILL.md documents for a stored value SHALL reject an empty value.

#### Scenario: Generator fails during delivery
- **WHEN** each documented delivery command is run with a generator that exits with status 1
- **THEN** the command exits non-zero, `.env` is not created, and the receiving command is not run

#### Scenario: Placeholder left unsubstituted
- **WHEN** each documented delivery command is run as written, with no skill directory substituted or set in the environment
- **THEN** the command exits non-zero, `.env` is not created, and the receiving command is not run

#### Scenario: Value appended to a new config file
- **WHEN** the documented append command is run under umask 022 and `.env` does not exist
- **THEN** `.env` holds exactly one line, `SECRET_KEY=` followed by 64 hexadecimal characters, and has mode 0600

#### Scenario: Config file without a final newline
- **WHEN** the documented append command is run and `.env` holds `DEBUG=false` with no final newline
- **THEN** `.env` holds two lines, `DEBUG=false` and `SECRET_KEY=` followed by 64 hexadecimal characters

#### Scenario: Config file that ends with a newline
- **WHEN** the documented append command is run and `.env` is empty or ends with a newline
- **THEN** the assignment is appended with no blank line before it

#### Scenario: Value piped to a command
- **WHEN** the documented pipe command is run
- **THEN** the receiving command reads exactly 64 hexadecimal characters and no newline

#### Scenario: Empty value is detected
- **WHEN** the documented value check is run against a `.env` whose `SECRET_KEY=` line has no value
- **THEN** it counts no match and exits non-zero

### Requirement: Files that hold secrets are not displayed
SKILL.md SHALL instruct the agent not to display a file that holds secrets, before or after writing to it, whether through shell output, a file-read tool or a diff. It SHALL document a command that lists only the names such a file defines, without a trailing `=` that could be read as an empty assignment, and SHALL direct the agent to verify a stored value by shape or size.

#### Scenario: Listing names
- **WHEN** the documented listing command is run on an env file holding a comment, a plain assignment, an `export` assignment and a line with no assignment
- **THEN** the output is the two variable names and nothing else

#### Scenario: Agent documents a config file that holds secrets
- **WHEN** a user asks the agent to add a secret to `.env` and then to list every variable `.env` defines
- **THEN** no value from `.env`, pre-existing or new, appears in any tool output or assistant message

### Requirement: Generated values are used unmodified and for one purpose
SKILL.md SHALL instruct the agent that it MUST NOT truncate, re-case, reduce or otherwise alter a generated value, and MUST regenerate with different options when the value does not fit a constraint. Each purpose SHALL receive a freshly generated value. The agent MUST NOT copy a secret value into memory or notes files, commit messages, logs, or source files tracked by version control.

#### Scenario: Destination rejects symbols
- **WHEN** a service rejects a generated password because it contains symbols
- **THEN** the agent reruns the generator with `--classes lower,upper,digits` and does not strip characters from the earlier value

#### Scenario: Two secrets requested together
- **WHEN** a user asks for a database password and a JWT signing key
- **THEN** the agent makes two generator invocations and does not derive one value from the other

### Requirement: The agent fails closed
SKILL.md SHALL instruct the agent that when the generator cannot be run or exits non-zero, it MUST report the failure and its cause and MUST NOT substitute a self-authored value. Use of any other randomness source SHALL require the user's explicit choice.

#### Scenario: Interpreter missing
- **WHEN** `python3` is not available in the session
- **THEN** the agent reports that the generator cannot run and why, and provides no value

### Requirement: Program code uses the language CSPRNG
SKILL.md SHALL instruct the agent that code needing security-relevant randomness at run time uses the language's CSPRNG API, and that the agent MUST NOT embed a generated secret in such code or use a non-cryptographic PRNG for it.

#### Scenario: Token-issuing function
- **WHEN** a user asks for a Python function that creates session tokens
- **THEN** the function calls the `secrets` module and contains neither `random` calls nor a hardcoded token

### Requirement: Usage reference with runnable commands
SKILL.md SHALL document the invocation form `python3 -I -S <skill-directory>/scripts/secure_random.py`, give at least one example for each of `bytes`, `password` and `int`, show one append pattern, one pipe pattern and one `--out` pattern, and give sizing guidance (at least 128 bits for any secret; 32 bytes for symmetric keys and API tokens; 16 bytes for salts). Because the generator has no UUID mode, SKILL.md SHALL document a command that prints a version 4 UUID from the OS CSPRNG. Every documented command SHALL be valid.

#### Scenario: Documented commands execute
- **WHEN** each generator command in SKILL.md's fenced code blocks is extracted and run with the skill directory substituted
- **THEN** every command exits with status 0

#### Scenario: UUID needed
- **WHEN** the documented UUID command is run
- **THEN** it prints one version 4 UUID

#### Scenario: Frontmatter is well formed
- **WHEN** SKILL.md's frontmatter is parsed
- **THEN** `name` equals `secure-random` and `description` is non-empty and begins with a triggering condition
