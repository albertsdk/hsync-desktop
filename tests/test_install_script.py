# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the POSIX ``install.sh`` rendezvous.

The desktop app also ships a Windows installer (``tests/test_windows_installer.py``);
this module only covers the Unix script that release downloads.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SCRIPT = PROJECT_ROOT / "install.sh"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="POSIX install.sh; Windows uses the .exe installer",
)


def _restricted_bin(tmp_path: Path, names: tuple[str, ...]) -> Path:
    """A PATH dir holding only the given tools, so a real tool on the runner
    cannot leak into the "tool missing" tests."""
    bin_dir = tmp_path / "restricted-bin"
    bin_dir.mkdir(exist_ok=True)
    for name in names:
        real = shutil.which(name)
        if real is not None:
            (bin_dir / name).symlink_to(real)
    return bin_dir


def _run_installer(
    tmp_path: Path,
    *args: str,
    path_tools: tuple[str, ...] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if path_tools is not None:
        env["PATH"] = str(_restricted_bin(tmp_path, path_tools))
    return subprocess.run(
        [
            str(INSTALL_SCRIPT),
            "--install-dir",
            str(tmp_path / "installation"),
            "--bin-dir",
            str(tmp_path / "bin"),
            *args,
        ],
        cwd=PROJECT_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_help_has_no_runtime_dependencies(tmp_path: Path):
    result = subprocess.run(
        [str(INSTALL_SCRIPT), "--help"],
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)},
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "Install HSYNC Desktop" in result.stdout


def test_dry_run_creates_nothing(tmp_path: Path):
    result = _run_installer(tmp_path, "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Dry run" in result.stdout
    assert not (tmp_path / "installation").exists()


# --- Prerequisite guidance ---------------------------------------------------


def test_missing_curl_prints_hint(tmp_path: Path):
    result = _run_installer(tmp_path, path_tools=("bash", "sh", "uname"))

    assert result.returncode == 1
    assert "required command not found: curl" in result.stderr
    assert 'downloads the release archive with "curl"' in result.stderr
    assert "Then re-run:" in result.stderr
    assert "releases/latest/download/install.sh" in result.stderr


def test_missing_tar_prints_hint(tmp_path: Path):
    result = _run_installer(tmp_path, path_tools=("bash", "sh", "uname", "curl"))

    assert result.returncode == 1
    assert "required command not found: tar" in result.stderr
    assert 'extracts the release archive with "tar"' in result.stderr
    assert "Then re-run:" in result.stderr


def _release(tmp_path: Path, *, checksum: str | None) -> dict[str, str]:
    """A fake ``curl`` serving a one-file release and its ``SHA256SUMS``."""
    release = tmp_path / "release"
    payload = tmp_path / "payload" / "hsync-desktop"
    payload.mkdir(parents=True)
    (payload / "hsync-desktop").write_text("#!/bin/sh\n")
    release.mkdir()
    machine = os.uname().machine
    system = "darwin" if sys.platform == "darwin" else "linux"
    arch = "arm64" if machine in ("arm64", "aarch64") else "amd64"
    asset = f"hsync-desktop-1.0.0-{system}-{arch}.tar.gz"
    subprocess.run(
        ["tar", "-czf", str(release / asset), "-C", str(payload.parent), payload.name], check=True
    )
    if checksum is not None:
        digest = checksum or hashlib.sha256((release / asset).read_bytes()).hexdigest()
        (release / "SHA256SUMS").write_text(f"{digest}  {asset}\n")
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    curl.write_text(f'#!/bin/sh\nexec cp "{release}/$(basename "$2")" "$4"\n')
    curl.chmod(0o755)
    return {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "HOME": str(tmp_path)}


@pytest.mark.parametrize(("checksum", "installed"), [("", True), ("0" * 64, False), (None, False)])
def test_the_archive_is_installed_only_when_its_checksum_matches(
    tmp_path: Path, checksum: str | None, installed: bool
):
    env = _release(tmp_path, checksum=checksum)

    result = subprocess.run(
        [
            str(INSTALL_SCRIPT),
            "--version",
            "v1.0.0",
            "--install-dir",
            str(tmp_path / "installation"),
            "--bin-dir",
            str(tmp_path / "bin"),
        ],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert (result.returncode == 0) is installed, result.stderr
    assert (tmp_path / "installation" / "hsync-desktop").exists() is installed
