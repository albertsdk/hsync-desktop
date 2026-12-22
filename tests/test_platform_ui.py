# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.platform_ui."""

import pytest

from hsync_desktop.platform_ui import (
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
