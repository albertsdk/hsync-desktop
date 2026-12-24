# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Pages chosen from a sidebar list, the layout of a modern settings window.

Windows 11 Settings, GNOME (libadwaita) preferences, KDE System Settings and
macOS System Settings all navigate their pages from a list on the leading side
instead of a row of tabs. ``SidebarPages`` offers the part of ``QTabWidget``'s
API the Preferences window uses (``count``/``widget``/``currentIndex``/
``setTabVisible``/``setTabText``/``setTabIcon``/``currentChanged``…), so the
window addresses its pages by index (``preferences/dialog.py``).
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

_PAGE_ROLE = Qt.ItemDataRole.UserRole + 1
_SIDEBAR_ICON_SIZE = 20
# Room around the entries for the selection highlight's own padding.
_SIDEBAR_PADDING = 24


class SidebarPages(QWidget):
    """A sidebar list beside a stack of pages; tab-widget style API."""

    currentChanged = Signal(int)  # noqa: N815 - QTabWidget-compatible name

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._list = QListWidget(self)
        self._list.setObjectName("settingsSidebar")
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setIconSize(QSize(_SIDEBAR_ICON_SIZE, _SIDEBAR_ICON_SIZE))
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._stack = QStackedWidget(self)
        self._items: list[QListWidgetItem] = []

        self._pane = QFrame(self)
        self._pane.setObjectName("settingsSidebarPane")
        self._pane_layout = QVBoxLayout(self._pane)
        self._pane_layout.setContentsMargins(0, 0, 0, 0)
        self._pane_layout.setSpacing(0)
        self._pane_layout.addWidget(self._list, 1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._pane)
        layout.addWidget(self._stack, 1)

        self._list.currentRowChanged.connect(self._on_row_changed)
        self._stack.currentChanged.connect(self.currentChanged.emit)

    # ── Building ────────────────────────────────────────────────────────────

    def add_page(self, page: QWidget, text: str = "", icon: QIcon | None = None) -> int:
        """Append *page* to the stack and its entry to the list; return its index."""
        index = self._stack.addWidget(page)
        item = QListWidgetItem(icon or QIcon(), text)
        item.setData(_PAGE_ROLE, index)
        self._list.addItem(item)
        self._items.append(item)
        self._list.setCurrentItem(self._items[self._stack.currentIndex()])
        self._fit_sidebar()
        return index

    # ── QTabWidget-compatible API ───────────────────────────────────────────

    def count(self) -> int:
        return self._stack.count()

    def widget(self, index: int) -> QWidget | None:
        return self._stack.widget(index)

    def indexOf(self, page: QWidget) -> int:
        return self._stack.indexOf(page)

    def currentIndex(self) -> int:
        return self._stack.currentIndex()

    def currentWidget(self) -> QWidget | None:
        return self._stack.currentWidget()

    def setCurrentIndex(self, index: int) -> None:
        if 0 <= index < len(self._items):
            self._list.setCurrentItem(self._items[index])

    def setTabText(self, index: int, text: str) -> None:
        self._items[index].setText(text)
        self._fit_sidebar()

    def tabText(self, index: int) -> str:
        return self._items[index].text()

    def setTabIcon(self, index: int, icon: QIcon) -> None:
        self._items[index].setIcon(icon)

    def setTabVisible(self, index: int, visible: bool) -> None:
        self._items[index].setHidden(not visible)

    def isTabVisible(self, index: int) -> bool:
        return not self._items[index].isHidden()

    def sidebar(self) -> QListWidget:
        return self._list

    def navigation_width(self) -> int:
        """Width of the navigation pane."""
        return self._pane.width()

    # ── Internals ───────────────────────────────────────────────────────────

    def _on_row_changed(self, row: int) -> None:
        item = self._list.item(row)
        index = item.data(_PAGE_ROLE) if item is not None else None
        if isinstance(index, int):
            self._stack.setCurrentIndex(index)

    def _fit_sidebar(self) -> None:
        """Size the pane to the longest entry: entries never elide or wrap."""
        width = self._list.sizeHintForColumn(0) + 2 * self._list.frameWidth() + _SIDEBAR_PADDING
        self._pane.setFixedWidth(width)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (event.Type.FontChange, event.Type.StyleChange):
            self._fit_sidebar()
