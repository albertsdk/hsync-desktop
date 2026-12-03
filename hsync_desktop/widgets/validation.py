# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Inline field validation shared by the settings dialog and the setup wizard.

A preferences window that applies every change immediately has no place for a
modal veto: it renders the problem next to the field that caused it and leaves
the rest of the form usable. ``InlineError`` is the label, ``set_field_error``
marks the field itself (the ``[error="true"]`` border in ``themes.py``) and
clears both when the message is empty.

Consumers: ``hsync_desktop/settings/instant_apply.py`` (the settings dialog's
per-field commits) and ``hsync_desktop/wizard/widgets.py`` (re-exported for the
wizard pages).
"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

__all__ = ["InlineError", "set_field_error"]


class InlineError(QLabel):
    """An inline error label tied to one field (hidden when empty)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlineError")
        self.setWordWrap(True)
        self.setVisible(False)

    def show_message(self, message: str) -> None:
        self.setText(message)
        self.setVisible(bool(message))


def set_field_error(field: QWidget, error: InlineError, message: str) -> None:
    """Mark *field* invalid and render *message* (empty clears the state)."""
    field.setProperty("error", bool(message))
    field.style().unpolish(field)
    field.style().polish(field)
    error.show_message(message)
