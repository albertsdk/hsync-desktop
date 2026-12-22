# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Text helpers: ``&`` mnemonics and the width of a wrapped caption.

``QGroupBox``, ``QAbstractButton`` and the tab bar consume an ampersand as a
shortcut marker and underline the character after it, so a translated label such
as "Share & Path" would render as "Share_Path" (the space gets underlined).
Menus are the opposite case: there the single ``&`` *is* the Alt shortcut and
must stay untouched.

Consumers: ``settings/tab_layout.py``, ``settings/tab_translations.py``,
``settings/credential_dialogs.py`` and ``wizard/pages/connection.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtGui import QFontMetrics

__all__ = ["escape_mnemonics", "two_line_width"]


def escape_mnemonics(text: str) -> str:
    """Return *text* with every ``&`` doubled, so Qt renders it literally.

    Apply it only at the sinks that parse mnemonics (group-box titles, button
    text, tab labels). A ``QLabel`` without a buddy, the combo-box items and the
    message boxes already display the ampersand and must receive the raw string.
    """

    return text.replace("&", "&&")


def two_line_width(metrics: QFontMetrics, text: str) -> int:
    """The narrowest width at which *text* word-wraps to two lines at most.

    Tries every break between words and keeps the one whose longer line is the
    shortest. Text without spaces (Chinese, Japanese) cannot break there and
    gets its full width.
    """
    words = text.split()
    if len(words) < 2:
        return metrics.horizontalAdvance(text)
    return (
        min(
            max(
                metrics.horizontalAdvance(" ".join(words[:split])),
                metrics.horizontalAdvance(" ".join(words[split:])),
            )
            for split in range(1, len(words))
        )
        + 1
    )  # QLabel rounds sub-pixel advances; one pixel keeps the break where computed.
