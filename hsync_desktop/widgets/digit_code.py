# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""A fixed-length numeric code entry rendered as separate digit boxes.

The safety code of a temporary-share invite is compared out of band, so it is
typed rather than read from the invite: five boxes that advance on each digit
and behave like the PIN inputs of other applications.

Consumers: ``hsync_desktop.temporary_share.dialog.SafetyCodeDialog``.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent, QKeySequence, QRegularExpressionValidator
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

from hsync_desktop.i18n import tr

__all__ = ["DigitCodeInput"]


class DigitCodeInput(QWidget):
    """``length`` one-character numeric boxes that behave as one field."""

    code_completed = Signal()

    def __init__(self, length: int = 5, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._length = length
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        validator = QRegularExpressionValidator(r"[0-9]?", self)
        self._boxes: list[QLineEdit] = []
        # The code is the only input of its dialog: keep it centred with a
        # larger face so it is comfortable to type and easy to read.
        layout.addStretch(1)
        for index in range(length):
            box = QLineEdit(self)
            box.setObjectName(f"digitCodeBox{index}")
            box.setMaxLength(1)
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setValidator(validator)
            font = box.font()
            font.setPointSize(font.pointSize() + 8)
            box.setFont(font)
            box.setFixedWidth(56)
            box.setMinimumHeight(44)
            box.setProperty("codeDigit", True)
            box.installEventFilter(self)
            box.textChanged.connect(lambda text, i=index: self._on_digit(i, text))
            layout.addWidget(box)
            self._boxes.append(box)
        layout.addStretch(1)
        self._boxes[0].setAccessibleName(tr("temporary.join.code.prompt"))

    def boxes(self) -> list[QLineEdit]:
        """The digit fields, in order (visible for tests and focus handling)."""
        return list(self._boxes)

    def code(self) -> str:
        """The digits typed so far, in order (shorter than ``length`` while empty)."""
        return "".join(box.text() for box in self._boxes)

    def is_complete(self) -> bool:
        return len(self.code()) == self._length and self.code().isdigit()

    def clear(self) -> None:
        for box in self._boxes:
            box.clear()

    def focus_first(self) -> None:
        self._boxes[0].setFocus(Qt.FocusReason.OtherFocusReason)
        self._boxes[0].selectAll()

    def _focus(self, index: int) -> None:
        box = self._boxes[max(0, min(index, self._length - 1))]
        box.setFocus(Qt.FocusReason.OtherFocusReason)
        box.selectAll()

    def _on_digit(self, index: int, text: str) -> None:
        if text and index < self._length - 1:
            self._focus(index + 1)
        elif text and self.is_complete():
            self.code_completed.emit()

    def _fill_from_paste(self, text: str) -> None:
        digits = "".join(ch for ch in text if ch.isdigit())[: self._length]
        if not digits:
            return
        for box, digit in zip(self._boxes, digits, strict=False):
            box.setText(digit)
        self._focus(min(len(digits), self._length - 1))
        if self.is_complete():
            self.code_completed.emit()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if isinstance(watched, QLineEdit) and event.type() == QEvent.Type.KeyPress:
            key_event = event if isinstance(event, QKeyEvent) else None
            if key_event is not None:
                if key_event.matches(QKeySequence.StandardKey.Paste):
                    clipboard = QGuiApplication.clipboard()
                    if clipboard is not None:
                        self._fill_from_paste(clipboard.text())
                    return True
                if (
                    key_event.key() == Qt.Key.Key_Backspace
                    and not watched.text()
                    and (index := self._boxes.index(watched)) > 0
                ):
                    self._boxes[index - 1].clear()
                    self._focus(index - 1)
                    return True
        return super().eventFilter(watched, event)
