#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso
"""Capture the setup-wizard screenshots of docs/assets/screens.

The wizard is built offscreen on a throwaway configuration (English, Light
theme) and shows sample data only: share ``my-share``, group ``my-group``,
folder ``/home/user/Documents``. Nothing is applied, the engine is never
started, and the real configuration is never read.

    cd hsync-desktop
    .venv/bin/python scripts/dev/capture_wizard.py
    .venv/bin/python scripts/dev/capture_wizard.py --out /tmp/screens 12-wizard-connection.png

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
from capture_settings import DEFAULT_OUT, DOCUMENTS, finish_animations, settle

# File name -> wizard step (the stack index; 4 is the success screen).
CAPTURES = {
    "10-wizard-purpose.png": 0,
    "11-wizard-folder.png": 1,
    "12-wizard-connection.png": 2,
    "13-wizard-review.png": 3,
    "20-wizard-invite.png": 4,
}
FREE_BYTES = 120 * 1024**3
# The accent of the other captures, whatever desktop this runs on.
ACCENT = "#308cc6"


def make_home(sandbox: Path) -> None:
    """A home with the standard folders, so the wizard offers its suggestions."""
    home = sandbox / "home"
    for name in ("Documents", "Pictures", "Music", "Videos"):
        (home / name).mkdir(parents=True)
    os.environ["HOME"] = str(home)


def fit_to_page(wizard) -> None:
    """Grow *wizard* until its page shows without a scrollbar, past the offscreen screen."""
    overflow = wizard._stack_scroll.verticalScrollBar().maximum()
    if overflow > 0:
        wizard.resize(wizard.width(), wizard.height() + overflow)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"default: {DEFAULT_OUT}")
    parser.add_argument("names", nargs="*", help="only these captures (file names)")
    args = parser.parse_args(argv)
    unknown = sorted(set(args.names) - set(CAPTURES))
    if unknown:
        parser.error(f"unknown capture: {', '.join(unknown)}")

    sandbox = Path(tempfile.mkdtemp(prefix="hsync-capture-"))
    isolate(sandbox)
    make_home(sandbox)

    from hsync_common.format import format_bytes
    from PySide6.QtCore import QLocale, QSettings
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication, QLineEdit

    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    app = QApplication([sys.argv[0]])

    from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG
    from hsync_desktop.main import _configure_app

    _configure_app(app)
    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    settings.setValue("appearance/language", "en")
    settings.setValue("appearance/theme", "light")
    settings.sync()

    from hsync_desktop import themes
    from hsync_desktop.fonts import apply_system_fonts
    from hsync_desktop.i18n import init_language, tr
    from hsync_desktop.settings import get_saved_font_scale, get_theme_setting
    from hsync_desktop.wizard.dialog import SetupWizard
    from hsync_desktop.wizard.model import WizardDraft, WizardMode

    apply_system_fonts(app, get_saved_font_scale())
    init_language()
    themes._system_accent = QColor(ACCENT)
    themes.apply_theme(app, get_theme_setting())

    args.out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, step in CAPTURES.items():
        if args.names and name not in args.names:
            continue
        wizard = SetupWizard(settings=settings)
        if step:
            wizard._draft = WizardDraft(
                mode=WizardMode.LAN_SYNC,
                local_path=DOCUMENTS,
                bucket="my-share",
                device_name="my-laptop",
                device_name_edited=True,
                p2p_group="my-group",
                p2p_key="my-group-passphrase",
            )
            wizard._sync_pages()
            wizard.success_page.load(wizard._draft)
            # The sample folder does not exist here, so it has no real free space.
            wizard.folder_page.free_space.setText(
                tr("wizard.folder.free_space").format(free=format_bytes(FREE_BYTES))
            )
            wizard._set_step(step)
        wizard._save_timer.stop()  # no draft of the sample values
        wizard.show()
        settle(app)
        fit_to_page(wizard)
        for field in wizard.findChildren(QLineEdit):
            field.deselect()
        settle(app)
        finish_animations()
        path = args.out / name
        if not wizard.grab().save(str(path)):
            raise SystemExit(f"cannot write {path}")
        written.append(path)
        # Hidden, not closed: closing would save the sample draft.
        wizard.hide()

    shutil.rmtree(sandbox, ignore_errors=True)
    for path in written:
        print(path, flush=True)
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
