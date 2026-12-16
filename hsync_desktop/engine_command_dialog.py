# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Help → "Engine command…": the last run and a portable command template.

Two tabs keep two different artifacts apart: the **Last run** record is the
argv and environment the desktop launched, rendered without the app-internal
pipe options (their values are descriptors of the desktop's own process) and
with secrets redacted, while **Run it elsewhere** is derived from the current
settings and is meant to be pasted into a shell after the credentials are
filled in. Consumer: ``MainWindow._show_engine_command``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.engine.launch_snapshot import LaunchSnapshot
from hsync_desktop.engine.manual_command import ManualCommand
from hsync_desktop.fonts import monospace_font
from hsync_desktop.i18n import tr
from hsync_desktop.sync_stamp import format_absolute
from hsync_desktop.widgets.clipboard import copy_with_feedback


class EngineCommandDialog(QDialog):
    """Read-only view of the engine's command line, past and portable."""

    def __init__(
        self,
        actual: LaunchSnapshot | None,
        manual: ManualCommand | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._actual = actual
        self._manual = manual
        self._build_ui()

    def _build_ui(self) -> None:
        self.setModal(True)
        self.setMinimumSize(720, 520)
        self.setWindowTitle(tr("engine.command.title"))

        layout = QVBoxLayout(self)
        self._tabs = QTabWidget(self)
        self._tabs.setObjectName("engineCommandTabs")
        layout.addWidget(self._tabs, 1)

        self._tabs.addTab(self._build_actual_tab(), tr("engine.command.tab.last_run"))
        self._tabs.addTab(self._build_manual_tab(), tr("engine.command.tab.manual"))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if self._actual is None:
            self._tabs.setCurrentIndex(1)

    @staticmethod
    def _text_view(object_name: str) -> QPlainTextEdit:
        """A read-only, non-wrapping monospace block."""
        edit = QPlainTextEdit()
        edit.setObjectName(object_name)
        edit.setReadOnly(True)
        edit.setFont(monospace_font())
        edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        return edit

    def _build_actual_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self._actual_subtitle = QLabel(tab)
        self._actual_subtitle.setObjectName("lastRunSubtitle")
        self._actual_subtitle.setWordWrap(True)
        layout.addWidget(self._actual_subtitle)

        self._actual_text = self._text_view("lastRunText")
        layout.addWidget(self._actual_text, 1)

        self._actual_copy = QPushButton(tr("engine.command.copy"), tab)
        self._actual_copy.setObjectName("lastRunCopy")
        copy_row = QHBoxLayout()
        copy_row.addStretch()
        copy_row.addWidget(self._actual_copy)
        layout.addLayout(copy_row)

        self._actual_hint = QLabel(tr("engine.command.hint_actual"), tab)
        self._actual_hint.setObjectName("lastRunHint")
        self._actual_hint.setWordWrap(True)
        layout.addWidget(self._actual_hint)

        if self._actual is None:
            self._actual_subtitle.setText(tr("engine.command.no_run"))
            self._actual_copy.setEnabled(False)
        else:
            self._actual_subtitle.setText(
                tr("engine.command.last_run").format(time=format_absolute(self._actual.started_at))
            )
            self._actual_text.setPlainText(self._actual.to_text())
            self._actual_copy.clicked.connect(self._copy_actual)
        return tab

    def _build_manual_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self._manual_intro = QLabel(tab)
        self._manual_intro.setObjectName("manualIntro")
        self._manual_intro.setWordWrap(True)
        layout.addWidget(self._manual_intro)

        self._manual_command_label = QLabel(tab)
        self._manual_command_label.setObjectName("manualCommandLabel")
        layout.addWidget(self._manual_command_label)

        self._manual_command_text = self._text_view("manualCommandText")
        self._manual_command_text.setFixedHeight(88)
        self._manual_command_copy = QPushButton(tr("engine.command.copy"), tab)
        self._manual_command_copy.setObjectName("manualCommandCopy")
        command_row = QHBoxLayout()
        command_row.addWidget(self._manual_command_text, 1)
        command_row.addWidget(self._manual_command_copy, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(command_row)

        self._manual_env_label = QLabel(tab)
        self._manual_env_label.setObjectName("manualEnvLabel")
        layout.addWidget(self._manual_env_label)

        self._manual_env_text = self._text_view("manualEnvText")
        self._manual_env_copy = QPushButton(tr("engine.command.copy"), tab)
        self._manual_env_copy.setObjectName("manualEnvCopy")
        env_row = QHBoxLayout()
        env_row.addWidget(self._manual_env_text, 1)
        env_row.addWidget(self._manual_env_copy, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(env_row, 1)

        self._manual_keyless = QLabel(tab)
        self._manual_keyless.setObjectName("manualKeyless")
        self._manual_keyless.setWordWrap(True)
        layout.addWidget(self._manual_keyless)

        self._manual_hint = QLabel(tr("engine.command.manual.hint"), tab)
        self._manual_hint.setObjectName("manualHint")
        self._manual_hint.setWordWrap(True)
        layout.addWidget(self._manual_hint)

        if self._manual is None:
            self._manual_intro.setText(tr("engine.command.no_folder"))
            self._manual_command_label.setEnabled(False)
            self._manual_env_label.setEnabled(False)
            self._manual_command_copy.setEnabled(False)
            self._manual_env_copy.setEnabled(False)
            self._manual_keyless.hide()
        else:
            self._manual_intro.setText(tr("engine.command.manual.intro"))
            self._manual_command_label.setText(tr("engine.command.manual.command_label"))
            self._manual_env_label.setText(tr("engine.command.manual.env_label"))
            self._manual_command_text.setPlainText(self._manual.command_line)
            self._manual_env_text.setPlainText(self._manual.env_file)
            self._manual_command_copy.clicked.connect(self._copy_manual_command)
            self._manual_env_copy.clicked.connect(self._copy_manual_env)
            if self._manual.keyless:
                self._manual_keyless.setText(tr("engine.command.manual.keyless"))
            else:
                self._manual_keyless.hide()
        return tab

    def _copy(self, button: QPushButton, text: str) -> None:
        copy_with_feedback(
            button,
            text,
            copied_text=tr("engine.command.copied"),
            restore_text=tr("engine.command.copy"),
        )

    def _copy_actual(self) -> None:
        if self._actual is not None:
            self._copy(self._actual_copy, self._actual.to_text())

    def _copy_manual_command(self) -> None:
        if self._manual is not None:
            self._copy(self._manual_command_copy, self._manual.command_line)

    def _copy_manual_env(self) -> None:
        if self._manual is not None:
            self._copy(self._manual_env_copy, self._manual.env_file)
