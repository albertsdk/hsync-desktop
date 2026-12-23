# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The warning shown when the OS credential store refuses a secret.

Consumers: ``hsync_desktop/settings/share_editor.py``,
``hsync_desktop/settings/credential_dialogs.py`` and
``hsync_desktop/wizard/dialog.py``: every place that saves a secret.
"""

from __future__ import annotations

from loguru import logger as log
from PySide6.QtWidgets import QMessageBox, QWidget

from hsync_desktop.crypto import CredentialStoreUnavailable
from hsync_desktop.i18n import tr


def warn_credential_store_unavailable(parent: QWidget, exc: CredentialStoreUnavailable) -> None:
    """Log *exc* and tell the user the secret was not saved, and why."""
    log.error(f"OS credential store unavailable: {exc}")
    QMessageBox.warning(
        parent,
        tr("credential_store.unavailable_title"),
        tr("credential_store.unavailable_msg"),
    )
