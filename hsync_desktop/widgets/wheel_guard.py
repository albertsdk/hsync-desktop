# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Keep the mouse wheel from changing a field the pointer only passes over.

Qt hands a wheel event to the combo box or spin box under the pointer, which
changes its value, so scrolling a settings page silently edits whatever field
slides under the cursor. Guarded fields take the wheel only once they have the
keyboard focus (a click or Tab); otherwise the turn is handed to the scroll area
around them, which scrolls the page.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QWidget,
)

__all__ = ["guard_wheel"]


def _scroll_area_of(widget: QWidget) -> QAbstractScrollArea | None:
    """The nearest scroll area whose viewport holds *widget*, if any."""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QAbstractScrollArea) and parent.viewport().isAncestorOf(widget):
            return parent
        parent = parent.parentWidget()
    return None


class _WheelGuard(QObject):
    """Hand an unfocused field's wheel events to the page that scrolls."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() != QEvent.Type.Wheel
            or not isinstance(watched, QWidget)
            or watched.hasFocus()
        ):
            return super().eventFilter(watched, event)
        assert isinstance(event, QWheelEvent)
        area = _scroll_area_of(watched)
        if area is None:
            # Nothing scrolls around the field: drop the turn, never edit.
            event.ignore()
            return True
        # Forwarded explicitly rather than left to propagate: Qt 6 passes a
        # wheel event up the parent chain only when it is spontaneous.
        viewport = area.viewport()
        forwarded = QWheelEvent(
            watched.mapTo(viewport, event.position().toPoint()).toPointF(),
            event.globalPosition(),
            event.pixelDelta(),
            event.angleDelta(),
            event.buttons(),
            event.modifiers(),
            event.phase(),
            event.inverted(),
        )
        QApplication.sendEvent(viewport, forwarded)
        event.accept()
        return True


def guard_wheel(root: QWidget) -> None:
    """Guard every combo box and spin box under *root* against stray wheel turns.

    The focus policy drops ``WheelFocus`` (Qt would otherwise focus the field on
    the first wheel turn, before the guard sees the event). Call it once the
    fields exist; calling it again only covers the fields added since.
    """
    guard = root.findChild(_WheelGuard, "wheelGuard")
    if guard is None:
        guard = _WheelGuard(root)
        guard.setObjectName("wheelGuard")
    for field in (*root.findChildren(QComboBox), *root.findChildren(QAbstractSpinBox)):
        if field.property("wheelGuarded"):
            continue
        field.setProperty("wheelGuarded", True)
        field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        field.installEventFilter(guard)
