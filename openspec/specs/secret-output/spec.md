# secret-output Specification

## Purpose

How generated values leave the generator process: the stdout contract, file sink semantics, the metadata line and the exit status.

## Requirements

### Requirement: Value-only stdout
Without `--out`, stdout SHALL contain only the generated value or values, one per line, each terminated by a single newline. Diagnostics, warnings and metadata SHALL go to stderr. When stderr is closed or cannot be written they SHALL be dropped: they SHALL NOT appear on stdout and SHALL NOT turn a delivered value into a failure.

#### Scenario: Command substitution
- **WHEN** a shell evaluates `$(secure_random.py bytes 16)`
- **THEN** the captured string is exactly 32 hexadecimal characters with no other text

#### Scenario: Stream separation
- **WHEN** `password --classes digits --length 6` is run and stdout and stderr are captured separately
- **THEN** stdout holds only the six digits and a newline, and the low-entropy warning appears only on stderr

#### Scenario: Stderr is closed
- **WHEN** `password --classes digits --length 6` is run with file descriptor 2 closed
- **THEN** stdout holds only the six digits and a newline, and the exit status is 0

#### Scenario: Diagnostic with stderr closed
- **WHEN** `bytes 0` is run with file descriptor 2 closed
- **THEN** the exit status is 2 and stdout is empty

#### Scenario: Stderr is a closed pipe
- **WHEN** `bytes 16` is run with stderr connected to a pipe whose reader has gone
- **THEN** stdout holds the value and the exit status is 0

### Requirement: File sink keeps the value off both streams
`--out PATH` SHALL be available on `bytes` and `password`. With it, the value SHALL be written to PATH and SHALL NOT appear on stdout or stderr. `--out` combined with `--count` greater than 1 SHALL be rejected.

#### Scenario: Value absent from streams
- **WHEN** `password --out secret.txt` is run and both streams are captured
- **THEN** neither stream contains the contents of `secret.txt`

#### Scenario: Several values to one file
- **WHEN** `password --count 2 --out secret.txt` is run
- **THEN** it exits with status 2 and `secret.txt` does not exist

### Requirement: Exclusive creation with owner-only permissions
The output file SHALL be created with exclusive-create, no-follow semantics and permissions no broader than owner read and write (0600), whatever the process umask. The generator SHALL refuse to write when PATH already exists as a file, directory or symlink (including a dangling symlink) and SHALL leave the existing entry and any symlink target unmodified. It SHALL NOT create missing parent directories.

#### Scenario: New file under a permissive umask
- **WHEN** `bytes 32 --out key.hex` is run with umask 000
- **THEN** `key.hex` exists with mode 0600

#### Scenario: Existing file
- **WHEN** `bytes 32 --out key.hex` is run and `key.hex` already exists
- **THEN** it exits with status 1 and the existing file's content and mode are unchanged

#### Scenario: Symlink at the target path
- **WHEN** `bytes 32 --out link` is run and `link` is a symlink to `victim.txt`
- **THEN** it exits with status 1 and `victim.txt` is unchanged, or still absent if the link was dangling

#### Scenario: Missing parent directory
- **WHEN** `bytes 32 --out missing/key.hex` is run and `missing/` does not exist
- **THEN** it exits with status 1 and no directory is created

### Requirement: File content is exactly the value
The file SHALL contain exactly the generated value: the unencoded bytes for the `raw` encoding, otherwise the ASCII text with no trailing newline.

#### Scenario: Text value
- **WHEN** `password --length 24 --out pw.txt` is run
- **THEN** `pw.txt` is exactly 24 bytes long

#### Scenario: Hex value
- **WHEN** `bytes 32 --out key.hex` is run
- **THEN** `key.hex` is exactly 64 bytes long and contains no newline

### Requirement: One metadata line that never contains the value
Every successful invocation with a usable destination for it SHALL emit exactly one metadata line as a single-line JSON object with at least `kind`, `count` and `entropy_bits` (per value). It SHALL go to stderr in stdout mode. In `--out` mode it SHALL go to stdout and additionally carry `out` (the path) and `bytes_written`. The metadata SHALL NOT contain the value or any part of it.

#### Scenario: Metadata in stdout mode
- **WHEN** `bytes 32` is run
- **THEN** stderr holds one JSON line with `kind` equal to `bytes`, `count` equal to 1 and `entropy_bits` equal to 256

#### Scenario: Metadata in file mode
- **WHEN** `bytes 32 --out key.hex` is run
- **THEN** stdout is one JSON line whose `out` is `key.hex` and whose `bytes_written` is 64, and stderr is empty

### Requirement: No partial output on failure
On any failure the generator SHALL write no value to stdout and SHALL remove any output file created by the failing invocation. A stdout that is closed, missing or broken SHALL be a runtime failure reported as a one-line diagnostic, not a traceback.

#### Scenario: Write failure
- **WHEN** writing to the newly created output file raises an I/O error
- **THEN** the file is removed, stdout is empty, and the exit status is 1

#### Scenario: Stdout is unusable
- **WHEN** `bytes 16` is run with file descriptor 1 closed, or with stdout connected to a pipe whose reader has gone
- **THEN** the exit status is 1 and stderr carries a one-line diagnostic with no traceback

#### Scenario: File written but result cannot be reported
- **WHEN** `bytes 32 --out key.hex` is run with file descriptor 1 closed
- **THEN** the exit status is 1, `key.hex` does not exist, and stderr carries a one-line diagnostic with no traceback

### Requirement: Exit status contract
The generator SHALL exit with status 0 on success, 2 on invalid usage (unknown options, out-of-range or inconsistent arguments), and 1 on runtime failure (entropy source, filesystem, unsupported interpreter or platform).

#### Scenario: Invalid usage
- **WHEN** an unknown subcommand or option is supplied
- **THEN** the exit status is 2 and stdout is empty

#### Scenario: Runtime failure
- **WHEN** `--out` targets an existing path
- **THEN** the exit status is 1 and stdout is empty

### Requirement: File sink refuses platforms without POSIX permissions
On a platform where owner-only permissions cannot be enforced through POSIX mode bits, `--out` SHALL fail with status 1 and a diagnostic instead of writing an unprotected file. Stdout mode SHALL remain available.

#### Scenario: Non-POSIX platform
- **WHEN** `bytes 32 --out key.hex` is run where `os.name` is not `posix`
- **THEN** it exits with status 1, stderr states that `--out` requires a POSIX system, and `key.hex` does not exist
