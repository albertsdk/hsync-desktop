# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""A value the settings refused never reaches the store, nor the engine.

Every area is written as a whole, so a field showing a refused value must not be
picked up by the commit of a neighbouring one.
"""

from __future__ import annotations

import pytest
from PySide6.QtTest import QTest

import hsync_desktop.settings.cli_args as cli_args
import hsync_desktop.settings.share_editor as editor_mod
from hsync_desktop.crypto import load_secret
from hsync_desktop.engine import ShareTrust, check_share_access
from hsync_desktop.i18n import tr
from hsync_desktop.probe_messages import probe_reason_text
from tests._helpers import flat_target, make_share_editor


@pytest.fixture
def server(dialog, monkeypatch):
    """The editor in server mode; its share check never starts a request."""
    monkeypatch.setattr(dialog, "_start_share_check", lambda: None)
    dialog.mode_server.setChecked(True)
    return dialog


def _flip(toggle) -> None:
    toggle.setChecked(not toggle.isChecked())


class TestARefusedValueStaysOutOfTheStore:
    def test_a_weak_password_is_not_stored_by_another_field(self, dialog, settings):
        dialog.p2p_key.setText("short")
        dialog.p2p_key.editingFinished.emit()

        _flip(dialog.p2p_upnp)

        assert load_secret("p2p/key", settings=settings) == ""

    def test_a_weak_password_is_not_stored_by_leaving_direct_mode(self, dialog, settings):
        dialog.p2p_key.setText("short")
        dialog.p2p_key.editingFinished.emit()

        dialog.mode_server.setChecked(True)
        dialog.close_editor()

        assert load_secret("p2p/key", settings=settings) == ""

    def test_a_declined_password_change_is_not_stored_by_another_field(
        self, dialog, settings, monkeypatch
    ):
        monkeypatch.setattr(type(dialog), "_confirm_rdv_key_update", lambda self: False)
        dialog.p2p_key.setText("a-different-password-5678")
        dialog.p2p_key.editingFinished.emit()

        _flip(dialog.p2p_upnp)

        assert load_secret("p2p/key", settings=settings) == ""

    def test_a_declined_password_is_stored_once_no_search_server_needs_it(
        self, dialog, settings, monkeypatch
    ):
        monkeypatch.setattr(type(dialog), "_confirm_rdv_key_update", lambda self: False)
        dialog.p2p_key.setText("a-different-password-5678")
        dialog.p2p_key.editingFinished.emit()

        dialog.p2p_rendezvous.setText("")
        dialog._applier.flush()

        assert load_secret("p2p/key", settings=settings) == "a-different-password-5678"

    def test_an_invalid_subfolder_is_not_stored_by_another_field(self, dialog, settings):
        dialog.filter_path.setText("photos")
        dialog._applier.flush()
        dialog.filter_path.setText("/abs")
        dialog._applier.flush()

        _flip(dialog.compression_enabled)

        assert dialog._err_filter_path.text() == tr("settings.invalid_filter_path")
        assert settings.value("sync/filter_path", "", str) == "photos"

    def test_typing_the_stored_value_again_clears_the_error(self, dialog):
        dialog.filter_path.setText("photos")
        dialog._applier.flush()
        dialog.filter_path.setText("/abs")
        dialog._applier.flush()
        dialog.filter_path.setText("photos")
        dialog._applier.flush()

        assert dialog._err_filter_path.text() == ""

    @pytest.mark.parametrize("name", ["", "Bad Name!", "-edge"])
    def test_an_invalid_share_id_is_refused(self, dialog, settings, name):
        dialog.bucket.setText("photos")
        dialog.bucket.editingFinished.emit()
        dialog.bucket.setText(name)
        dialog.bucket.editingFinished.emit()

        dialog.shared_path.setText("/srv/other")
        dialog.shared_path.editingFinished.emit()

        assert dialog._err_bucket.text()
        assert settings.value("sync/bucket", "", str) == "photos"

    def test_an_invalid_group_is_refused_and_an_empty_one_is_kept(self, dialog, settings):
        dialog.p2p_group.setText("team/one")
        dialog._applier.flush()
        _flip(dialog.p2p_upnp)

        assert dialog._err_p2p_group.text() == tr("wizard.error.group_invalid")
        assert settings.value("p2p/group", "", str) != "team/one"

        dialog.p2p_group.setText("")
        dialog._applier.flush()

        assert dialog._err_p2p_group.text() == ""
        assert settings.value("p2p/group", "unset", str) == ""

    def test_a_refused_direct_mode_is_not_stored_by_another_field(
        self, qtbot, monkeypatch, settings, dialog
    ):
        settings.setValue("p2p/enabled", False)
        editor = make_share_editor(
            qtbot, target=flat_target(settings), p2p_bucket_in_use=lambda *_a: True
        )
        editor.mode_direct.setChecked(True)

        _flip(editor.p2p_upnp)

        assert editor._err_mode.text() == tr("shares.error.bucket_duplicate")
        assert settings.value("p2p/enabled", True, bool) is False


class TestADeclinedApiKey:
    def test_it_is_not_stored_by_another_field(self, server, settings, monkeypatch):
        monkeypatch.setattr(editor_mod, "confirm", lambda *_a, **_k: False)
        server.insecure.setChecked(True)
        server.api_key.setText("secret")
        server.api_key.editingFinished.emit()

        server.http_timeout.setValue(77)

        assert load_secret("connection/api_key", settings=settings) == ""

    def test_it_is_stored_once_the_connection_is_safe(self, server, settings, monkeypatch):
        monkeypatch.setattr(editor_mod, "confirm", lambda *_a, **_k: False)
        server.insecure.setChecked(True)
        server.api_key.setText("secret")
        server.api_key.editingFinished.emit()

        server.insecure.setChecked(False)

        assert load_secret("connection/api_key", settings=settings) == "secret"


class TestSkippingTheCertificateCheckWithAStoredKey:
    """The key is as exposed as when it is entered with the check already off."""

    @staticmethod
    def _store_key(server) -> None:
        server.api_key.setText("secret")
        server.api_key.editingFinished.emit()

    @pytest.mark.parametrize("accepted", [True, False])
    def test_the_user_is_asked_once(self, server, settings, monkeypatch, accepted):
        self._store_key(server)
        asked: list[bool] = []
        monkeypatch.setattr(editor_mod, "confirm", lambda *_a, **_k: asked.append(True) or accepted)

        server.insecure.setChecked(True)
        server.close_editor()

        assert asked == [True]
        assert server.insecure.isChecked() is accepted
        assert settings.value("connection/insecure", False, bool) is accepted
        assert load_secret("connection/api_key", settings=settings) == "secret"

    def test_nothing_is_asked_without_a_key_or_when_turning_it_back_on(self, server, monkeypatch):
        asked: list[bool] = []
        monkeypatch.setattr(editor_mod, "confirm", lambda *_a, **_k: asked.append(True) or True)

        server.insecure.setChecked(True)
        server.insecure.setChecked(False)

        assert asked == []


class TestReturningToDirectModeWithAConflict:
    """A direction picked in server mode can clash with *Prefer primary role*."""

    @pytest.mark.parametrize("disable_primary", [True, False])
    def test_the_conflict_is_settled(self, dialog, settings, monkeypatch, disable_primary):
        monkeypatch.setattr(cli_args, "app_settings", lambda: settings)
        dialog.prefer_master.setChecked(True)
        dialog.mode_server.setChecked(True)
        dialog.sync_direction_combo.setCurrentIndex(1)
        asked: list[bool] = []
        monkeypatch.setattr(
            editor_mod, "confirm", lambda *_a, **_k: asked.append(True) or disable_primary
        )

        dialog.mode_direct.setChecked(True)

        args = cli_args.build_hsync_args("")
        assert asked == [True]
        assert ("--prefer-master" in args) is not disable_primary
        assert ("--sync-direction" in args) is disable_primary


class TestRunningSyncLock:
    def test_the_local_network_switch_is_locked(self, dialog):
        assert dialog.no_mdns.isEnabled()

        dialog.set_connection_active(True)
        assert not dialog.no_mdns.isEnabled()
        dialog.p2p_rendezvous.setText("rdv.example.org")
        assert not dialog.no_mdns.isEnabled()

        dialog.set_connection_active(False)
        assert dialog.no_mdns.isEnabled()

    def test_no_control_keeps_the_lock_reason_afterwards(self, dialog):
        dialog.set_connection_active(True)
        dialog.set_connection_active(False)

        reason = tr("tip.disabled_during_sync")
        assert dialog.btn_test_connection.toolTip() != reason
        assert dialog.early_transfer.toolTip() != reason


class TestPeriodicCheckField:
    @pytest.mark.parametrize("typed", ["0", "45", "120", "300"])
    def test_a_typed_interval_is_what_gets_stored(self, dialog, settings, typed):
        dialog.resync.setValue(600)
        dialog.resync.selectAll()

        QTest.keyClicks(dialog.resync.lineEdit(), typed)

        assert dialog.resync.value() == int(typed)
        assert settings.value("sync/resync", -1, int) == int(typed)

    def test_a_too_short_interval_goes_back_to_the_previous_one(self, dialog):
        dialog.resync.setValue(600)
        dialog.resync.selectAll()

        QTest.keyClicks(dialog.resync.lineEdit(), "7")
        dialog.resync.interpretText()

        assert dialog.resync.value() == 600

    def test_the_arrows_step_over_the_gap(self, dialog):
        dialog.resync.setValue(20)
        dialog.resync.stepBy(-1)
        assert dialog.resync.value() == 0

        dialog.resync.stepBy(1)
        assert dialog.resync.value() == 20

        dialog.resync.setValue(25)
        dialog.resync.stepBy(-10)
        assert dialog.resync.value() == 20


class TestCertificateAuthority:
    def test_a_missing_file_is_passed_to_the_client(self, settings, monkeypatch, tmp_path):
        """The client refuses it; dropping it would connect without the CA."""
        monkeypatch.setattr(cli_args, "app_settings", lambda: settings)
        missing = str(tmp_path / "gone.pem")
        settings.setValue("p2p/enabled", False)
        settings.setValue("connection/ca_cert", missing)

        args = cli_args.build_hsync_args("")

        assert args[args.index("--ca-cert") + 1] == missing

    @pytest.mark.parametrize("policy", ["auto", "ask", "none"])
    @pytest.mark.parametrize("content", [None, "not a certificate"])
    def test_the_connection_test_reports_an_unusable_file(
        self, server, monkeypatch, tmp_path, policy, content
    ):
        path = tmp_path / "ca.pem"
        if content is not None:
            path.write_text(content)
        shown: list[str] = []
        monkeypatch.setattr(server, "_notify", lambda message, **_k: shown.append(message))
        monkeypatch.setattr(server, "_start_probe", lambda *_a: shown.append("probed"))
        server.server_url.setText("https://host")
        server.server_trust.setCurrentIndex(server.server_trust.findData(policy))
        server.ca_cert.setText(str(path))

        server._on_test_connection()

        assert shown == [tr("settings.ca_cert_unreadable")]

    def test_a_skipped_certificate_check_ignores_the_file(self, server, monkeypatch, tmp_path):
        monkeypatch.setattr(editor_mod, "confirm", lambda *_a, **_k: True)
        started: list[str] = []
        monkeypatch.setattr(server, "_start_probe", lambda target, _job: started.append(target))
        server.server_url.setText("https://host")
        server.ca_cert.setText(str(tmp_path / "gone.pem"))
        server.insecure.setChecked(True)

        server._on_test_connection()

        assert started == ["server"]

    @pytest.mark.parametrize("policy", ["auto", "chain", "strict", "none"])
    def test_the_share_check_never_sends_the_key_without_the_authority(self, tmp_path, policy):
        outcome = check_share_access(
            "https://host.invalid",
            "photos",
            "key",
            trust=ShareTrust(policy=policy, ca_cert=str(tmp_path / "gone.pem")),
            timeout=1.0,
        )

        assert not outcome.ok
        assert probe_reason_text(outcome.reason) == tr("settings.ca_cert_unreadable")


class TestPreferencesOpenBesideTheMainWindow:
    def test_an_unrelated_change_keeps_what_the_window_stored(self, preferences):
        from hsync_desktop import updates

        cli_args.set_log_panel_visible(True)
        updates.set_enabled(True)

        _flip(preferences.tooltips_enabled)

        assert cli_args.is_log_panel_visible()
        assert updates.is_enabled()

    def test_the_switches_follow_the_window(self, window):
        window._open_preferences()
        preferences = window._preferences_dialog

        window._show_log_panel()
        window._store_update_check(True)
        assert preferences.show_log_panel.isChecked()
        assert preferences.update_check.isChecked()

        window._hide_log_panel()
        assert not preferences.show_log_panel.isChecked()
        assert not cli_args.is_log_panel_visible()
