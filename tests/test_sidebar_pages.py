# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.widgets.sidebar_pages."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from hsync_desktop.widgets.sidebar_pages import SidebarPages


def _pages(qtbot) -> tuple[SidebarPages, list[QWidget]]:
    sidebar = SidebarPages()
    qtbot.addWidget(sidebar)
    pages = [QWidget() for _ in range(3)]
    for page, text in zip(pages, ("A", "B", "C"), strict=True):
        sidebar.add_page(page, text)
    return sidebar, pages


def _list_texts(sidebar: SidebarPages) -> list[str]:
    entries = sidebar.sidebar()
    return [entries.item(row).text() for row in range(entries.count())]


def test_entries_follow_the_page_order(qtbot):
    sidebar, pages = _pages(qtbot)
    assert _list_texts(sidebar) == ["A", "B", "C"]
    assert [sidebar.indexOf(page) for page in pages] == [0, 1, 2]
    assert sidebar.count() == 3


def test_first_page_is_current_and_clicking_an_entry_switches_page(qtbot):
    sidebar, pages = _pages(qtbot)
    assert sidebar.currentIndex() == 0
    changes: list[int] = []
    sidebar.currentChanged.connect(changes.append)
    sidebar.sidebar().setCurrentRow(2)
    assert sidebar.currentWidget() is pages[2]
    assert changes == [2]


def test_tab_api_sets_text_and_visibility(qtbot):
    sidebar, _ = _pages(qtbot)
    sidebar.setTabText(1, "Bee")
    assert sidebar.tabText(1) == "Bee"
    sidebar.setTabVisible(2, False)
    assert not sidebar.isTabVisible(2)
    sidebar.setCurrentIndex(1)
    assert sidebar.currentIndex() == 1


def test_the_pane_fits_the_longest_entry(qtbot):
    sidebar, _ = _pages(qtbot)
    narrow = sidebar.navigation_width()
    sidebar.setTabText(0, "A much longer page name")
    sidebar.show()
    assert sidebar.navigation_width() > narrow
