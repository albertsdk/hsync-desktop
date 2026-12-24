#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso
"""Capture docs/assets/screens/01-main-window.png from the real main window.

The window is built offscreen on a throwaway configuration (English, Light
theme, share ``my-share``, group ``my-group``) and a sample folder of albums;
the engine is never started: its events are replayed on the window, so the
picture shows a sync in progress without a peer, a binary or any host data.

    cd hsync-desktop
    .venv/bin/python scripts/dev/capture_main_window.py
    .venv/bin/python scripts/dev/capture_main_window.py --out /tmp/main.png --size 1160x640

The same picture feeds the ``main`` and ``desktop`` social preview cards
(``../branding/social/render_previews.py``).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "docs" / "assets" / "screens" / "01-main-window.png"

# (folder, size in MB, upload progress %; None = already synced)
ALBUMS = (
    ("Album 01 - Morning Light", 174, 99),
    ("Album 02 - Northern Roads", 102, 90),
    ("Album 03 - Quiet Harbour", 108, 70),
    ("Album 04 - City at Dusk", 153, 30),
    ("Album 05 - Paper Boats", 152, 20),
    ("Album 06 - Long Winter", 244, 10),
    ("Album 07 - Glass Garden", 342, 10),
    ("Album 08 - Open Water", 107, 10),
    ("Album 09 - Slow Tide", 96, None),
    ("Album 10 - Lanterns", 119, None),
    ("Album 11 - Echo Field", 106, None),
)
FOLDER = "Library"  # the subfolder the list shows
TRACK = "01 - Track.flac"
MB = 1024 * 1024  # the file list shows binary megabytes
CHANGED = datetime(2021, 6, 3, 8, 0).timestamp()
SYNCED = datetime(2021, 6, 2, 4, 13).timestamp()


def isolate(sandbox: Path) -> None:
    """Point every per-user store at *sandbox* before Qt or the app load."""
    for name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
        (sandbox / name).mkdir()
        os.environ[name] = str(sandbox / name)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
    os.environ["LANG"] = os.environ["LC_ALL"] = "en_US.UTF-8"


def make_share(root: Path) -> Path:
    """The sample share: one sparse track per album, with fixed dates."""
    share = root / "Music"
    for name, size_mb, progress in ALBUMS:
        album = share / FOLDER / name
        album.mkdir(parents=True)
        track = album / TRACK
        with track.open("wb") as handle:
            handle.truncate(size_mb * MB)
        stamp = SYNCED if progress is None else CHANGED
        os.utime(track, (stamp, stamp))
        os.utime(album, (stamp, stamp))
    return share


def configure(share: Path) -> None:
    from PySide6.QtCore import QSettings

    from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG
    from hsync_desktop.shares.store import ShareStore

    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    for key, value in {
        "appearance/language": "en",
        "appearance/theme": "light",
        "path/local": str(share),
        "sync/bucket": "my-share",
        "p2p/enabled": True,
        "p2p/group": "my-group",
        "p2p/rendezvous_server_endpoints": "rdv.example.net",
    }.items():
        settings.setValue(key, value)
    settings.sync()
    store = ShareStore(settings)
    store.ensure_first_share()


def replay_sync(window, app) -> None:
    """Replay a sync in progress: synced albums, then an upload queue under way."""
    engine = window._engine
    engine._set_running(True)
    window._enter_running_ui()
    # A p2p peer moves files before its event link is up: the bar then reads
    # "Transferring…", the state this picture is meant to show.
    engine.status_changed.emit("connecting")
    engine.peers_changed.emit(2, 2)
    engine.master_changed.emit(True)
    engine.activity_changed.emit("syncing")
    for name, size_mb, progress in ALBUMS:
        if progress is None:
            engine.file_status.emit(
                "synced", f"{FOLDER}/{name}/{TRACK}", size_mb * MB, -1, -1, int(SYNCED), "", ""
            )
    engine.sync_plan_started.emit("plan-1")
    for name, size_mb, progress in ALBUMS:
        if progress is not None:
            engine.file_status.emit(
                "to_upload", f"{FOLDER}/{name}/{TRACK}", size_mb * MB, -1, -1, 0, "", "plan-1"
            )
    engine.sync_plan_ended.emit("plan-1")
    for name, size_mb, progress in ALBUMS:
        if progress is not None:
            path = f"{FOLDER}/{name}/{TRACK}"
            engine.file_progress.emit(
                path, size_mb * MB * progress // 100 + MB // 100, size_mb * MB, "upload", "", ""
            )
    window._on_remaining_tick()
    window._file_panel.table.navigate_to(FOLDER)
    app.processEvents()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"default: {DEFAULT_OUT}")
    parser.add_argument(
        "--size", default="1060x560", help="window size WIDTHxHEIGHT (default: 1060x560)"
    )
    args = parser.parse_args(argv)
    width, height = (int(part) for part in args.size.lower().split("x"))

    sandbox = Path(tempfile.mkdtemp(prefix="hsync-capture-"))
    isolate(sandbox)
    share = make_share(sandbox / "home")

    from PySide6.QtCore import QLocale
    from PySide6.QtWidgets import QApplication

    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    app = QApplication([sys.argv[0]])

    from hsync_desktop.main import _configure_app

    _configure_app(app)
    configure(share)

    from hsync_desktop.engine import HsyncEngine
    from hsync_desktop.fonts import apply_system_fonts
    from hsync_desktop.i18n import init_language
    from hsync_desktop.main_window import MainWindow
    from hsync_desktop.settings import get_saved_font_scale, get_theme_setting
    from hsync_desktop.themes import apply_theme

    apply_system_fonts(app, get_saved_font_scale())
    init_language()
    apply_theme(app, get_theme_setting())

    window = MainWindow(HsyncEngine(binary_path="/nonexistent/hsync"), None)
    window.resize(width, height)
    window.show()
    app.processEvents()
    replay_sync(window, app)
    window.resize(width, height)
    app.processEvents()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    saved = window.grab().save(str(args.out))
    shutil.rmtree(sandbox, ignore_errors=True)
    if not saved:
        raise SystemExit(f"cannot write {args.out}")
    print(args.out, flush=True)
    # Closing would ask whether to stop the replayed sync, and there is nothing
    # left to save: leave without tearing the window down.
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
