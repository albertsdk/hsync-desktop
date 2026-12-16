# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Copy a value to the clipboard and flash "Copied" on the button.

Consumers: the group-key dialog and the engine-command dialog, whose buttons
must confirm the copy without a second dialog. The timer is parented to the
button and reused on repeated clicks, so the label always returns to the
original text and no timer leaks with a short-lived dialog.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QAbstractButton

_TIMER_NAME = "copyFeedbackTimer"
_RESTORE_PROPERTY = "copyRestoreText"


def copy_with_feedback(
    button: QAbstractButton,
    text: str,
    *,
    copied_text: str,
    restore_text: str,
    restore_ms: int = 2000,
) -> None:
    """Copy *text* and show *copied_text* on *button* until the timer expires."""
    clipboard = QGuiApplication.clipboard()
    if clipboard is not None:
        clipboard.setText(text)
    button.setText(copied_text)
    button.setProperty(_RESTORE_PROPERTY, restore_text)

    timer = button.findChild(QTimer, _TIMER_NAME)
    if timer is None:
        timer = QTimer(button)
        timer.setObjectName(_TIMER_NAME)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: button.setText(str(button.property(_RESTORE_PROPERTY) or "")))
    timer.stop()
    timer.start(restore_ms)
