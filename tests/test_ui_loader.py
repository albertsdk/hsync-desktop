# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Packaging checks for the Qt Designer files bundled with the app."""

import xml.etree.ElementTree as ET

import pytest

from hsync_desktop.ui.loader import UI_DIR

REQUIRED_UI_FILES = (
    "about_dialog.ui",
    "api_key_dialog.ui",
    "bandwidth_dialog.ui",
    "file_panel.ui",
    "main_window.ui",
    "p2p_key_dialog.ui",
    "preview_summary_dialog.ui",
    "settings_dialog.ui",
    "splash_screen.ui",
)


@pytest.mark.parametrize("filename", REQUIRED_UI_FILES)
def test_required_ui_file_is_valid_designer_xml(filename):
    path = UI_DIR / filename
    assert path.is_file(), f"missing bundled UI file: {filename}"
    assert path.stat().st_size > 0, f"{filename} is empty"
    root = ET.parse(path).getroot()
    assert root.tag == "ui"
