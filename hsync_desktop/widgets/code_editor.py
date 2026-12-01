# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""A ``QPlainTextEdit`` with a non-editable line-number gutter.

The ignore-rules editor (``hsync_desktop/settings/hsyncignore_dialog.py``) keeps
one rule per line, and a reader fixes rules by the line number the report names
("Ignore rules, line 4: *.log"); the gutter makes that number visible without
turning the editor into a table or letting the number be edited. Numbers count
logical blocks, so a wrapped line keeps a single number.

Consumers: ``hsync_desktop/settings/hsyncignore_dialog.py``.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPalette, QResizeEvent
from PySide6.QtWidgets import QPlainTextEdit, QWidget

__all__ = ["LineNumberedPlainTextEdit"]

_LINE_NUMBER_PADDING = 6


class _LineNumberArea(QWidget):
    """The gutter: paints block numbers, never takes keyboard focus or input."""

    def __init__(self, editor: LineNumberedPlainTextEdit) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event: QPaintEvent) -> None:
        self._editor.paint_line_numbers(event)


class LineNumberedPlainTextEdit(QPlainTextEdit):
    """``QPlainTextEdit`` with a right-aligned line-number gutter."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._line_number_area = _LineNumberArea(self)
        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self._update_line_number_area_width(0)

    def line_number_area_width(self) -> int:
        """Width the gutter needs for the widest block number plus padding."""
        digits = max(1, len(str(max(1, self.blockCount()))))
        digit_width = self.fontMetrics().horizontalAdvance("9")
        return 2 * _LINE_NUMBER_PADDING + digit_width * digits

    def _update_line_number_area_width(self, _block_count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(
                0, rect.y(), self._line_number_area.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        contents = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(
                contents.left(),
                contents.top(),
                self.line_number_area_width(),
                contents.height(),
            )
        )

    def paint_line_numbers(self, event: QPaintEvent) -> None:
        """Draw the visible block numbers (called by the gutter)."""
        painter = QPainter(self._line_number_area)
        palette = self.palette()
        painter.fillRect(event.rect(), palette.color(QPalette.ColorRole.Window))
        number_color = palette.color(QPalette.ColorRole.PlaceholderText)
        if not number_color.isValid():
            number_color = palette.color(QPalette.ColorRole.WindowText)
        painter.setPen(number_color)

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        offset = self.contentOffset()
        top = round(self.blockBoundingGeometry(block).translated(offset).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        gutter_right = self._line_number_area.width() - _LINE_NUMBER_PADDING
        line_height = self.fontMetrics().height()
        flags = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        painter.setClipRect(event.rect())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(0, top, gutter_right, line_height, flags, str(block_number + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1
