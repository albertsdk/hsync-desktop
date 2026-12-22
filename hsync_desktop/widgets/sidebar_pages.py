# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Pages chosen from a sidebar list, the layout of a modern settings window.

Windows 11 Settings, GNOME (libadwaita) preferences, KDE System Settings and
macOS System Settings all navigate their pages from a list on the leading side
instead of a row of tabs. ``SidebarPages`` offers the part of ``QTabWidget``'s
API the settings dialog uses (``count``/``widget``/``currentIndex``/
``setTabVisible``/``setTabText``/``setTabIcon``/``currentChanged``…), so the
page indices stay the ones in ``settings/tab_indices.py``; the list can group
pages under section headings and show them in an order of its own.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QFont, QIcon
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
        self._sections: dict[str, QListWidgetItem] = {}
        self._footer: QWidget | None = None

        # The navigation pane: the list, and under it an optional footer for a
        # control that changes what the list offers (it must stay reachable
        # from every page, so it cannot live on one of them).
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

    def add_section(self, key: str, text: str = "") -> None:
        """Append a non-selectable heading; the pages added next sit under it."""
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        font = QFont(self._list.font())
        font.setBold(True)
        item.setFont(font)
        self._list.addItem(item)
        self._sections[key] = item

    def set_footer(self, footer: QWidget) -> None:
        """Place *footer* under the list, inside the navigation pane."""
        if self._footer is not None:
            raise RuntimeError("the sidebar already has a footer")
        self._footer = footer
        footer.setParent(self._pane)
        self._pane_layout.addWidget(footer)
        # A retranslated caption changes the footer's minimum width.
        footer.installEventFilter(self)
        self._fit_sidebar()

    def set_section_text(self, key: str, text: str) -> None:
        self._sections[key].setText(text)
        self._fit_sidebar()

    def add_page(
        self, page: QWidget, text: str = "", icon: QIcon | None = None, *, section: str = ""
    ) -> int:
        """Append *page* to the stack and return its index.

        Its list entry goes at the end of *section*'s block (or of the list), so
        the list order may differ from the page indices.
        """
        index = self._stack.addWidget(page)
        item = QListWidgetItem(icon or QIcon(), text)
        item.setData(_PAGE_ROLE, index)
        self._list.insertItem(self._section_end(section), item)
        self._items.append(item)
        self._list.setCurrentItem(self._items[self._stack.currentIndex()])
        self._fit_sidebar()
        return index

    def _section_end(self, section: str) -> int:
        """The list row just past *section*'s last entry (the end without one)."""
        if not section:
            return self._list.count()
        row = self._list.row(self._sections[section]) + 1
        while row < self._list.count() and self._list.item(row).data(_PAGE_ROLE) is not None:
            row += 1
        return row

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
        """Width of the whole navigation pane (list and footer)."""
        return self._pane.width()

    # ── Internals ───────────────────────────────────────────────────────────

    def _on_row_changed(self, row: int) -> None:
        item = self._list.item(row)
        index = item.data(_PAGE_ROLE) if item is not None else None
        if isinstance(index, int):
            self._stack.setCurrentIndex(index)

    def _fit_sidebar(self) -> None:
        """Size the pane to the longest entry: entries never elide or wrap.

        The footer's caption wraps, so it widens the pane only up to its own
        minimum width (what its owner allows the caption to wrap to).
        """
        width = self._list.sizeHintForColumn(0) + 2 * self._list.frameWidth() + _SIDEBAR_PADDING
        if self._footer is not None:
            width = max(width, self._footer.minimumSizeHint().width())
        self._pane.setFixedWidth(width)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._footer and event.type() == QEvent.Type.LayoutRequest:
            self._fit_sidebar()
        return super().eventFilter(watched, event)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (event.Type.FontChange, event.Type.StyleChange):
            self._fit_sidebar()
