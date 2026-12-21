# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Item delegate that draws the transfer table's progress bar."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

# A thin track reads as a status line inside a row; a full-height native bar
# with the number painted over it dominated the list.
BAR_HEIGHT = 4
_GAP = 6
_TRACK_ALPHA = 60


def progress_text(progress: int) -> str:
    """The percentage shown next to the bar (and read by screen readers)."""
    return f"{progress}%"


def bar_geometry(rect: QRect, text_width: int) -> tuple[QRectF, QRect]:
    """The bar track and the percentage box inside the cell *rect*.

    The text box has a fixed width (that of "100%"), so the bars of every row
    start and end at the same x and the numbers line up.
    """
    margin = 4
    text_box = QRect(rect.right() - margin - text_width + 1, rect.top(), text_width, rect.height())
    width = max(0, text_box.left() - _GAP - (rect.left() + margin))
    top = rect.top() + (rect.height() - BAR_HEIGHT) / 2
    return QRectF(rect.left() + margin, top, width, BAR_HEIGHT), text_box


class ProgressBarDelegate(QStyledItemDelegate):
    """A thin accent bar with the percentage beside it, not over it."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        # The row background (selection, alternate colour, hover) comes first:
        # skipping it left the progress cell unhighlighted in a selected row.
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, opt, painter, widget)

        progress = index.data(Qt.ItemDataRole.UserRole)
        if progress is None or progress < 0:
            return
        progress = min(int(progress), 100)

        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        palette = opt.palette
        text_colour = palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        fill = text_colour if selected else palette.color(QPalette.ColorRole.Highlight)
        track = QColor(text_colour)
        track.setAlpha(_TRACK_ALPHA)

        metrics = opt.fontMetrics
        bar, text_box = bar_geometry(opt.rect, metrics.horizontalAdvance(progress_text(100)))

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        radius = BAR_HEIGHT / 2
        painter.setBrush(track)
        painter.drawRoundedRect(bar, radius, radius)
        if progress > 0:
            done = QRectF(bar)
            done.setWidth(max(BAR_HEIGHT, bar.width() * progress / 100))
            painter.setBrush(fill)
            painter.drawRoundedRect(done, radius, radius)
        painter.setPen(text_colour)
        painter.setFont(opt.font)
        painter.drawText(
            text_box,
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            progress_text(progress),
        )
        painter.restore()
