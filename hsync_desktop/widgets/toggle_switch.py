# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Toggle Switch widget for Qt applications.

A modern iOS/Android-style toggle switch that can be used as a replacement
for QCheckBox when a more visual on/off control is desired.

Based on: https://stackoverflow.com/questions/14780517/toggle-switch-in-qt
"""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import QBrush, QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

# How far a disabled switch fades into its background (0..1).
_DISABLED_OPACITY = 0.4
# Room kept around the track for the keyboard focus ring.
_FOCUS_WIDTH = 2.0


class ToggleSwitch(QAbstractButton):
    """
    A toggle switch widget with smooth animation.

    Uses system palette colors for theme compatibility:
    - Track off: PlaceholderText grey from palette
    - Track on: Highlight (accent) color from palette
    - Thumb: white, with a soft shadow

    Signals:
        toggled(bool): Emitted when the switch state changes.

    Properties:
        checked: Whether the switch is on (True) or off (False).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._trailing = False

        # Animation
        self._thumb_position = 0.0
        self._animation = QPropertyAnimation(self, b"thumb_position", self)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._animation.setDuration(150)

        # Connect signals
        self.toggled.connect(self._on_toggled)

    # ── Size ────────────────────────────────────────────────────────────────

    def sizeHint(self) -> QSize:
        return QSize(46, 26)

    def minimumSizeHint(self) -> QSize:
        return QSize(38, 22)

    # ── Properties ──────────────────────────────────────────────────────────

    def get_thumb_position(self) -> float:
        return self._thumb_position

    def set_thumb_position(self, pos: float) -> None:
        self._thumb_position = pos
        self.update()

    thumb_position = Property(float, get_thumb_position, set_thumb_position)

    def _get_palette_colors(self) -> tuple[QColor, QColor, QColor]:
        """Track off, track on and thumb colours from the palette (theme-aware)."""
        palette = self.palette()
        # The off track takes the placeholder grey: ``Mid`` sits below 2:1
        # against the window in both themes, and WCAG asks 3:1 of a control's
        # boundary.
        return (
            palette.color(QPalette.ColorRole.PlaceholderText),
            palette.color(QPalette.ColorRole.Highlight),
            QColor("#FFFFFF"),
        )

    # ── Trailing alignment ──────────────────────────────────────────────────

    def set_trailing(self, trailing: bool) -> None:
        """Draw the switch at the trailing edge of the space the layout gives it.

        A settings row puts its control at the row's end (Windows 11, GNOME,
        macOS). The widget then expands to fill its form column, but only the
        drawn switch reacts to the pointer (``hitButton``).
        """
        self._trailing = trailing
        horizontal = QSizePolicy.Policy.Expanding if trailing else QSizePolicy.Policy.Fixed
        self.setSizePolicy(horizontal, QSizePolicy.Policy.Fixed)
        self.update()

    def _switch_rect(self) -> QRectF:
        hint = self.sizeHint()
        width = min(self.width(), hint.width())
        height = min(self.height(), hint.height())
        at_right = self._trailing != self.isRightToLeft()
        x = self.width() - width if at_right else 0
        return QRectF(x, (self.height() - height) / 2, width, height)

    def hitButton(self, pos: QPoint) -> bool:
        return self._switch_rect().contains(QPointF(pos))

    # ── Slots ───────────────────────────────────────────────────────────────

    def _on_toggled(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._thumb_position)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    # ── Painting ────────────────────────────────────────────────────────────

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # A custom-painted control has to dim itself: Qt does not, so a disabled
        # switch looked exactly like an enabled one (the settings master switch
        # gates whole groups of them).
        if not self.isEnabled():
            painter.setOpacity(_DISABLED_OPACITY)

        off, on, thumb_color = self._get_palette_colors()
        rect = self._switch_rect()
        track = rect.adjusted(_FOCUS_WIDTH, _FOCUS_WIDTH, -_FOCUS_WIDTH, -_FOCUS_WIDTH)
        radius = track.height() / 2

        # The thumb position drives the colour, so the animation blends both.
        # Alpha too: Windows 11's palette has translucent text roles, and an
        # opaque PlaceholderText drew a solid black (light) or white (dark)
        # off track.
        t = self._thumb_position
        track_color = QColor(
            round(off.red() + t * (on.red() - off.red())),
            round(off.green() + t * (on.green() - off.green())),
            round(off.blue() + t * (on.blue() - off.blue())),
            round(off.alpha() + t * (on.alpha() - off.alpha())),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(track_color))
        painter.drawRoundedRect(track, radius, radius)

        inset = max(2.0, track.height() * 0.12)
        diameter = track.height() - 2 * inset
        travel = track.width() - diameter - 2 * inset
        if self.isRightToLeft():
            t = 1.0 - t
        thumb = QRectF(track.left() + inset + t * travel, track.top() + inset, diameter, diameter)
        painter.setBrush(QBrush(QColor(0, 0, 0, 50)))
        painter.drawEllipse(thumb.translated(0, 0.75))
        painter.setBrush(QBrush(thumb_color))
        painter.drawEllipse(thumb)

        # Without a focus ring a keyboard user cannot tell which switch Space
        # would flip.
        if self.hasFocus():
            pen = QPen(self.palette().color(QPalette.ColorRole.Highlight), _FOCUS_WIDTH)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ring = rect.adjusted(
                _FOCUS_WIDTH / 2, _FOCUS_WIDTH / 2, -_FOCUS_WIDTH / 2, -_FOCUS_WIDTH / 2
            )
            painter.drawRoundedRect(ring, ring.height() / 2, ring.height() / 2)

        painter.end()

    # ── Mouse Events ────────────────────────────────────────────────────────

    def enterEvent(self, event) -> None:
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        super().enterEvent(event)
