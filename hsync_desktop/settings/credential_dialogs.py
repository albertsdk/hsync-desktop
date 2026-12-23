# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Dialogs that prompt for the server API key and the p2p key."""

from __future__ import annotations

from hsync_common.protocol.rdv_tokens import (
    WeakGroupPassphrase,
    derive_group_key,
    validate_group_passphrase,
)
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG
from hsync_desktop.credential_store_ui import warn_credential_store_unavailable
from hsync_desktop.crypto import CredentialStoreUnavailable, load_secret, store_secret
from hsync_desktop.docs_links import GROUP_KEY, SECRETS
from hsync_desktop.fonts import monospace_font
from hsync_desktop.i18n import tr
from hsync_desktop.ui.loader import load_ui_widget
from hsync_desktop.widgets.clipboard import copy_with_feedback
from hsync_desktop.widgets.links import help_link, insert_help_link_above
from hsync_desktop.widgets.secret_reveal import add_reveal_toggle
from hsync_desktop.widgets.text import escape_mnemonics


class _SecretDialog(QDialog):
    """Base for the "type a secret" prompts (API key, p2p shared password).

    Both dialogs are the same surface — a prompt, an error line, one masked
    input and a Save/Cancel box loaded from a ``.ui`` resource — so the layout,
    the text wiring, the secret loading and the button plumbing live here once.
    A subclass names its resource, translation prefix and secret setting, and
    supplies the acceptance rule; it never repeats the widget wiring.
    """

    #: ``.ui`` resource name passed to ``load_ui_widget``.
    _UI_NAME: str = ""
    #: Translation namespace, e.g. ``apikey`` for ``apikey.title``.
    _TR_PREFIX: str = ""
    #: ``QSettings`` key the secret is stored under.
    _SECRET_SETTING: str = ""
    #: ``objectName`` of the secret ``QLineEdit`` inside the ``.ui`` resource.
    _FIELD_NAME: str = ""
    #: ``QSettings`` key recording how the secret was entered (subclass-specific).
    _MODE_SETTING: str | None = None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._load_ui()
        self._populate()

    def _tr(self, key: str) -> str:
        """Translate *key* inside this dialog's namespace."""
        return tr(f"{self._TR_PREFIX}.{key}")

    def _load_ui(self) -> None:
        """Load the ``.ui`` resource and bind its widgets."""
        load_ui_widget(self._UI_NAME, self)
        self.setWindowTitle(self._tr("title"))

        self._lbl_error: QLabel = self.findChild(QLabel, "lblError")  # type: ignore[assignment]
        self._lbl_prompt: QLabel = self.findChild(QLabel, "lblPrompt")  # type: ignore[assignment]
        self._lbl_key_label: QLabel = self.findChild(QLabel, "lblKeyLabel")  # type: ignore[assignment]
        self._secret_edit: QLineEdit = self.findChild(  # type: ignore[assignment]
            QLineEdit, self._FIELD_NAME
        )
        self._button_box: QDialogButtonBox = self.findChild(  # type: ignore[assignment]
            QDialogButtonBox, "buttonBox"
        )

    def _populate(self) -> None:
        """Translate the labels, load the stored secret and build the buttons."""
        self._lbl_error.setText(self._tr("error_message"))
        self._lbl_prompt.setText(self._tr("prompt"))
        self._lbl_key_label.setText(self._tr("label"))
        self._secret_edit.setPlaceholderText(self._tr("label"))

        settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
        self._loaded_secret = load_secret(self._SECRET_SETTING, settings=settings)
        self._secret_edit.setText(self._loaded_secret)

        self._button_box.addButton(
            escape_mnemonics(self._tr("save")), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self._button_box.addButton(self._tr("cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        self._button_box.accepted.connect(self._on_save)
        self._button_box.rejected.connect(self.reject)
        insert_help_link_above(self._button_box, "help.open_guide", SECRETS)

        self._secret_edit.setFocus()

    def _validate_secret(self, secret: str) -> str | None:
        """Return a translated warning for an unacceptable *secret*, else None.

        The default rejects an empty value; a subclass adds its own rule.
        """
        return None if secret else self._tr("prompt")

    def _store_secret(self, secret: str) -> None:
        """Persist an accepted *secret* (subclass responsibility)."""
        raise NotImplementedError

    def _on_save(self) -> None:
        """Validate the input and store it, or warn and keep the dialog open."""
        secret = self._secret_edit.text().strip()
        warning = self._validate_secret(secret)
        if warning is not None:
            QMessageBox.warning(self, self._tr("title"), warning)
            return
        try:
            self._store_secret(secret)
        except CredentialStoreUnavailable as exc:
            warn_credential_store_unavailable(self, exc)
            return
        self.accept()


def _active_share_account(settings: QSettings, key: str) -> str:
    """The active share's own credential-store account for *key*."""
    # ``shares.store`` imports the wizard package, which imports this module.
    from hsync_desktop.shares.store import ShareStore

    return ShareStore(settings).secret_account(key)


class ApiKeyDialog(_SecretDialog):
    """Dialog to prompt for API key when authentication fails."""

    _UI_NAME = "api_key_dialog"
    _TR_PREFIX = "apikey"
    _SECRET_SETTING = "connection/api_key"
    _FIELD_NAME = "editApiKey"

    def _store_secret(self, secret: str) -> None:
        """Save the API key in the active share's own account."""
        settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
        store_secret(
            self._SECRET_SETTING,
            secret,
            settings=settings,
            account=_active_share_account(settings, self._SECRET_SETTING),
        )


# ─── p2p Key Dialog ─────────────────────────────────────────────────────────


class P2PKeyDialog(_SecretDialog):
    """Dialog to prompt for p2p key when p2p authentication fails."""

    _UI_NAME = "p2p_key_dialog"
    _TR_PREFIX = "p2pauth"
    _SECRET_SETTING = "p2p/key"
    _FIELD_NAME = "editP2PKey"
    _MODE_SETTING = "p2p/key_mode"

    def _validate_secret(self, secret: str) -> str | None:
        """Reject an empty value and a password below the client's strength floor."""
        if not secret:
            return self._tr("prompt")
        try:
            validate_group_passphrase(secret)
        except WeakGroupPassphrase as exc:
            return self._tr(f"error.{exc.code}")
        return None

    def _store_secret(self, secret: str) -> None:
        """Save the password, remember it is a passphrase and remind about the key."""
        settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
        store_secret(
            self._SECRET_SETTING,
            secret,
            settings=settings,
            account=_active_share_account(settings, self._SECRET_SETTING),
        )
        settings.setValue(self._MODE_SETTING or "p2p/key_mode", "passphrase")
        # A changed password invalidates the key a configured discovery server
        # was provisioned with; point the user at the new line before closing.
        if secret != self._loaded_secret:
            self._maybe_remind_rdv_key_update(secret)

    def _maybe_remind_rdv_key_update(self, p2p_key: str) -> None:
        """After a password change, remind about the discovery-server key.

        Only when a discovery server is configured (otherwise there is no key
        file to keep in sync). The reminder offers to open the masked
        group-key dialog with the new ``bucket=<key>`` line.
        """
        s = QSettings(SETTINGS_ORG, SETTINGS_APP)
        if not str(s.value("p2p/rendezvous_server_endpoints", "", str)).strip():
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("p2pauth.rdv_key_update_title"))
        box.setText(tr("p2pauth.rdv_key_update_msg"))
        show_btn = box.addButton(
            escape_mnemonics(tr("settings.show_group_key")),
            QMessageBox.ButtonRole.ActionRole,
        )
        close_btn = box.addButton(tr("p2pauth.cancel"), QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(close_btn)
        box.exec()
        if box.clickedButton() is show_btn:
            bucket = str(s.value("sync/bucket", "", str)).strip()
            GroupKeyDialog(resolve_group_key(p2p_key, "passphrase"), bucket, self).exec()


def resolve_group_key(secret: str, key_mode: str) -> str:
    """Return the group key a discovery server expects for this shared secret.

    The desktop field always accepts a *shared password* (the group key is
    derived with scrypt) except for legacy installs that stored a raw 32+
    character key (``key_mode == "raw"``), which is already the key itself.
    The server derives its bucket tokens from this same 64-hex key, so this is
    the exact value an operator needs in the ``bucket=<key>`` line of a
    protected or private discovery server — see
    ``hsync_common.protocol.rdv_tokens::derive_group_key``.
    """
    if key_mode == "raw":
        return secret
    return derive_group_key(secret)


class GroupKeyDialog(QDialog):
    """Reveal/copy the group key a protected discovery server expects.

    There is no token for the user to type: the app derives the key from the
    Shared password (Settings → p2p Mode). This dialog shows the resulting
    ``bucket=<key>`` line as a single masked secret — the exact line an
    operator adds to the server's key file — with the same reveal toggle as
    the password fields, and reminds that it is every bit as sensitive as the
    password. The key never appears unmasked outside that one field.
    """

    def __init__(self, group_key: str, bucket: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bucket_line = f"{bucket}={group_key}" if bucket else f"<bucket>={group_key}"
        self._build_ui()
        self._apply_translations()

    def _build_ui(self) -> None:
        self.setModal(True)
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)

        self._lbl_intro = QLabel(self)
        self._lbl_intro.setWordWrap(True)
        layout.addWidget(self._lbl_intro)

        # Static caption: explains what to do with the secret without carrying
        # it, so the key exists only inside the masked field below.
        self._lbl_caption = QLabel(self)
        self._lbl_caption.setWordWrap(True)
        layout.addWidget(self._lbl_caption)

        # The full provisioning line, masked by default: it is as sensitive as
        # the password, so no part of it may render in clear at open time.
        self._key_edit = QLineEdit(self)
        self._key_edit.setReadOnly(True)
        self._key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._key_edit.setText(self._bucket_line)
        self._key_edit.setFont(monospace_font())
        self._reveal = add_reveal_toggle(self._key_edit)
        layout.addWidget(self._key_edit)

        self._lbl_warning = QLabel(self)
        self._lbl_warning.setWordWrap(True)
        layout.addWidget(self._lbl_warning)
        layout.addWidget(help_link("help.open_guide", GROUP_KEY, icon="help-about"))

        # Copy + Close
        self._btn_copy = QPushButton(self)
        self._btn_copy.clicked.connect(self._on_copy)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        box.rejected.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.addWidget(self._btn_copy)
        buttons.addStretch()
        buttons.addWidget(box)
        layout.addLayout(buttons)

    def _on_copy(self) -> None:
        copy_with_feedback(
            self._btn_copy,
            self._bucket_line,
            copied_text=tr("group_key.copied"),
            restore_text=tr("group_key.copy"),
        )

    def _apply_translations(self) -> None:
        self.setWindowTitle(tr("group_key.title"))
        self._lbl_intro.setText(tr("group_key.intro"))
        self._lbl_caption.setText(tr("group_key.caption"))
        self._lbl_warning.setText(tr("group_key.warning"))
        self._btn_copy.setText(tr("group_key.copy"))
