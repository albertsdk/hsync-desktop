# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The transfer table's progress cell: a thin bar with the number beside it."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem, QTableView

from hsync_desktop.file_panel.delegates import (
    BAR_HEIGHT,
    ProgressBarDelegate,
    bar_geometry,
    progress_text,
)

_CELL = QRect(0, 0, 130, 26)


def test_the_percentage_box_never_overlaps_the_bar():
    bar, text_box = bar_geometry(_CELL, 30)
    assert bar.right() < text_box.left()
    assert text_box.right() <= _CELL.right()
    assert bar.height() == BAR_HEIGHT
    # Vertically centred in the row.
    assert bar.center().y() == _CELL.top() + _CELL.height() / 2


def test_a_cell_too_narrow_for_a_bar_draws_none():
    bar, _ = bar_geometry(QRect(0, 0, 20, 26), 30)
    assert bar.width() == 0


def _render(progress, *, selected=False) -> tuple[QImage, QStyleOptionViewItem]:
    model = QStandardItemModel(1, 1)
    item = QStandardItem()
    item.setData(progress, Qt.ItemDataRole.UserRole)
    model.setItem(0, 0, item)
    view = QTableView()
    view.setModel(model)
    delegate = ProgressBarDelegate(view)
    option = QStyleOptionViewItem()
    option.initFrom(view)
    option.rect = _CELL
    option.widget = view
    if selected:
        option.state |= QStyle.StateFlag.State_Selected
    image = QImage(_CELL.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    delegate.paint(painter, option, model.index(0, 0))
    painter.end()
    return image, option


def _bar_row_colours(image: QImage) -> set[str]:
    bar, _ = bar_geometry(_CELL, 0)
    y = int(bar.center().y())
    return {image.pixelColor(x, y).name() for x in range(int(bar.left()) + 2, int(bar.right()) - 2)}


def test_the_filled_part_uses_the_accent(qapp):
    image, option = _render(50)
    accent = option.palette.color(QPalette.ColorRole.Highlight).name()
    bar, _ = bar_geometry(_CELL, option.fontMetrics.horizontalAdvance(progress_text(100)))
    y = int(bar.center().y())
    assert image.pixelColor(int(bar.left()) + 4, y).name() == accent
    assert image.pixelColor(int(bar.right()) - 2, y).name() != accent


def test_no_progress_paints_no_bar(qapp):
    image, _ = _render(-1)
    assert _bar_row_colours(image) == {"#ffffff"}


def test_a_selected_row_keeps_its_highlight_in_the_progress_cell(qapp):
    image, option = _render(-1, selected=True)
    highlight = option.palette.color(QPalette.ColorRole.Highlight).name()
    assert image.pixelColor(2, 2).name() == highlight
