# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The window behaviour the Shares and Preferences windows share.

Both apply every change as it is made, so neither has Close, OK or Apply: they
are modeless windows closed from the title bar or ``StandardKey.Close``
(⌘W, Ctrl+W, Ctrl+F4 on Windows). ``Esc`` closes them on Windows, KDE and GNOME
and does nothing on macOS, where a settings window is an ordinary window. Each
window reopens at the size and on the page it was left on.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QByteArray, QSettings, Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeyEvent, QKeySequence
from PySide6.QtWidgets import QDialog, QWidget

from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG


def escape_closes(platform: str | None = None) -> bool:
    """Whether ``Esc`` closes a configuration window (not on macOS)."""
    return (sys.platform if platform is None else platform) != "darwin"


class ConfigurationWindow(QDialog):
    """A modeless, instant-apply window that remembers its size and page.

    ``state_key`` names the ``window/<state_key>_geometry`` and
    ``window/<state_key>_page`` entries. A subclass commits its pending values
    in ``commit_pending`` (called once, before the window closes) and reports
    its page through ``current_page`` / ``restore_page``.
    """

    def __init__(self, parent: QWidget | None, state_key: str) -> None:
        super().__init__(parent)
        self._state_key = state_key
        self._committed = False
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        close = QAction(self)
        shortcuts = QKeySequence.keyBindings(QKeySequence.StandardKey.Close)
        close.setShortcuts(shortcuts or [QKeySequence("Ctrl+W")])
        close.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        close.triggered.connect(self.close)
        self.addAction(close)
        self._close_action = close

    # ── state ───────────────────────────────────────────────────────────────
    def _settings_key(self, name: str) -> str:
        return f"window/{self._state_key}_{name}"

    def restore_state(self) -> bool:
        """Restore the saved size and page; False when none was saved."""
        s = QSettings(SETTINGS_ORG, SETTINGS_APP)
        page = s.value(self._settings_key("page"), None)
        if page is not None:
            try:
                self.restore_page(int(page))  # type: ignore[call-overload]
            except (TypeError, ValueError):
                pass
        geometry = s.value(self._settings_key("geometry"), None)
        return isinstance(geometry, QByteArray) and self.restoreGeometry(geometry)

    def _save_state(self) -> None:
        s = QSettings(SETTINGS_ORG, SETTINGS_APP)
        s.setValue(self._settings_key("geometry"), self.saveGeometry())
        s.setValue(self._settings_key("page"), self.current_page())
        s.sync()

    def current_page(self) -> int:
        """The page or tab in front (saved on close)."""
        return 0

    def restore_page(self, page: int) -> None:
        """Bring *page* to the front (an index out of range is ignored)."""

    def commit_pending(self) -> None:
        """Store the values still waiting for their commit trigger."""

    # ── closing ─────────────────────────────────────────────────────────────
    def _finish(self) -> None:
        if self._committed:
            return
        self._committed = True
        self.commit_pending()
        self._save_state()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._finish()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        self._finish()
        super().done(result)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and not escape_closes():
            event.ignore()
            return
        super().keyPressEvent(event)

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._committed = False
        super().showEvent(event)
