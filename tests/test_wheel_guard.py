# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Scrolling a settings page never changes the field under the pointer."""

from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.widgets.wheel_guard import guard_wheel


def _wheel(widget: QWidget, steps: int = -1) -> None:
    """Send *steps* wheel notches (negative scrolls down) to *widget*."""
    pos = QPointF(widget.rect().center())
    event = QWheelEvent(
        pos,
        QPointF(widget.mapToGlobal(pos.toPoint())),
        QPoint(),
        QPoint(0, 120 * steps),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)


def _page(qtbot):
    """A short scroll area over a tall page holding a combo box and a spin box."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    content = QWidget()
    box = QVBoxLayout(content)
    combo = QComboBox()
    combo.addItems(["one", "two", "three"])
    spin = QSpinBox()
    spin.setRange(0, 100)
    spin.setValue(50)
    box.addWidget(combo)
    box.addWidget(spin)
    box.addSpacing(2000)
    scroll.setWidget(content)
    scroll.resize(300, 200)
    qtbot.addWidget(scroll)
    scroll.show()
    qtbot.waitExposed(scroll)
    guard_wheel(content)
    return scroll, combo, spin


class TestUnfocusedFields:
    def test_the_wheel_leaves_an_unfocused_combo_alone_and_scrolls(self, qtbot):
        scroll, combo, _spin = _page(qtbot)

        _wheel(combo)

        assert combo.currentIndex() == 0
        assert scroll.verticalScrollBar().value() > 0

    def test_the_wheel_leaves_an_unfocused_spin_box_alone(self, qtbot):
        _scroll, _combo, spin = _page(qtbot)

        _wheel(spin)

        assert spin.value() == 50

    def test_the_wheel_never_gives_the_focus(self, qtbot):
        _scroll, combo, spin = _page(qtbot)

        assert combo.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert spin.focusPolicy() == Qt.FocusPolicy.StrongFocus


class TestFocusedFields:
    def test_a_focused_combo_still_takes_the_wheel(self, qtbot):
        _scroll, combo, _spin = _page(qtbot)
        combo.setFocus()
        qtbot.waitUntil(combo.hasFocus)

        _wheel(combo)

        assert combo.currentIndex() == 1

    def test_a_focused_spin_box_still_takes_the_wheel(self, qtbot):
        _scroll, _combo, spin = _page(qtbot)
        spin.setFocus()
        qtbot.waitUntil(spin.hasFocus)

        _wheel(spin, steps=1)

        assert spin.value() == 51


class TestGuardedWindows:
    @staticmethod
    def _unguarded(root: QWidget) -> list[QWidget]:
        fields = [*root.findChildren(QComboBox), *root.findChildren(QAbstractSpinBox)]
        assert fields
        return [field for field in fields if not field.property("wheelGuarded")]

    def test_every_share_editor_field_is_guarded(self, dialog):
        assert self._unguarded(dialog) == []

    def test_every_preferences_field_is_guarded(self, preferences):
        assert self._unguarded(preferences) == []

    def test_guarding_twice_installs_one_filter(self, qtbot):
        _scroll, combo, _spin = _page(qtbot)
        root = combo.parentWidget()

        guard_wheel(root)

        assert len(root.findChildren(QObject, "wheelGuard")) == 1
