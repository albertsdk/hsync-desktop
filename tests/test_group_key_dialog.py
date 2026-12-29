# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the GUI group-key reveal (protected discovery servers).

A protected/private discovery server only introduces devices that know the
group key. There is no token to type: the desktop derives the key from the
Shared password (Settings → p2p Mode) and lets the user copy the ``bucket=<key>``
line for the server's key file.
"""

from __future__ import annotations

import pytest
from hsync_common.protocol.rdv_tokens import derive_group_key
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QLineEdit

import hsync_desktop.settings.share_editor as dialog_mod
from hsync_desktop.crypto import store_secret
from hsync_desktop.i18n import tr
from hsync_desktop.locales import de, en, es, fr, it, ja, nl, pl, pt, ru, zh
from hsync_desktop.settings.credential_dialogs import (
    GroupKeyDialog,
    resolve_group_key,
)
from hsync_desktop.widgets.text import escape_mnemonics
from tests._helpers import TEST_SHARE_ID, make_share_editor

ALL_MODULES = [en, it, de, fr, es, pt, zh, ru, nl, pl, ja]


@pytest.fixture
def dialog(qtbot, monkeypatch, tmp_path):
    """A ShareEditor backed by an isolated settings store."""
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(dialog_mod, "app_settings", lambda *a, **k: settings)
    dlg = make_share_editor(qtbot)
    qtbot.addWidget(dlg)
    return dlg


@pytest.fixture
def seeded_dialog(qtbot, monkeypatch, tmp_path):
    """A ShareEditor pre-seeded with a shared password + discovery server.

    The stored p2p secret sits in the (isolated) credential store, and the
    editor snapshots its derived key on load, so the password-change warning and
    the apply-time reminder can be exercised.
    """
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("p2p/enabled", True)
    store_secret(
        "p2p/key",
        "shared-password-1234",
        settings=settings,
        account=f"shares/{TEST_SHARE_ID}/p2p/key",
    )
    settings.setValue("p2p/rendezvous_server_endpoints", "rdv.example.net")
    settings.setValue("sync/bucket", "photos")
    monkeypatch.setattr(dialog_mod, "app_settings", lambda *a, **k: settings)
    dlg = make_share_editor(qtbot)
    qtbot.addWidget(dlg)
    return dlg


class _FakeMessageBox:
    """QMessageBox stand-in recording the buttons and returning a fixed choice."""

    class Icon:
        Warning = object()
        Information = object()

    class ButtonRole:
        ActionRole = object()
        AcceptRole = object()
        RejectRole = object()

    choice = "apply"  # "show" | "apply" | "cancel"

    def __init__(self, *args, **kwargs):
        self.buttons = {}
        self.title = ""
        self.text = ""

    def setIcon(self, icon):
        pass

    def setWindowTitle(self, title):
        self.title = title

    def setText(self, text):
        self.text = text

    def addButton(self, text, role):
        btn = object()
        self.buttons[text] = btn
        return btn

    def setDefaultButton(self, btn):
        pass

    def exec(self):
        return 0

    def clickedButton(self):
        labels = {
            "show": escape_mnemonics(tr("settings.show_group_key")),
            "apply": tr("settings.apply"),
            "cancel": tr("settings.cancel"),
        }
        return self.buttons[labels[self.choice]]


class TestResolveGroupKey:
    def test_the_key_belongs_to_the_password_and_the_share(self):
        key = resolve_group_key("a-shared-password-1234", "photos")
        assert key == derive_group_key("a-shared-password-1234", "photos")
        assert key != resolve_group_key("a-shared-password-1234", "music")


class TestGroupKeyDialog:
    def test_the_secret_lives_only_in_the_masked_field(self, qtbot):
        key = "a" * 64
        dlg = GroupKeyDialog(key, "photos")
        qtbot.addWidget(dlg)

        # One single surface carries the secret: the read-only masked field
        # holds the whole provisioning line. The labels explain, never echo it.
        assert dlg._key_edit.echoMode() == QLineEdit.EchoMode.Password
        assert dlg._key_edit.text() == "photos=" + key
        assert dlg._lbl_caption.text() == tr("group_key.caption")
        for label in (dlg._lbl_intro, dlg._lbl_caption, dlg._lbl_warning):
            assert key not in label.text()

        dlg._reveal.setChecked(True)
        assert dlg._key_edit.echoMode() == QLineEdit.EchoMode.Normal
        dlg._reveal.setChecked(False)
        assert dlg._key_edit.echoMode() == QLineEdit.EchoMode.Password

    def test_copy_puts_the_bucket_line_on_the_clipboard(self, qtbot):
        from PySide6.QtGui import QGuiApplication

        dlg = GroupKeyDialog("b" * 64, "photos")
        qtbot.addWidget(dlg)

        dlg._on_copy()

        clipboard = QGuiApplication.clipboard()
        assert clipboard is not None
        assert clipboard.text() == "photos=" + "b" * 64

    def test_a_missing_bucket_shows_the_placeholder(self, qtbot):
        dlg = GroupKeyDialog("c" * 64)
        qtbot.addWidget(dlg)
        assert dlg._key_edit.text() == "<bucket>=" + "c" * 64


class TestShowGroupKeyAction:
    def test_the_button_appears_with_a_rendezvous(self, dialog):
        assert dialog.btn_show_group_key is not None
        assert not dialog.p2p_rendezvous.text().strip()
        assert dialog.btn_show_group_key.isHidden()
        assert not dialog.btn_show_group_key.isEnabled()

        dialog.p2p_key.setText("a-shared-password-1234")
        assert dialog.btn_show_group_key.isHidden()

        dialog.p2p_rendezvous.setText("rdv.example.net")
        assert not dialog.btn_show_group_key.isHidden()
        assert dialog.btn_show_group_key.isEnabled()

    def test_a_missing_password_keeps_it_clickable(self, dialog):
        """A greyed-out button cannot say what it waits for: the click does."""
        dialog.p2p_rendezvous.setText("rdv.example.net")
        dialog.p2p_key.setText("")

        assert dialog.btn_show_group_key.isEnabled()

    def test_the_button_row_hides_without_a_discovery_server(self, dialog):
        dialog.p2p_key.setText("a-shared-password-1234")
        dialog.p2p_rendezvous.setText("rdv.example.net")
        assert not dialog.btn_show_group_key.isHidden()
        dialog.p2p_rendezvous.setText("")
        assert dialog.btn_show_group_key.isHidden()

    def test_click_opens_the_dialog_with_the_derived_key(self, dialog, monkeypatch):
        opened: list[tuple[str, str]] = []

        class _FakeGroupKeyDialog:
            def __init__(self, group_key: str, bucket: str, parent=None):
                opened.append((group_key, bucket))

            def exec(self):
                return None

        monkeypatch.setattr(dialog_mod, "GroupKeyDialog", _FakeGroupKeyDialog)
        dialog.p2p_key.setText("a-shared-password-1234")
        dialog.p2p_rendezvous.setText("rdv.example.net")
        dialog.bucket.setText("photos")

        dialog.btn_show_group_key.click()

        assert len(opened) == 1
        group_key, bucket = opened[0]
        assert len(group_key) == 64
        assert bucket == "photos"

    def test_the_button_warns_without_a_password(self, dialog, monkeypatch):
        warned: list[str] = []
        monkeypatch.setattr(
            dialog_mod.QMessageBox, "warning", lambda *a, **k: warned.append((a, k))
        )

        dialog._on_show_group_key()

        assert warned and warned[0][0][2] == tr("settings.show_group_key_no_password")


class TestPasswordChangeRendezvousReminder:
    def test_changing_the_password_shows_the_warning_row(self, seeded_dialog):
        dlg = seeded_dialog
        assert dlg._lbl_p2p_key_rdv_warning.isHidden()
        dlg.p2p_key.setText("a-different-password-5678")
        assert not dlg._lbl_p2p_key_rdv_warning.isHidden()
        dlg.p2p_key.setText("shared-password-1234")  # back to the loaded value
        assert dlg._lbl_p2p_key_rdv_warning.isHidden()

    def test_typing_a_password_derives_no_key(self, seeded_dialog, monkeypatch):
        """The derivation is slow on purpose: a keystroke must not run it."""
        monkeypatch.setattr(
            dialog_mod, "resolve_group_key", lambda *_args: pytest.fail("derived while typing")
        )
        seeded_dialog.p2p_key.setText("a-different-password-5678")

    def test_no_warning_without_a_discovery_server(self, dialog):
        dialog.p2p_key.setText("a-different-password-5678")
        assert not dialog._rdv_key_mismatch()
        assert dialog._lbl_p2p_key_rdv_warning.isHidden()

    def test_commit_aborts_when_the_user_cancels_the_reminder(self, seeded_dialog, monkeypatch):
        dlg = seeded_dialog
        dlg.p2p_key.setText("a-different-password-5678")
        asked: list[bool] = []
        monkeypatch.setattr(
            type(dlg), "_confirm_rdv_key_update", lambda self: asked.append(True) or False
        )
        dlg._commit_p2p_key()
        assert asked == [True]

    def test_commit_proceeds_when_the_reminder_is_accepted(self, seeded_dialog, monkeypatch):
        dlg = seeded_dialog
        dlg.p2p_key.setText("a-different-password-5678")
        monkeypatch.setattr(type(dlg), "_confirm_rdv_key_update", lambda self: True)
        saved: list[bool] = []
        monkeypatch.setattr(type(dlg), "_persist", lambda self, area: saved.append(area))
        dlg._commit_p2p_key()
        assert saved == ["p2p"]

    def test_reminder_show_choice_opens_the_group_key_dialog(self, seeded_dialog, monkeypatch):
        monkeypatch.setattr(dialog_mod, "QMessageBox", _FakeMessageBox)
        monkeypatch.setattr(_FakeMessageBox, "choice", "show")
        opened: list[tuple[str, str]] = []

        class _FakeGroupKeyDialog:
            def __init__(self, group_key: str, bucket: str, parent=None):
                opened.append((group_key, bucket))

            def exec(self):
                return None

        monkeypatch.setattr(dialog_mod, "GroupKeyDialog", _FakeGroupKeyDialog)
        dlg = seeded_dialog
        dlg.p2p_key.setText("a-different-password-5678")

        assert dlg._confirm_rdv_key_update()

        assert len(opened) == 1
        group_key, bucket = opened[0]
        assert len(group_key) == 64
        assert bucket == "photos"
        assert dlg._rdv_key_reminder_ack

    def test_reminder_cancel_choice_aborts(self, seeded_dialog, monkeypatch):
        monkeypatch.setattr(dialog_mod, "QMessageBox", _FakeMessageBox)
        monkeypatch.setattr(_FakeMessageBox, "choice", "cancel")
        dlg = seeded_dialog
        dlg.p2p_key.setText("a-different-password-5678")
        assert not dlg._confirm_rdv_key_update()

    def test_reminder_apply_choice_proceeds_without_the_dialog(self, seeded_dialog, monkeypatch):
        monkeypatch.setattr(dialog_mod, "QMessageBox", _FakeMessageBox)
        monkeypatch.setattr(_FakeMessageBox, "choice", "apply")
        opened: list = []
        monkeypatch.setattr(dialog_mod, "GroupKeyDialog", lambda *a, **k: opened.append(a))
        dlg = seeded_dialog
        dlg.p2p_key.setText("a-different-password-5678")
        assert dlg._confirm_rdv_key_update()
        assert opened == []
        assert not dlg._rdv_key_reminder_ack


def _with_active_share(settings: QSettings, tmp_path) -> None:
    """The credential prompts serve the active share: give the store one."""
    from hsync_desktop.shares.store import ShareStore

    settings.setValue("path/local", str(tmp_path / "team"))
    ShareStore(settings).ensure_first_share()


class TestP2PKeyDialogRendezvousReminder:
    def test_a_changed_key_with_a_discovery_server_reminds(self, qtbot, monkeypatch, tmp_path):
        import hsync_desktop.settings.credential_dialogs as cred_mod
        from hsync_desktop.settings.credential_dialogs import P2PKeyDialog

        settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        settings.setValue("p2p/rendezvous_server_endpoints", "rdv.example.net")
        settings.setValue("sync/bucket", "photos")
        _with_active_share(settings, tmp_path)
        monkeypatch.setattr(cred_mod, "app_settings", lambda *a, **k: settings)

        dlg = P2PKeyDialog()
        qtbot.addWidget(dlg)
        dlg._secret_edit.setText("a-brand-new-password-1234")

        shown: list[tuple[str, str]] = []
        monkeypatch.setattr(cred_mod, "QMessageBox", _FakeMessageBox)
        monkeypatch.setattr(_FakeMessageBox, "choice", "show")

        class _FakeGroupKeyDialog:
            def __init__(self, group_key: str, bucket: str, parent=None):
                shown.append((group_key, bucket))

            def exec(self):
                return None

        monkeypatch.setattr(cred_mod, "GroupKeyDialog", _FakeGroupKeyDialog)
        dlg._on_save()

        assert len(shown) == 1
        assert len(shown[0][0]) == 64
        assert shown[0][1] == "photos"

    def test_no_reminder_without_a_discovery_server(self, qtbot, monkeypatch, tmp_path):
        import hsync_desktop.settings.credential_dialogs as cred_mod
        from hsync_desktop.settings.credential_dialogs import P2PKeyDialog

        settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        _with_active_share(settings, tmp_path)
        monkeypatch.setattr(cred_mod, "app_settings", lambda *a, **k: settings)

        dlg = P2PKeyDialog()
        qtbot.addWidget(dlg)
        dlg._secret_edit.setText("a-brand-new-password-1234")

        shown: list[tuple[str, str]] = []
        monkeypatch.setattr(cred_mod, "QMessageBox", _FakeMessageBox)
        monkeypatch.setattr(cred_mod, "GroupKeyDialog", lambda *a, **k: shown.append(a))
        dlg._on_save()

        assert shown == []


class TestCredentialPromptWithoutAStore:
    def test_save_warns_and_keeps_the_prompt_open(self, qtbot, monkeypatch, tmp_path):
        import hsync_desktop.credential_store_ui as cs_ui
        import hsync_desktop.crypto as crypto
        import hsync_desktop.settings.credential_dialogs as cred_mod
        from hsync_desktop.settings.credential_dialogs import ApiKeyDialog

        settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        _with_active_share(settings, tmp_path)
        monkeypatch.setattr(cred_mod, "app_settings", lambda *a, **k: settings)
        crypto._keyring.fail_on_write = True
        warned: list[str] = []
        monkeypatch.setattr(
            cs_ui.QMessageBox, "warning", staticmethod(lambda *a: warned.append(a[2]))
        )
        dlg = ApiKeyDialog()
        qtbot.addWidget(dlg)
        accepted: list[bool] = []
        dlg.accepted.connect(lambda: accepted.append(True))
        dlg._secret_edit.setText("api-secret")

        dlg._on_save()

        assert warned == [tr("credential_store.unavailable_msg")]
        assert accepted == []
        assert settings.value("connection/api_key", "") == ""


class TestDiscoveryServerTerminology:
    """User-facing strings say 'discovery server', never the internals' name."""

    def test_the_settings_help_link_uses_a_short_label(self):
        # One link per tab, above the groups it documents: the label names the
        # navigation ("how to set up the connection"), never the target, and it
        # stays short enough to sit on one line of the scrolling page.
        assert tr("help.settings_connection") == "How to set up the connection"
        assert len(tr("help.settings_connection")) <= 32

    def test_no_new_key_leaks_the_internal_name(self):
        for module in ALL_MODULES:
            for key, value in module.translations.items():
                if key.startswith(
                    ("group_key.", "settings.show_group_key", "tip.show_group_key", "help.")
                ):
                    assert "rendezvous" not in value.lower(), f"{module.__name__}:{key}"
