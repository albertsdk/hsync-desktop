# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Names for controls that show no text a screen reader could read.

An icon-only button exposes its tooltip to sighted users only: assistive
technology reads the accessible name, which Qt derives from the button text.
These helpers set the visible hint and the spoken name from one string, so the
two cannot drift apart on a language change.
"""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QAbstractButton, QLineEdit

from hsync_desktop.i18n import tr

# Qt's own name for the action behind QLineEdit's built-in clear button.
_CLEAR_ACTION = "_q_qlineeditclearaction"


def label_icon_button(button: QAbstractButton, text: str) -> None:
    """Use *text* as the tooltip and the accessible name of an icon button."""
    button.setToolTip(text)
    button.setAccessibleName(text)


def label_line_edit(edit: QLineEdit, text: str) -> None:
    """Name a field that has a placeholder instead of a label.

    The placeholder disappears once the user types, and Qt does not report it
    as the name, so it is set as the accessible name too. The buttons Qt places
    inside the field (the clear button, a leading icon) are named as well: the
    clear button after what it does, an unnamed icon after the field. Call it
    again on a language change: an icon this helper named follows the field.
    """
    previous = edit.accessibleName()
    edit.setPlaceholderText(text)
    edit.setAccessibleName(text)
    for action in edit.findChildren(QAction):
        if action.objectName() == _CLEAR_ACTION:
            action.setText(tr("action.clear_text"))
        elif not action.text() or action.text() == previous:
            action.setText(text)
