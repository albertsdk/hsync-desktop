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

import os
import sys
from dataclasses import dataclass

_NATIVE_STYLE_PLATFORMS = ("win32", "darwin")

MACOS = "macos"
WINDOWS = "windows"
KDE = "kde"
GNOME = "gnome"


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


def desktop() -> str:
    """Classify the Linux/BSD desktop from ``XDG_CURRENT_DESKTOP``: gnome, kde or ""."""
    value = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if any(name in value for name in ("gnome", "unity", "ubuntu")):
        return GNOME
    if any(name in value for name in (KDE, "plasma")):
        return KDE
    return ""


def family(platform: str | None = None, desktop_name: str | None = None) -> str:
    """The guideline family the menus follow: macos, windows, kde or gnome.

    Desktops other than KDE Plasma follow the GNOME conventions.
    """
    current = _platform(platform)
    if current == "darwin":
        return MACOS
    if current == "win32":
        return WINDOWS
    name = desktop() if desktop_name is None else desktop_name
    return KDE if name == KDE else GNOME


@dataclass(frozen=True)
class PreferencesEntry:
    """Where the application preferences open from, and how they are named.

    ``menu`` is ``file``, ``settings`` (a Settings menu before Help) or
    ``application`` (the macOS application menu, reached through
    ``QAction.MenuRole.PreferencesRole``). ``title_key`` is ``""`` where the
    window title is the name of the visible page (macOS). ``shortcut`` is used
    where ``QKeySequence.StandardKey.Preferences`` binds nothing.
    """

    label_key: str
    title_key: str
    menu: str
    shortcut: str


_PREFERENCES_ENTRIES = {
    MACOS: PreferencesEntry("menu.preferences.macos", "", "application", "Ctrl+,"),
    WINDOWS: PreferencesEntry(
        "menu.preferences.windows", "menu.preferences.windows_title", "file", "Ctrl+,"
    ),
    KDE: PreferencesEntry(
        "menu.preferences.kde", "menu.preferences.kde_title", "settings", "Ctrl+Shift+,"
    ),
    GNOME: PreferencesEntry(
        "menu.preferences.gnome", "menu.preferences.gnome_title", "file", "Ctrl+,"
    ),
}


def preferences_entry(
    platform: str | None = None, desktop_name: str | None = None
) -> PreferencesEntry:
    """The Preferences entry of the current platform (macOS Settings, KDE Configure…)."""
    return _PREFERENCES_ENTRIES[family(platform, desktop_name)]


def system_theme_label_key(platform: str | None = None) -> str:
    """The i18n key of the theme option that follows the system scheme."""
    current = _platform(platform)
    if current == "win32":
        return "settings.theme_system.windows"
    if current == "darwin":
        return "settings.theme_system.macos"
    return "settings.theme_system.default"


@dataclass(frozen=True)
class QuitEntry:
    """The last File item: its label and whether it carries the Quit shortcut."""

    label_key: str
    has_shortcut: bool


def quit_entry(platform: str | None = None) -> QuitEntry:
    """Exit without a shortcut on Windows, Quit with ``StandardKey.Quit`` elsewhere."""
    if _platform(platform) == "win32":
        return QuitEntry("menu.file.exit", False)
    return QuitEntry("menu.file.quit", True)
