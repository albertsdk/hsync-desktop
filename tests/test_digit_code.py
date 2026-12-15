# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the five-box safety-code input and its join dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from hsync_desktop.i18n import tr
from hsync_desktop.temporary_share.dialog import SafetyCodeDialog
from hsync_desktop.widgets.digit_code import DigitCodeInput


class TestDigitCodeInput:
    def test_typing_advances_and_completes(self, qtbot):
        code = DigitCodeInput()
        qtbot.addWidget(code)
        code.show()
        qtbot.waitActive(code)
        boxes = code.boxes()
        boxes[0].setFocus()
        QApplication.processEvents()

        qtbot.keyClicks(boxes[0], "1")
        assert code.code() == "1"
        assert boxes[1].hasFocus()

        for index, digit in enumerate("2345", start=1):
            qtbot.keyClicks(boxes[index], digit)

        assert code.code() == "12345"
        assert code.is_complete() is True

    def test_backspace_on_an_empty_box_returns_to_the_previous_one(self, qtbot):
        code = DigitCodeInput()
        qtbot.addWidget(code)
        code.show()
        qtbot.waitActive(code)
        boxes = code.boxes()
        boxes[0].setFocus()
        QApplication.processEvents()
        qtbot.keyClicks(boxes[0], "7")
        boxes[1].setFocus()
        QApplication.processEvents()

        qtbot.keyClick(boxes[1], Qt.Key.Key_Backspace)
        QApplication.processEvents()

        assert code.code() == ""
        assert boxes[0].hasFocus()

    def test_paste_fills_every_box(self, qtbot):
        code = DigitCodeInput()
        qtbot.addWidget(code)
        code.show()
        boxes = code.boxes()
        QApplication.clipboard().setText("12 34-5")

        qtbot.keyClick(boxes[0], Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)

        assert code.code() == "12345"
        assert code.is_complete() is True

    def test_non_digits_are_rejected(self, qtbot):
        code = DigitCodeInput()
        qtbot.addWidget(code)
        code.show()

        qtbot.keyClicks(code.boxes()[0], "a")

        assert code.code() == ""

    def test_clear_empties_every_box(self, qtbot):
        code = DigitCodeInput()
        qtbot.addWidget(code)
        code.show()
        for index, digit in enumerate("12345"):
            qtbot.keyClicks(code.boxes()[index], digit)

        code.clear()

        assert code.code() == ""
        assert code.is_complete() is False


class TestSafetyCodeDialogLayout:
    def test_the_dialog_has_room_for_the_title_and_an_error(self, qtbot):
        dialog = SafetyCodeDialog("12345")
        qtbot.addWidget(dialog)
        assert dialog.minimumWidth() >= 460
        assert dialog.minimumHeight() >= 240

    def test_the_boxes_are_large_and_centred(self, qtbot):
        dialog = SafetyCodeDialog("12345")
        qtbot.addWidget(dialog)
        boxes = dialog._input.boxes()
        assert all(box.font().pointSize() >= 16 for box in boxes)
        layout = dialog._input.layout()
        assert layout is not None
        assert layout.itemAt(0).spacerItem() is not None
        assert layout.itemAt(layout.count() - 1).spacerItem() is not None


class TestSafetyCodeDialog:
    def _fill(self, dialog, text):
        for index, digit in enumerate(text):
            dialog._input.boxes()[index].setText(digit)

    def test_a_matching_code_accepts(self, qtbot):
        dialog = SafetyCodeDialog("12345")
        qtbot.addWidget(dialog)
        dialog.show()
        self._fill(dialog, "12345")

        dialog._join.click()

        assert dialog.result() == dialog.DialogCode.Accepted
        assert dialog.code() == ""

    def test_a_mismatch_stays_open_with_an_error(self, qtbot):
        dialog = SafetyCodeDialog("12345")
        qtbot.addWidget(dialog)
        dialog.show()
        # Completing the fifth digit submits immediately: the mismatch is
        # reported and the field is cleared for another attempt.
        self._fill(dialog, "54321")

        assert dialog.result() != dialog.DialogCode.Accepted
        assert not dialog._error.isHidden()
        assert dialog._error.text() == tr("temporary.join.code.mismatch")
        assert dialog.code() == ""

    def test_an_incomplete_code_reports_it(self, qtbot):
        dialog = SafetyCodeDialog("12345")
        qtbot.addWidget(dialog)
        dialog.show()
        self._fill(dialog, "12")

        dialog._join.click()

        assert dialog.result() != dialog.DialogCode.Accepted
        assert not dialog._error.isHidden()

    def test_cancel_rejects(self, qtbot):
        dialog = SafetyCodeDialog("12345")
        qtbot.addWidget(dialog)
        dialog.show()

        dialog.reject()

        assert dialog.result() == dialog.DialogCode.Rejected
