# random-passwords Specification

## Purpose

Generating passwords from character classes, with class requirements, character exclusions and exact entropy reporting.

## Requirements

### Requirement: Generate a password from character classes
The `password` subcommand SHALL generate a password of `--length` characters (default 24, range 1 to 1,024), each drawn uniformly from the active alphabet. The active alphabet SHALL be the union of the classes named in `--classes`, a comma-separated subset of `lower` (a–z), `upper` (A–Z), `digits` (0–9) and `symbols`. All four classes SHALL be enabled by default.

#### Scenario: Default invocation
- **WHEN** `password` is run
- **THEN** stdout is one line of exactly 24 characters, every character belongs to the default alphabet, and the exit status is 0

#### Scenario: Digits only
- **WHEN** `password --classes digits --length 6` is run
- **THEN** stdout is one line of exactly 6 decimal digits, with leading zeros preserved

#### Scenario: Invalid class or length
- **WHEN** `password` is run with `--classes lower,emoji`, an empty `--classes`, `--length 0`, or `--length 1025`
- **THEN** it exits with status 2 and emits no value

### Requirement: Quoting-safe default symbol set
The default `symbols` class SHALL be exactly ``!@#%^&*-_=+.:?~`` and SHALL NOT contain whitespace, single quote, double quote, backtick, backslash, or dollar sign. The `--symbols` option SHALL replace the symbol set with caller-supplied characters and SHALL accept only printable ASCII characters that are neither alphanumeric nor whitespace.

#### Scenario: Default symbols
- **WHEN** 1,000 passwords are generated with default options
- **THEN** no password contains whitespace, `'`, `"`, a backtick, `\`, or `$`

#### Scenario: Custom symbol set
- **WHEN** `password --symbols '-_'` is run 200 times
- **THEN** every non-alphanumeric character in the output is `-` or `_`

#### Scenario: Invalid custom symbol
- **WHEN** `password` is run with `--symbols 'a-'`, `--symbols ' '`, or `--symbols 'é'`
- **THEN** it exits with status 2 and emits no value

### Requirement: Every enabled class is represented
By default each password SHALL contain at least one character from every enabled class. This SHALL be achieved by regenerating the whole password until the condition holds, so that the result is uniformly distributed over all compliant passwords. The `--no-require-each` option SHALL disable the condition.

#### Scenario: Classes are represented
- **WHEN** 1,000 passwords are generated with default options
- **THEN** each one contains at least one lowercase letter, one uppercase letter, one digit and one symbol

#### Scenario: Length shorter than the number of enabled classes
- **WHEN** `password --length 3` is run with all four classes enabled
- **THEN** it exits with status 2 and stderr explains that the length cannot satisfy the class requirement

#### Scenario: Requirement disabled
- **WHEN** `password --length 3 --no-require-each` is run
- **THEN** it exits with status 0 and stdout is one line of exactly 3 characters

### Requirement: Character exclusions never silently weaken the alphabet
`--exclude CHARS` SHALL remove the given characters from the active alphabet, and `--exclude-ambiguous` SHALL remove `0`, `O`, `o`, `1`, `l`, `I` and `|`. If exclusions leave any enabled class empty, or leave fewer than two characters in the active alphabet, the generator SHALL exit with status 2 instead of generating from the reduced set.

#### Scenario: Ambiguous characters excluded
- **WHEN** `password --exclude-ambiguous` is run 1,000 times
- **THEN** no output contains any of `0`, `O`, `o`, `1`, `l`, `I`, `|`

#### Scenario: Exclusion empties a class
- **WHEN** `password --classes lower,digits --exclude 0123456789` is run
- **THEN** it exits with status 2 and stderr names the emptied class

### Requirement: Exact entropy reporting
The generator SHALL report password entropy in bits as the base-2 logarithm of the number of distinct passwords the supplied options can produce, accounting for the class requirement. When that figure is below 128 bits, the strength SKILL.md requires of any secret, it SHALL add a warning on stderr and SHALL still exit with status 0.

#### Scenario: Default entropy
- **WHEN** `password` is run with default options
- **THEN** the reported entropy is between 150.0 and 150.5 bits and no warning is emitted

#### Scenario: Low-entropy request
- **WHEN** `password --classes digits --length 6` is run
- **THEN** the reported entropy is 19.9 bits, stderr carries a low-entropy warning, and the exit status is 0

#### Scenario: Warning threshold
- **WHEN** `password --classes lower,upper,digits --no-require-each` is run with `--length 21` (125.0 bits) and with `--length 22` (131.0 bits)
- **THEN** the first run carries a low-entropy warning and the second does not

### Requirement: Multiple independent passwords
`--count N` (default 1, range 1 to 100) SHALL produce N independently generated passwords, one per line.

#### Scenario: Several passwords
- **WHEN** `password --count 5` is run
- **THEN** stdout is five lines of 24 characters each and no two lines are equal

#### Scenario: Count out of range
- **WHEN** `password --count 0` or `password --count 101` is run
- **THEN** it exits with status 2 and emits no value
