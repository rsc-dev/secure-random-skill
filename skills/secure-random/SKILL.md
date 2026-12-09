---
name: secure-random
description: Use when a session needs a random or unpredictable value - a password, API key, token, secret, salt, nonce, encryption or signing key, PIN, random number, dice roll, random pick or shuffle - or when about to type a random-looking value or improvise a random one-liner.
compatibility: Requires python3 3.9 or newer. The --out file sink requires a POSIX system (Linux, macOS).
---

# Secure Random

## Overview

Every random value in a session comes from the bundled generator, which reads the OS CSPRNG. A value the model writes is predictable, not random. A secret printed in the conversation is sent to the model provider and stored in the transcript, so decide how a secret will be delivered before generating it.

## Generating

Each line is a complete command. If a path still shows a `${...}` placeholder, replace the placeholder with this skill's base directory. Keep `-I`: it stops environment variables and stray modules from changing what Python loads.

```bash
# 32 bytes: symmetric key, API token, signing secret (hex; --encoding base64url for URL-safe)
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" bytes 32
# 16 bytes: salt
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" bytes 16
# Password: 24 characters, all four classes
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" password
# Password for a destination that rejects symbols, or that sits inside a URL
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" password --classes lower,upper,digits
# PIN
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" password --classes digits --length 6
# Number from 1 to 10; to pick one of N items use --max N
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" int --min 1 --max 10
# Shuffle 5 items: prints 1..5 in random order; arrange the items in that order
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" int --min 1 --max 5 --count 5 --unique
```

More options (`--length`, `--symbols`, `--exclude`, `--exclude-ambiguous`, `--count`): add `--help`.

Stdout carries only the value. One JSON line reports `entropy_bits` per value (on stderr, or on stdout with `--out`). Use at least 128 bits for any secret, and pass a low-entropy warning on to the user.

## Delivering a secret

Choose by where the value must end up:

| Situation | Action |
|---|---|
| A file, or a command that reads stdin, will hold it | Redirect or pipe it there; report the location, not the value |
| The user must copy it somewhere themselves | Write it with `--out`; give the path and say to delete the file once stored |
| The user asks to see it | Print it and say it is now in the session transcript |
| It is not a secret (number, pick, shuffle) | Print it |

```bash
printf 'SECRET_KEY=%s\n' "$(python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" bytes 32)" >> .env
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" bytes 32 | gh secret set SIGNING_KEY
python3 -I "${CLAUDE_SKILL_DIR}/scripts/secure_random.py" password --out ~/db-password.txt
```

`--out` creates a new file with mode 0600 and no trailing newline, and refuses to overwrite. Never read a secret back to check it: verify by size or count (`wc -c`, `grep -c '^SECRET_KEY=' .env`).

Before writing a secret inside a git work tree, run `git check-ignore -q <path>`. If the path is not ignored, do not write there yet: add it to `.gitignore` when the file is untracked, otherwise ask the user.

## Rules

- Never type a random-looking value yourself, and never use `$RANDOM`, `random.random()`, `Math.random()` or the clock, however small the request. An obvious placeholder such as `<your-secret-key>` is fine in documentation and never as a real credential.
- Use each value exactly as generated and for one purpose. If it does not fit a constraint, generate again with different options; never trim, re-case or derive from it.
- Never copy a secret into notes, memory, commit messages, logs or tracked source files.
- If the generator fails or cannot run, report the error and give no value. Another source is the user's choice, not yours.
- Program code that needs randomness at run time calls the language CSPRNG (`secrets`, `crypto.randomBytes`, `crypto/rand`, `SecureRandom`). Never embed a generated secret in code.
