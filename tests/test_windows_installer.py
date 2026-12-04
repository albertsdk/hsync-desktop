# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Guard for the Windows platform floor promised by the docs and the installer.

The frozen bundle runs on the PySide6/Qt wheel, which supports Windows 10 1809
(build 17763) or later and Windows 11 on x86_64 only; no Arm64 artifact is
published. The Windows installer must refuse everything below that floor, and
the user docs must state the same floor, so the promise and the enforced check
cannot drift apart.

Consumers: hsync-desktop maintainers (drift guard).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ISS = ROOT / "packaging" / "windows" / "hsync-desktop.iss"
COMPILE = ROOT / "compile.sh"
WINDOWS_GUIDE = ROOT / "docs" / "getting-started-windows.md"
GETTING_STARTED = ROOT / "docs" / "getting-started.md"
BINARY_GUIDE = ROOT / "docs" / "getting-started-binary.md"
SOURCE_GUIDE = ROOT / "docs" / "getting-started-source.md"

# Windows 10 version 1809, the oldest release Qt 6.x supports.
MIN_WINDOWS_VERSION = "10.0.17763"


def _setup_value(name: str) -> str:
    """Return the raw value of a ``[Setup]`` directive in the Inno Setup script."""
    match = re.search(rf"^{name}=(.+)$", ISS.read_text(encoding="utf-8"), re.MULTILINE)
    assert match is not None, f"{name} is missing from {ISS}"
    return match.group(1).strip()


def _code_section() -> str:
    """Return the ``[Code]`` section (the Pascal script) of the installer."""
    text = ISS.read_text(encoding="utf-8")
    assert "[Code]" in text, f"the installer has no [Code] section: {ISS}"
    return text.split("[Code]", 1)[1]


def test_installer_refuses_windows_below_the_qt_floor():
    assert _setup_value("MinVersion") == MIN_WINDOWS_VERSION


def test_uninstall_removes_the_autostart_value():
    """The runtime HKCU Run value must not outlive the uninstalled executable."""
    from hsync_desktop import autostart

    text = ISS.read_text(encoding="utf-8")
    registry = text.split("[Registry]", 1)[1].split("\n[", 1)[0]
    assert autostart._WINDOWS_RUN_KEY in registry
    assert f'ValueName: "{autostart._WINDOWS_RUN_VALUE}"' in registry
    assert "uninsdeletevalue" in registry
    assert "dontcreatekey" in registry


def test_installer_refuses_arm64():
    architectures = _setup_value("ArchitecturesAllowed")
    assert "x64compatible" in architectures
    assert "not arm64" in architectures


@pytest.mark.parametrize(
    "doc",
    [WINDOWS_GUIDE, GETTING_STARTED, BINARY_GUIDE, SOURCE_GUIDE],
    ids=["windows-installer", "getting-started", "standalone-binary", "from-source"],
)
def test_user_docs_state_the_supported_windows_versions(doc):
    text = doc.read_text(encoding="utf-8")
    assert "1809" in text
    assert "Windows 11" in text


@pytest.mark.parametrize(
    "doc",
    [WINDOWS_GUIDE, GETTING_STARTED, SOURCE_GUIDE],
    ids=["windows-installer", "getting-started", "from-source"],
)
def test_user_docs_state_that_only_x64_is_published(doc):
    assert "x64" in doc.read_text(encoding="utf-8")


def test_installer_terminates_a_running_instance_instead_of_asking_it():
    """A close request can never release the executable.

    Closing the window only hides it to the tray
    (``hsync_desktop/main_window/lifecycle.py::LifecycleMixin.closeEvent``), so the
    Restart Manager cannot terminate the process and Setup loops forever on its
    "file in use" prompt. The installer must kill it instead, on install and on
    uninstall.
    """
    assert _setup_value("CloseApplications") == "no"
    assert _setup_value("RestartApplications") == "no"

    code = _code_section()
    assert "'/F /T /IM {#AppExeName}'" in code, "the installer must taskkill the app"
    # PyInstaller onefile runs a bootloader plus the app it spawns: both carry
    # the image name and exit asynchronously, so a single call is not enough.
    assert "ResultCode <> 0" in code, "the taskkill loop must stop when nothing is left"
    assert "CurStepChanged" in code and "ssInstall" in code
    assert "CurUninstallStepChanged" in code and "usUninstall" in code


def test_installer_kills_the_binary_that_compile_sh_builds():
    """A rename of ``compile.sh::APP_NAME`` must not leave the kill path stale."""
    match = re.search(
        r'^readonly APP_NAME="([^"]+)"', COMPILE.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert match is not None, f"APP_NAME not found in {COMPILE}"
    define = re.search(
        r'^#define AppExeName "([^"]+)"', ISS.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert define is not None, f"AppExeName is missing from {ISS}"
    assert define.group(1) == f"{match.group(1)}.exe"


def test_windows_guide_states_that_upgrading_stops_the_running_app():
    """The force-kill interrupts an in-flight transfer: the guide must say so."""
    assert "hidden in the tray" in WINDOWS_GUIDE.read_text(encoding="utf-8")
