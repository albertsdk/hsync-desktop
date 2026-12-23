#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso
"""Capture the Shares, Preferences and tray-menu screenshots of docs/assets/screens.

The windows are built offscreen on a throwaway configuration (English, Light
theme) holding only sample data: the active share ``my-share`` in Direct mode
(group ``my-group``, search server ``rdv.example.net``, folder
``/home/user/Documents``) and ``photos`` in Server mode (``my-nas:9753``). The
engine is never started, and the real configuration is never read.

    cd hsync-desktop
    .venv/bin/python scripts/dev/capture_settings.py
    .venv/bin/python scripts/dev/capture_settings.py --out /tmp/screens 05-settings-sync.png

With file names, only those captures are written.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_main_window import isolate

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "docs" / "assets" / "screens"
DOCUMENTS = "/home/user/Documents"
PICTURES = "/home/user/Pictures"


def configure() -> tuple[str, str]:
    """Write the sample shares; return the ids of ``my-share`` and ``photos``."""
    from PySide6.QtCore import QSettings

    from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG
    from hsync_desktop.shares.store import ShareStore

    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    for key, value in {
        "appearance/language": "en",
        "appearance/theme": "light",
        "path/local": DOCUMENTS,
        "sync/bucket": "my-share",
        "p2p/enabled": True,
        "p2p/group": "my-group",
        "p2p/rendezvous_server_endpoints": "rdv.example.net",
        "ui/show_advanced": False,
    }.items():
        settings.setValue(key, value)
    settings.sync()
    store = ShareStore(settings)
    store.ensure_first_share()
    first = store.active_id()
    photos = store.create_from_active("photos", PICTURES)
    store.write_values(
        photos.id,
        {
            "p2p/enabled": False,
            "sync/bucket": "photos",
            "connection/server_url": "https://my-nas:9753",
        },
    )
    settings.sync()
    return first, photos.id


def settle(app, rounds: int = 6) -> None:
    for _ in range(rounds):
        app.processEvents()


def finish_animations() -> None:
    """Let the switches end their thumb slide (150 ms) so they paint their state."""
    from PySide6.QtTest import QTest

    QTest.qWait(400)


def fit_to_page(app, dialog, editor) -> None:
    """Grow *dialog* until the editor's current tab shows without a scrollbar."""
    from PySide6.QtWidgets import QScrollArea

    for _ in range(12):
        settle(app)
        scroll = editor._tabs.currentWidget().findChild(QScrollArea)
        overflow = scroll.verticalScrollBar().maximum()
        if overflow <= 0:
            return
        dialog.resize(dialog.width(), dialog.height() + overflow + 2)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"default: {DEFAULT_OUT}")
    parser.add_argument("names", nargs="*", help="only these captures (file names)")
    args = parser.parse_args(argv)

    sandbox = Path(tempfile.mkdtemp(prefix="hsync-capture-"))
    isolate(sandbox)

    from PySide6.QtCore import QLocale
    from PySide6.QtWidgets import QApplication

    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    app = QApplication([sys.argv[0]])

    from hsync_desktop.main import _configure_app

    _configure_app(app)
    my_share, photos = configure()

    from hsync_desktop.engine import HsyncEngine
    from hsync_desktop.fonts import apply_system_fonts
    from hsync_desktop.i18n import init_language
    from hsync_desktop.main_window import MainWindow
    from hsync_desktop.preferences.dialog import GENERAL_PAGE, NOTIFICATIONS_PAGE
    from hsync_desktop.settings import get_saved_font_scale, get_theme_setting
    from hsync_desktop.settings.tab_indices import (
        _ADVANCED_TAB_INDEX,
        _CONNECTION_TAB_INDEX,
        _DELETED_FILES_TAB_INDEX,
        _SYNC_TAB_INDEX,
    )
    from hsync_desktop.system_tray import SystemTray
    from hsync_desktop.themes import apply_theme

    apply_system_fonts(app, get_saved_font_scale())
    init_language()
    apply_theme(app, get_theme_setting())

    window = MainWindow(HsyncEngine(binary_path="/nonexistent/hsync"), None)
    tray = SystemTray(window)
    window._tray = tray
    window._update_menu_state()

    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    def wanted(name: str) -> bool:
        return not args.names or name in args.names

    def save(name: str, widget) -> None:
        finish_animations()
        path = out / name
        if not widget.grab().save(str(path)):
            raise SystemExit(f"cannot write {path}")
        written.append(path)

    def shares(share_id: str, tab: int, advanced: bool):
        window._open_shares(share_id, tab)
        dialog = window._shares_dialog
        if dialog.show_advanced.isChecked() != advanced:
            dialog.show_advanced.setChecked(advanced)
        dialog.set_current_tab(tab)
        settle(app)
        return dialog, dialog._editor

    # Whole Shares window: (file, share, tab, advanced options on).
    whole = (
        ("05-settings-sync.png", my_share, _SYNC_TAB_INDEX, False),
        ("06-settings-p2p.png", my_share, _CONNECTION_TAB_INDEX, False),
        ("07-settings-server.png", photos, _CONNECTION_TAB_INDEX, False),
        ("09d-settings-deleted-files.png", my_share, _DELETED_FILES_TAB_INDEX, False),
        ("09-settings-advanced.png", my_share, _ADVANCED_TAB_INDEX, True),
    )
    for name, share_id, tab, advanced in whole:
        if not wanted(name):
            continue
        dialog, editor = shares(share_id, tab, advanced)
        dialog.resize(dialog.minimumWidth(), 560)
        fit_to_page(app, dialog, editor)
        save(name, dialog)
        dialog.close()
        settle(app)

    # One group of the share editor: (file, share, tab, advanced, attribute).
    groups = (
        ("05a-sync-share-path.png", my_share, _SYNC_TAB_INDEX, False, "_grp_path"),
        ("05b-sync-mode.png", my_share, _SYNC_TAB_INDEX, False, "_grp_sync"),
        ("05c-sync-timing.png", my_share, _SYNC_TAB_INDEX, True, "_grp_timing"),
        ("05d-sync-advanced.png", my_share, _SYNC_TAB_INDEX, True, "_grp_transfer"),
        ("05e-sync-what-to-sync.png", my_share, _SYNC_TAB_INDEX, False, "_grp_scope"),
        ("05f-sync-trash.png", my_share, _DELETED_FILES_TAB_INDEX, False, "_grp_trash"),
        ("06a-connection-mode.png", my_share, _CONNECTION_TAB_INDEX, False, "_grp_mode"),
        ("06b-connection-group.png", my_share, _CONNECTION_TAB_INDEX, False, "_grp_p2p_group"),
        (
            "06c-connection-finding-devices.png",
            my_share,
            _CONNECTION_TAB_INDEX,
            False,
            "_grp_p2p_rendezvous",
        ),
        (
            "06d-connection-role-security.png",
            my_share,
            _CONNECTION_TAB_INDEX,
            True,
            "_grp_p2p_role",
        ),
        (
            "06e-connection-direct-advanced.png",
            my_share,
            _CONNECTION_TAB_INDEX,
            True,
            "_grp_p2p_sharing",
        ),
        ("07a-connection-server.png", photos, _CONNECTION_TAB_INDEX, False, "_grp_server"),
        (
            "07b-connection-certificates.png",
            photos,
            _CONNECTION_TAB_INDEX,
            True,
            "_grp_server_certificates",
        ),
        (
            "07c-connection-server-advanced.png",
            photos,
            _CONNECTION_TAB_INDEX,
            True,
            "_grp_server",
        ),
        (
            "09a-advanced-performance.png",
            my_share,
            _ADVANCED_TAB_INDEX,
            True,
            "_grp_advanced_perf",
        ),
        (
            "09b-advanced-changed-parts.png",
            my_share,
            _ADVANCED_TAB_INDEX,
            True,
            "_grp_advanced_delta",
        ),
        (
            "09c-advanced-deletion-protection.png",
            my_share,
            _DELETED_FILES_TAB_INDEX,
            False,
            "_grp_deletion_guard",
        ),
        (
            "09e-advanced-logging.png",
            my_share,
            _ADVANCED_TAB_INDEX,
            True,
            "_grp_advanced_logging",
        ),
        (
            "09f-advanced-maintenance.png",
            my_share,
            _ADVANCED_TAB_INDEX,
            True,
            "_grp_advanced_maintenance",
        ),
    )
    for name, share_id, tab, advanced, attribute in groups:
        if not wanted(name):
            continue
        dialog, editor = shares(share_id, tab, advanced)
        fit_to_page(app, dialog, editor)
        save(name, getattr(editor, attribute))
        dialog.close()
        settle(app)

    # One group of the Preferences window: (file, page, attribute).
    preference_groups: tuple[tuple[str, int, str], ...] = (
        ("08a-general-appearance.png", GENERAL_PAGE, "_grp_appearance"),
        ("08b-general-notifications.png", NOTIFICATIONS_PAGE, "_grp_notifications"),
        ("08c-general-window-startup.png", GENERAL_PAGE, "_grp_window"),
    )
    for name, page, attribute in preference_groups:
        if not wanted(name):
            continue
        window._open_preferences()
        dialog = window._preferences_dialog
        dialog.restore_page(page)
        # Wide enough for the page column to reach its cap, as in the editor.
        dialog.resize(max(dialog.width(), 1000), dialog.height())
        settle(app)
        save(name, getattr(dialog, attribute))
        dialog.close()
        settle(app)

    if wanted("04-tray-menu.png"):
        menu = tray._menu
        menu.ensurePolished()
        menu.adjustSize()
        menu.show()
        settle(app)
        save("04-tray-menu.png", menu)
        menu.hide()

    shutil.rmtree(sandbox, ignore_errors=True)
    for path in written:
        print(path, flush=True)
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
