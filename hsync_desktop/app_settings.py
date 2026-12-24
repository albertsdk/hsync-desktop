# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Application ``QSettings`` access shared by the GUI and the engine launcher.

Keys read from many modules get one typed getter here, so their default is
stated once: two read sites with different literal defaults make the window and
the engine arguments disagree on a fresh install. Kept free of widget imports so
``engine/``, the wizard and the trust store can use it without import cycles.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings

from hsync_desktop.config import DEFAULT_P2P_ENABLED, SETTINGS_APP, SETTINGS_ORG
from hsync_desktop.crypto import SettingsLike


def app_settings() -> QSettings:
    """Return the application settings store."""
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


def is_p2p_enabled(settings: SettingsLike | None = None) -> bool:
    """Return whether direct (p2p) mode is selected; a fresh install defaults to it."""
    s = app_settings() if settings is None else settings
    return bool(s.value("p2p/enabled", DEFAULT_P2P_ENABLED, bool))
