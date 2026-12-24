# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Hand a local file or folder over to the desktop's default application.

``QDesktopServices.openUrl`` reports a missing handler by returning ``False``
instead of raising, so a caller that only catches exceptions turns that failure
into a click that does nothing. Every "open" action goes through
:func:`open_local_path`, which warns on both.
"""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QWidget

from hsync_desktop.i18n import tr

__all__ = ["open_local_path"]


def open_local_path(parent: QWidget | None, path: str) -> bool:
    """Open *path* with the default application; warn and return False on failure."""
    try:
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    except Exception as exc:
        opened = False
        message = str(exc)
    else:
        message = ""
    if not opened:
        QMessageBox.warning(
            parent,
            tr("ctx.error_title"),
            tr("ctx.error_open").format(error=message or path),
        )
    return opened
