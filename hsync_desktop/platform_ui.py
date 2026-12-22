# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Which platform conventions the GUI follows.

Windows and macOS ship a native Qt style (``windows11``/``windowsvista``,
``macos``) that already follows the system palette, accent and light/dark
scheme, so the app keeps it and styles only its own widgets. Linux runs Fusion
under the hardened ``generic`` platform theme (``main.py::_harden_linux_gsettings``)
and gets the app's full palette and stylesheet.
"""

from __future__ import annotations

import sys

_NATIVE_STYLE_PLATFORMS = ("win32", "darwin")


def _platform(platform: str | None) -> str:
    return sys.platform if platform is None else platform


def uses_native_style(platform: str | None = None) -> bool:
    """Whether the platform's own Qt style and palette are kept."""
    return _platform(platform) in _NATIVE_STYLE_PLATFORMS


def uses_native_menu_bar(platform: str | None = None) -> bool:
    """Whether the menus go in the system menu bar (macOS only).

    Elsewhere the in-window bar is kept so Alt mnemonics work on GNOME/Ubuntu,
    where a global menu would swallow them.
    """
    return _platform(platform) == "darwin"


def uses_desktop_portal(platform: str | None = None) -> bool:
    """Whether notifications go through the XDG desktop portal (not Windows/macOS).

    There the tray icon is optional (GNOME on Wayland has no tray host without
    an extension), so it cannot be the only way a notification reaches the user.
    """
    return _platform(platform) not in _NATIVE_STYLE_PLATFORMS
