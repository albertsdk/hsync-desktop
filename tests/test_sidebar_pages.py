# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.widgets.sidebar_pages."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from hsync_desktop.widgets.sidebar_pages import SidebarPages


def _pages(qtbot) -> tuple[SidebarPages, list[QWidget]]:
    sidebar = SidebarPages()
    qtbot.addWidget(sidebar)
    sidebar.add_section("first", "First")
    sidebar.add_section("second", "Second")
    pages = [QWidget() for _ in range(3)]
    sidebar.add_page(pages[0], "A", section="first")
    sidebar.add_page(pages[1], "B", section="second")
    sidebar.add_page(pages[2], "C", section="first")
    return sidebar, pages


def _list_texts(sidebar: SidebarPages) -> list[str]:
    entries = sidebar.sidebar()
    return [entries.item(row).text() for row in range(entries.count())]


def test_entries_follow_their_section_and_keep_their_page_index(qtbot):
    sidebar, pages = _pages(qtbot)
    assert _list_texts(sidebar) == ["First", "A", "C", "Second", "B"]
    assert [sidebar.indexOf(page) for page in pages] == [0, 1, 2]
    assert sidebar.count() == 3


def test_first_page_is_current_and_clicking_an_entry_switches_page(qtbot):
    sidebar, pages = _pages(qtbot)
    assert sidebar.currentIndex() == 0
    changes: list[int] = []
    sidebar.currentChanged.connect(changes.append)
    sidebar.sidebar().setCurrentRow(2)  # "C"
    assert sidebar.currentWidget() is pages[2]
    assert changes == [2]


def test_section_headings_are_not_selectable(qtbot):
    sidebar, _ = _pages(qtbot)
    heading = sidebar.sidebar().item(0)
    assert not heading.flags()
    sidebar.sidebar().setCurrentRow(0)
    assert sidebar.currentIndex() == 0


def test_tab_api_sets_text_and_visibility(qtbot):
    sidebar, _ = _pages(qtbot)
    sidebar.setTabText(1, "Bee")
    assert sidebar.tabText(1) == "Bee"
    sidebar.setTabVisible(2, False)
    assert not sidebar.isTabVisible(2)
    sidebar.setCurrentIndex(1)
    assert sidebar.currentIndex() == 1
    sidebar.set_section_text("second", "Later")
    assert "Later" in _list_texts(sidebar)
