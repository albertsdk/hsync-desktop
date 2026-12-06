# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Welcome splash screen shown at application startup.

Shows the brand logo, the app name, the version line (app and engine), a short
tagline and the copyright. UI is loaded from ui/splash_screen.ui (Qt Designer).
The Help → About window is a separate dialog (``hsync_desktop/about_dialog.py``).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget

from hsync_desktop.brand_panel import (
    EngineVersionProbeMixin,
    apply_brand_translations,
    bind_brand_labels,
    set_brand_logo,
)
from hsync_desktop.ui.loader import load_ui_widget


class SplashScreen(QWidget, EngineVersionProbeMixin):
    """Small frameless welcome window that auto-dismisses."""

    # Emitted when the splash screen is closed
    finished = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        # A plain QWidget does not paint its stylesheet background/border
        # without this; the splash frame comes from the theme's
        # ``QWidget#SplashScreen`` rule.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedSize(420, 330)

        # Load UI from .ui file
        load_ui_widget("splash_screen", self)

        self._brand = bind_brand_labels(self)
        set_brand_logo(self._brand)
        apply_brand_translations(self._brand)
        self._start_engine_version_probe()

    def show_and_dismiss(self, duration_ms: int = 2500) -> None:
        """Show the splash screen and auto-close after *duration_ms* ms."""
        self.show()
        self._center_on_screen()
        QTimer.singleShot(duration_ms, self.close)

    def _center_on_screen(self) -> None:
        """Center the window on the current screen."""
        screen = self.screen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + (geo.height() - self.height()) // 2
            self.move(x, y)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        """Dismiss the splash on click."""
        self.close()
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        """Close the splash on Esc."""
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        """Hide before announcing the close, then emit ``finished``.

        A ``finished`` slot may open a modal dialog and block in ``exec()`` (the
        first-run setup wizard). This window is ``WindowStaysOnTopHint``, so it
        must already be off screen before that slot runs or it would cover the
        dialog — the Windows first-launch case where the splash stayed above the
        wizard.
        """
        self.hide()
        super().closeEvent(event)
        if event.isAccepted():
            self.finished.emit()
