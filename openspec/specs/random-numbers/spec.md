# random-numbers Specification

## Purpose

Generating uniform integers in an inclusive range, independently or without replacement.

## Requirements

### Requirement: Uniform integer in an inclusive range
The `int --min A --max B` subcommand SHALL output an integer uniformly distributed over the inclusive range A to B, printed in base 10. Both bounds SHALL be required, MAY be negative, and SHALL each lie within ±2^4096. A SHALL be less than or equal to B.

#### Scenario: Small range
- **WHEN** `int --min 1 --max 6` is run 1,000 times
- **THEN** every output is an integer from 1 to 6 and each of the six values occurs at least once

#### Scenario: Negative and wide ranges
- **WHEN** `int --min -5 --max 5` and `int --min 0 --max 115792089237316195423570985008687907853269984665640564039457584007913129639935` are run
- **THEN** each exits with status 0 and outputs an integer inside its range

#### Scenario: Degenerate range
- **WHEN** `int --min 7 --max 7` is run
- **THEN** stdout is `7` and the exit status is 0

#### Scenario: Invalid bounds
- **WHEN** `int` is run with `--min 6 --max 1`, with a bound omitted, with a non-integer bound, or with a bound beyond ±2^4096
- **THEN** it exits with status 2 and emits no value

### Requirement: Multiple independent integers
`--count N` (default 1, range 1 to 10,000) SHALL produce N integers drawn independently with replacement, one per line.

#### Scenario: Several draws
- **WHEN** `int --min 1 --max 100 --count 50` is run
- **THEN** stdout is 50 lines, each an integer from 1 to 100

#### Scenario: Count out of range
- **WHEN** `int --min 1 --max 6 --count 0` or `--count 10001` is run
- **THEN** it exits with status 2 and emits no value

### Requirement: Unique sampling
With `--unique`, the N outputs SHALL be distinct and SHALL be uniformly distributed over all ordered selections of N values from the range without replacement. Requesting more values than the range contains SHALL be rejected. Sampling SHALL NOT materialise the range in memory.

#### Scenario: Full-range sample is a permutation
- **WHEN** `int --min 0 --max 9 --count 10 --unique` is run
- **THEN** stdout is ten lines containing each integer from 0 to 9 exactly once

#### Scenario: Permutations are uniform
- **WHEN** `int --min 1 --max 3 --count 3 --unique` is run 60,000 times
- **THEN** a chi-square goodness-of-fit test over the six possible orderings does not reject at significance level 1e-6

#### Scenario: Count exceeds range size
- **WHEN** `int --min 1 --max 5 --count 6 --unique` is run
- **THEN** it exits with status 2 and stderr states that the range holds only 5 values

#### Scenario: Sparse sample from a huge range
- **WHEN** `int --min 0 --max 340282366920938463463374607431768211455 --count 5 --unique` is run
- **THEN** it exits with status 0 within one second and outputs five distinct integers inside the range
