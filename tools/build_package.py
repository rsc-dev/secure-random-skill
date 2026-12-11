#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the release archive of the skill: ``secure-random-<version>.zip`` and its SHA-256.

The archive holds one folder, ``secure-random/``, with ``SKILL.md``, the generator and the
licence. It depends only on the contents of those files: entry order, timestamps and modes
are fixed and nothing is compressed, so the same sources give the same bytes on any
machine and anyone can rebuild a release to check it.

Usage: ``python3 tools/build_package.py [--out DIR]`` (default ``dist/``).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "secure-random"
SKILL_PATH = Path("skills") / SKILL_NAME
# The earliest time a zip entry can carry.
FIXED_TIME = (1980, 1, 1, 0, 0, 0)
UNIX = 3
REGULAR_FILE = 0o100000


class Member(NamedTuple):
    name: str  # path inside the archive
    source: Path  # path relative to the repository root
    mode: int


MEMBERS = (
    Member(f"{SKILL_NAME}/LICENSE", Path("LICENSE"), 0o644),
    Member(f"{SKILL_NAME}/SKILL.md", SKILL_PATH / "SKILL.md", 0o644),
    Member(
        f"{SKILL_NAME}/scripts/secure_random.py",
        SKILL_PATH / "scripts" / "secure_random.py",
        0o755,
    ),
)


def project_version(root: Path = ROOT) -> str:
    text = (root / "pyproject.toml").read_text()
    match = re.search(r'^\[project\]\n(?:[^\[\n].*\n|\n)*?version = "([^"]+)"', text, re.MULTILINE)
    if match is None:
        raise SystemExit("no [project] version in pyproject.toml")
    return match.group(1)


def unlisted_files(root: Path) -> list[str]:
    """Files in the skill directory that MEMBERS does not name."""
    listed = {member.source for member in MEMBERS}
    return sorted(
        path.relative_to(root).as_posix()
        for path in (root / SKILL_PATH).rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and path.relative_to(root) not in listed
    )


def entry(member: Member) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(member.name, date_time=FIXED_TIME)
    info.create_system = UNIX
    info.external_attr = (REGULAR_FILE | member.mode) << 16
    info.compress_type = zipfile.ZIP_STORED
    return info


def archive_bytes(root: Path = ROOT) -> bytes:
    # Refuse to guess: a file nobody listed is either missing from the package or should
    # not be in the skill directory.
    stray = unlisted_files(root)
    if stray:
        raise SystemExit(f"not in the package list: {', '.join(stray)}")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for member in sorted(MEMBERS):
            archive.writestr(entry(member), (root / member.source).read_bytes())
    return buffer.getvalue()


def build(out_dir: Path, version: str, root: Path = ROOT) -> Path:
    """Write the archive and its checksum file to ``out_dir``; return the archive's path."""
    data = archive_bytes(root)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{SKILL_NAME}-{version}.zip"
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n")
    return path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the release archive of the skill.")
    parser.add_argument("--out", type=Path, default=ROOT / "dist", help="output directory")
    args = parser.parse_args(argv)
    path = build(args.out, project_version())
    print(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
