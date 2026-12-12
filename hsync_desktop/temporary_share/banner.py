# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Persistent temporary-share banner (title bar of the session).

The banner is the always-visible surface that tells the user a share is on, what
it may do, how many devices are connected and how long it has left. It carries
the invite action (creator, protected share) and the End action; everything else
stays in the dialogs. It never holds the passphrase.

Consumers: ``hsync_desktop.main_window.temporary_share``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from hsync_desktop.i18n import tr

__all__ = ["TemporaryShareBanner"]


class TemporaryShareBanner(QFrame):
    """Session banner with invite/end actions and a live detail line."""

    invite_requested = Signal()
    open_folder_requested = Signal()
    end_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("temporaryShareBanner")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            "#temporaryShareBanner {"
            "  background-color: rgba(13, 110, 253, 0.10);"
            "  border: 1px solid rgba(13, 110, 253, 0.35);"
            "  border-radius: 6px;"
            "}"
            "#temporaryShareTitle { font-weight: bold; }"
        )
        self._share_name = ""
        self._direction_key = "temporary.direction.exchange"
        self._participants = 0
        self._remaining = ""
        self._is_host = False
        self._open = False
        self._path_text = ""

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)
        text = QVBoxLayout()
        text.setSpacing(2)
        self._title = QLabel(self)
        self._title.setObjectName("temporaryShareTitle")
        self._detail = QLabel(self)
        self._detail.setWordWrap(True)
        self._path = QLabel(self)
        self._path.setWordWrap(True)
        text.addWidget(self._title)
        text.addWidget(self._detail)
        text.addWidget(self._path)
        layout.addLayout(text, 1)
        self._invite_btn = QPushButton(tr("temporary.banner.invite"), self)
        self._invite_btn.clicked.connect(self.invite_requested)
        layout.addWidget(self._invite_btn)
        self._open_folder_btn = QPushButton(tr("temporary.banner.open_folder"), self)
        self._open_folder_btn.clicked.connect(self.open_folder_requested)
        layout.addWidget(self._open_folder_btn)
        self._end_btn = QPushButton(tr("temporary.banner.end"), self)
        self._end_btn.clicked.connect(self.end_requested)
        layout.addWidget(self._end_btn)
        self.retranslate()

    def set_state(
        self,
        *,
        share_name: str,
        direction_key: str,
        participants: int,
        remaining: str,
        is_host: bool,
        is_open: bool,
        path_text: str = "",
    ) -> None:
        """Apply the session facts; every field is already localized."""
        self._share_name = share_name
        self._direction_key = direction_key
        self._participants = participants
        self._remaining = remaining
        self._is_host = is_host
        self._open = is_open
        self._path_text = path_text
        self.retranslate()

    def set_participants(self, participants: int) -> None:
        self._participants = participants
        self.retranslate()

    def set_remaining(self, remaining: str) -> None:
        self._remaining = remaining
        self.retranslate()

    def retranslate(self) -> None:
        # The generated name is never shown in the main window: the banner says
        # what the session is, and the exact path appears only in operational
        # dialogs (invite/end/recovery).
        self._title.setText(tr("temporary.banner.generic"))
        detail = tr(self._direction_key)
        if self._is_host and self._open:
            detail = f"{detail} · {tr('temporary.banner.open')}"
        else:
            detail = f"{detail} · " + tr("temporary.banner.participants").replace(
                "{count}", str(self._participants)
            )
        if self._remaining:
            detail = f"{detail} · {self._remaining}"
        self._detail.setText(detail)
        self._path.setText(self._path_text)
        self._path.setVisible(bool(self._path_text))
        self._invite_btn.setVisible(self._is_host)
        self._invite_btn.setText(tr("temporary.banner.invite"))
        self._open_folder_btn.setText(tr("temporary.banner.open_folder"))
        self._end_btn.setText(tr("temporary.banner.end"))
