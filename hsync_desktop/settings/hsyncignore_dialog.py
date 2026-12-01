# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Editor for the `.hsyncignore` file at the bucket root."""

from __future__ import annotations

from pathlib import Path

from hsync_common.ignore import IgnoreMatcher
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.docs_links import IGNORE_RULES
from hsync_desktop.i18n import tr
from hsync_desktop.icons import style_ok_cancel_button_box
from hsync_desktop.settings.ignore_rules import (
    extra_ignore_patterns,
    read_rules,
    write_rules,
)
from hsync_desktop.widgets.code_editor import LineNumberedPlainTextEdit
from hsync_desktop.widgets.links import insert_help_link_above


class HsyncIgnoreEditorDialog(QDialog):
    """Simple text editor for the `.hsyncignore` file at the bucket root."""

    def __init__(self, bucket_root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bucket_root = bucket_root

        self.setWindowTitle(tr("hsyncignore.title"))
        self.resize(560, 420)

        layout = QVBoxLayout(self)
        self._lbl_desc = QLabel(tr("hsyncignore.description"), self)
        self._lbl_desc.setWordWrap(True)
        layout.addWidget(self._lbl_desc)

        self._editor = LineNumberedPlainTextEdit(self)
        self._editor.setPlaceholderText("# Example:\n# /build/\n# *.log\n# !important.log\n")
        layout.addWidget(self._editor, 1)

        # Preview the rules as typed: "what does this actually exclude?" is the
        # question the editor exists to answer, and it cannot be answered by
        # reading the patterns.
        self._btn_preview = QPushButton(tr("hsyncignore.preview"), self)
        self._btn_preview.setToolTip(tr("tip.hsyncignore_preview"))
        self._btn_preview.clicked.connect(self._on_preview)
        layout.addWidget(self._btn_preview)

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        # Save/Cancel with the app-theme button icons (SettingsDialog style).
        style_ok_cancel_button_box(button_box)
        button_box.accepted.connect(self._on_save)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)
        insert_help_link_above(button_box, "help.open_guide", IGNORE_RULES)
        # Kept for ``_load_file``: a file that cannot be read disables it, so an
        # empty editor can never overwrite rules nobody managed to load.
        self._btn_save = button_box.button(QDialogButtonBox.StandardButton.Ok)

        self._load_file()

    def _load_file(self) -> None:
        """Load the existing ``.hsyncignore``, or refuse to save over it.

        A read failure (permissions, a non-UTF-8 file) leaves the editor empty,
        so saving would destroy content that was never shown: the file is put in
        read-only mode and Save is disabled with the reason on it.
        """
        try:
            text = read_rules(self._bucket_root)
        except (OSError, UnicodeDecodeError) as exc:
            self._editor.setReadOnly(True)
            self._btn_save.setEnabled(False)
            self._btn_save.setToolTip(tr("hsyncignore.read_error").format(error=exc))
            QMessageBox.warning(
                self,
                tr("hsyncignore.title"),
                tr("hsyncignore.read_error").format(error=exc),
            )
            return
        if text:
            self._editor.setPlainText(text)

    def _on_preview(self) -> None:
        """Report what the rules currently in the editor would exclude.

        The matcher is built over the editor's text rather than the file, so
        the answer covers rules that are not saved yet; that is why the report
        it opens offers no "edit the rules" button.
        """
        # Imported here: the report opens this dialog, so a module-level import
        # would close the cycle between the two.
        from hsync_desktop.file_panel.exclusions_dialog import ExclusionsDialog

        matcher = IgnoreMatcher(
            str(self._bucket_root),
            extra_ignore_patterns(),
            ignore_text=self._editor.toPlainText(),
        )
        ExclusionsDialog(str(self._bucket_root), matcher, self, editable=False).exec()

    def _on_save(self) -> None:
        """Write the editor content to the ``.hsyncignore`` file."""
        if self._editor.isReadOnly():
            # The rules could not be read: Save is disabled, and a programmatic
            # accept must not turn an empty buffer into a wipe.
            return
        try:
            write_rules(self._bucket_root, self._editor.toPlainText())
        except OSError as exc:
            QMessageBox.critical(
                self,
                tr("hsyncignore.title"),
                tr("hsyncignore.write_error").format(error=exc),
            )
            return
        self.accept()
