# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the ignore-rules editor dialog (formerly "Edit .hsyncignore")."""

from __future__ import annotations

import os
import stat

import pytest
from hsync_common.constants import HSYNCIGNORE_FILENAME
from PySide6.QtWidgets import QDialogButtonBox

import hsync_desktop.settings.hsyncignore_dialog as dialog_mod
from hsync_desktop.i18n import tr
from hsync_desktop.settings.hsyncignore_dialog import HsyncIgnoreEditorDialog


def _dialog(qtbot, tmp_path):
    dlg = HsyncIgnoreEditorDialog(tmp_path)
    qtbot.addWidget(dlg)
    return dlg


class TestUi:
    def test_title_uses_friendly_name(self, qtbot, tmp_path):
        dlg = _dialog(qtbot, tmp_path)
        assert dlg.windowTitle() == tr("hsyncignore.title")

    def test_the_editor_has_a_line_number_gutter(self, qtbot, tmp_path):
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QPaintEvent

        from hsync_desktop.widgets.code_editor import LineNumberedPlainTextEdit

        dlg = _dialog(qtbot, tmp_path)
        assert isinstance(dlg._editor, LineNumberedPlainTextEdit)

        one_digit = dlg._editor.line_number_area_width()
        text = "\n".join(str(index) for index in range(120))
        dlg._editor.setPlainText(text)

        # The gutter widens for three-digit numbers and never becomes text.
        assert dlg._editor.line_number_area_width() > one_digit
        assert dlg._editor.toPlainText() == text
        # Exercise the paint path so a drawing error fails the test.
        dlg._editor.paint_line_numbers(QPaintEvent(QRect(0, 0, 40, 60)))

    def test_buttons_use_app_theme_icons(self, qtbot, tmp_path):
        dlg = _dialog(qtbot, tmp_path)
        box: QDialogButtonBox = dlg.findChild(QDialogButtonBox)
        ok = box.button(QDialogButtonBox.StandardButton.Ok)
        cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        assert ok is not None and not ok.icon().isNull()
        assert cancel is not None and not cancel.icon().isNull()
        assert ok.text() == tr("settings.save")
        assert cancel.text() == tr("settings.cancel")


class TestSave:
    def test_save_writes_the_ignore_file(self, qtbot, tmp_path):
        dlg = _dialog(qtbot, tmp_path)
        dlg._editor.setPlainText("*.log\n/build/\n")
        dlg._on_save()
        written = (tmp_path / HSYNCIGNORE_FILENAME).read_text(encoding="utf-8")
        assert written == "*.log\n/build/\n"

    @pytest.mark.skipif(
        os.name != "posix", reason="POSIX file modes; Windows chmod only toggles read-only"
    )
    def test_save_keeps_the_file_mode(self, qtbot, tmp_path):
        """The file is synchronised: its permissions travel to the peers."""
        target = tmp_path / HSYNCIGNORE_FILENAME
        target.write_text("*.log\n", encoding="utf-8")
        os.chmod(target, 0o640)
        dlg = _dialog(qtbot, tmp_path)

        dlg._editor.setPlainText("*.log\n/build/\n")
        dlg._on_save()

        assert stat.S_IMODE(target.stat().st_mode) == 0o640


class TestUnreadableFile:
    """Save must never overwrite rules the editor could not read."""

    @staticmethod
    def _dialog_quietly(qtbot, tmp_path, monkeypatch, warnings):
        """Build the dialog with the warning recorded instead of shown."""
        monkeypatch.setattr(
            dialog_mod.QMessageBox,
            "warning",
            staticmethod(lambda _parent, _title, message, *a, **k: warnings.append(message)),
        )
        return _dialog(qtbot, tmp_path)

    def test_a_non_utf8_file_disables_save(self, qtbot, tmp_path, monkeypatch):
        target = tmp_path / HSYNCIGNORE_FILENAME
        raw = b"*.log\n\xff\xfe broken\n"
        target.write_bytes(raw)
        warnings: list[str] = []

        dlg = self._dialog_quietly(qtbot, tmp_path, monkeypatch, warnings)

        # The editor is empty, so saving would destroy the rules it never showed.
        assert dlg._editor.isReadOnly()
        assert not dlg._btn_save.isEnabled()
        assert warnings and str(target) not in warnings[0]
        # Even a programmatic accept must not wipe the file.
        dlg._on_save()
        assert target.read_bytes() == raw
