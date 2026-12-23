# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.platform_ui."""

import pytest

from hsync_desktop import platform_ui
from hsync_desktop.i18n import tr
from hsync_desktop.platform_ui import (
    preferences_entry,
    quit_entry,
    system_theme_label_key,
    uses_desktop_portal,
    uses_native_menu_bar,
    uses_native_style,
)


@pytest.mark.parametrize(
    ("platform", "native"), [("win32", True), ("darwin", True), ("linux", False)]
)
def test_native_style_platforms(platform, native):
    assert uses_native_style(platform) is native


@pytest.mark.parametrize(
    ("platform", "native"), [("darwin", True), ("win32", False), ("linux", False)]
)
def test_only_macos_uses_the_system_menu_bar(platform, native):
    assert uses_native_menu_bar(platform) is native


@pytest.mark.parametrize(
    ("platform", "portal"),
    [("linux", True), ("freebsd14", True), ("win32", False), ("darwin", False)],
)
def test_notifications_use_the_portal_where_a_tray_is_optional(platform, portal):
    assert uses_desktop_portal(platform) is portal


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("GNOME", platform_ui.GNOME),
        ("ubuntu:GNOME", platform_ui.GNOME),
        ("KDE", platform_ui.KDE),
        ("XFCE", ""),
        ("", ""),
    ],
)
def test_the_desktop_comes_from_xdg_current_desktop(monkeypatch, value, expected):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", value)
    assert platform_ui.desktop() == expected


@pytest.mark.parametrize(
    ("platform", "desktop", "label", "title", "menu", "shortcut"),
    [
        ("darwin", "", "Settings…", "", "application", "Ctrl+,"),
        ("win32", "", "Settings", "Settings", "file", "Ctrl+,"),
        ("linux", "kde", "Configure HSYNC…", "Configure HSYNC", "settings", "Ctrl+Shift+,"),
        ("linux", "gnome", "Preferences", "Preferences", "file", "Ctrl+,"),
        ("linux", "", "Preferences", "Preferences", "file", "Ctrl+,"),
    ],
)
def test_the_preferences_entry_follows_the_platform(
    platform, desktop, label, title, menu, shortcut
):
    entry = preferences_entry(platform, desktop)
    assert tr(entry.label_key) == label
    assert (tr(entry.title_key) if entry.title_key else "") == title
    assert entry.menu == menu
    assert entry.shortcut == shortcut


@pytest.mark.parametrize(
    ("platform", "label"),
    [("win32", "Use system setting"), ("darwin", "Auto"), ("linux", "System default")],
)
def test_the_system_theme_option_uses_the_platform_wording(platform, label):
    assert tr(system_theme_label_key(platform)) == label


@pytest.mark.parametrize(
    ("platform", "label", "shortcut"),
    [("win32", "Exit", False), ("darwin", "Quit", True), ("linux", "Quit", True)],
)
def test_the_quit_entry_follows_the_platform(platform, label, shortcut):
    entry = quit_entry(platform)
    assert tr(entry.label_key) == label
    assert entry.has_shortcut is shortcut
