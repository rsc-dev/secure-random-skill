"""The release archive: what it holds, that it is reproducible, and that it works unpacked."""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

import build_package as bp
import pytest
from conftest import REPO_ROOT, SKILL_DIR

# Archive member -> (source file, mode recorded in the archive).
MEMBERS = {
    "secure-random/LICENSE": (REPO_ROOT / "LICENSE", 0o644),
    "secure-random/SKILL.md": (SKILL_DIR / "SKILL.md", 0o644),
    "secure-random/scripts/secure_random.py": (SKILL_DIR / "scripts" / "secure_random.py", 0o755),
}
GENERATOR = "secure-random/scripts/secure_random.py"


@pytest.fixture
def archive() -> Iterator[zipfile.ZipFile]:
    with zipfile.ZipFile(io.BytesIO(bp.archive_bytes())) as opened:
        yield opened


def test_archive_holds_one_skill_folder_and_nothing_else(archive: zipfile.ZipFile) -> None:
    assert archive.namelist() == sorted(MEMBERS)


def test_every_file_of_the_skill_is_packaged() -> None:
    # Together with the test above: the archive is the skill directory plus the licence.
    on_disk = {
        path.relative_to(SKILL_DIR.parent).as_posix()
        for path in SKILL_DIR.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    assert on_disk == set(MEMBERS) - {"secure-random/LICENSE"}


@pytest.mark.parametrize("name", sorted(MEMBERS))
def test_member_is_byte_identical_to_its_source(archive: zipfile.ZipFile, name: str) -> None:
    source, _ = MEMBERS[name]
    assert archive.read(name) == source.read_bytes()


@pytest.mark.parametrize("name", sorted(MEMBERS))
def test_member_metadata_is_fixed(archive: zipfile.ZipFile, name: str) -> None:
    info = archive.getinfo(name)
    _, mode = MEMBERS[name]
    assert info.create_system == 3  # Unix: the high half of external_attr is a file mode
    assert stat.S_ISREG(info.external_attr >> 16)
    assert stat.S_IMODE(info.external_attr >> 16) == mode
    assert info.date_time == (1980, 1, 1, 0, 0, 0)
    # Stored, not deflated: compressed bytes differ between zlib builds.
    assert info.compress_type == zipfile.ZIP_STORED


def test_archive_depends_only_on_file_contents(tmp_path: Path) -> None:
    for source, _ in MEMBERS.values():
        copy = tmp_path / source.relative_to(REPO_ROOT)
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(source.read_bytes())
        copy.chmod(0o600)
        os.utime(copy, (0, 0))
    assert bp.archive_bytes(tmp_path) == bp.archive_bytes()


def test_a_stray_file_in_the_skill_directory_stops_the_build(tmp_path: Path) -> None:
    for source, _ in MEMBERS.values():
        copy = tmp_path / source.relative_to(REPO_ROOT)
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(source.read_bytes())
    (tmp_path / "skills" / "secure-random" / "notes.txt").write_text("left behind\n")
    with pytest.raises(SystemExit, match=r"notes\.txt"):
        bp.archive_bytes(tmp_path)


def test_unpacked_generator_runs_isolated(archive: zipfile.ZipFile, tmp_path: Path) -> None:
    archive.extractall(tmp_path)
    done = subprocess.run(
        [sys.executable, "-I", "-S", str(tmp_path / GENERATOR), "bytes", "16"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert re.fullmatch(r"[0-9a-f]{32}\n", done.stdout)


def test_unzip_restores_the_recorded_modes(tmp_path: Path) -> None:
    if shutil.which("unzip") is None:
        pytest.skip("unzip is not installed")
    path = bp.build(tmp_path, "1.2.3")
    done = subprocess.run(
        ["sh", "-c", 'umask 022; unzip -q "$1" -d "$2"', "sh", str(path), str(tmp_path / "out")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    for name, (_, mode) in MEMBERS.items():
        assert stat.S_IMODE((tmp_path / "out" / name).stat().st_mode) == mode


def test_build_writes_the_archive_and_a_checksum_file(tmp_path: Path) -> None:
    path = bp.build(tmp_path, "1.2.3")
    assert path == tmp_path / "secure-random-1.2.3.zip"
    assert path.read_bytes() == bp.archive_bytes()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    # The format `sha256sum -c` and `shasum -a 256 -c` read.
    checksum = tmp_path / "secure-random-1.2.3.zip.sha256"
    assert checksum.read_text() == f"{digest}  secure-random-1.2.3.zip\n"


def test_version_comes_from_pyproject_and_matches_skill_md() -> None:
    version = bp.project_version()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert f'version = "{version}"' in (REPO_ROOT / "pyproject.toml").read_text()
    stamped = re.search(
        r'^metadata:\n  version: "([^"]+)"$', (SKILL_DIR / "SKILL.md").read_text(), re.MULTILINE
    )
    assert stamped is not None and stamped.group(1) == version


def test_command_line_builds_the_current_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bp.main(["--out", str(tmp_path)]) == 0
    path = tmp_path / f"secure-random-{bp.project_version()}.zip"
    assert path.is_file()
    printed = capsys.readouterr().out
    assert str(path) in printed
    assert hashlib.sha256(path.read_bytes()).hexdigest() in printed
