# random-bytes Specification

## Purpose

Generating a fixed number of random bytes and encoding them as hex, base64, base64url or raw output.

## Requirements

### Requirement: Generate a fixed number of random bytes
The `bytes <length>` subcommand SHALL generate exactly `length` bytes from the entropy source, where `length` is an integer from 1 to 1,048,576. Each invocation SHALL produce one value.

#### Scenario: Default invocation
- **WHEN** `bytes 32` is run
- **THEN** stdout is exactly 64 lowercase hexadecimal characters followed by a newline, and the exit status is 0

#### Scenario: Length out of range
- **WHEN** `bytes` is run with a length of `0`, `-1`, `1048577`, or `abc`
- **THEN** it exits with status 2 and emits no value

### Requirement: Selectable encoding
The `--encoding` option SHALL accept `hex` (default, lowercase), `base64` (standard alphabet, padded), `base64url` (URL-safe alphabet, unpadded) and `raw`. Decoding the output SHALL yield exactly `length` bytes.

#### Scenario: base64url output
- **WHEN** `bytes 32 --encoding base64url` is run
- **THEN** stdout contains none of `+`, `/`, `=` and decodes to exactly 32 bytes

#### Scenario: base64 output
- **WHEN** `bytes 16 --encoding base64` is run
- **THEN** stdout is a padded standard base64 string that decodes to exactly 16 bytes

### Requirement: Raw bytes go only to a file
The `raw` encoding SHALL be accepted only together with `--out`. The generator SHALL NOT write unencoded bytes to stdout.

#### Scenario: Raw without a file sink
- **WHEN** `bytes 32 --encoding raw` is run without `--out`
- **THEN** it exits with status 2 and emits no value

#### Scenario: Raw with a file sink
- **WHEN** `bytes 32 --encoding raw --out key.bin` is run
- **THEN** `key.bin` contains exactly 32 bytes

### Requirement: Large values require a file sink
A request for more than 4,096 bytes SHALL be accepted only together with `--out`.

#### Scenario: Large value to stdout
- **WHEN** `bytes 4097` is run without `--out`
- **THEN** it exits with status 2 and stderr states that `--out` is required above 4,096 bytes

#### Scenario: Boundary value to stdout
- **WHEN** `bytes 4096` is run without `--out`
- **THEN** it exits with status 0 and stdout is 8,192 hexadecimal characters followed by a newline
