# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the share editor security gates and its settings target.

Covers the API-key security constraint of the desktop settings:

* ``_confirm_insecure_api_key`` - the API key is never sent over an
  ``http://`` URL or with SSL verification disabled without an explicit
  user confirmation.
"""

from __future__ import annotations

import pytest
from hsync_common import defaults
from PySide6.QtWidgets import (
    QFormLayout,
    QLineEdit,
    QMessageBox,
)

from hsync_desktop.crypto import store_secret
from hsync_desktop.i18n import tr
from tests._helpers import TEST_SHARE_ID, make_share_editor

_P2P_ACCOUNT = f"shares/{TEST_SHARE_ID}/p2p/key"


class TestInsecureApiKeyGate:
    """The API key is gated against insecure transports."""

    def test_skipped_in_p2p_mode(self, dialog):
        dialog.mode_direct.setChecked(True)
        dialog.api_key.setText("secret")
        dialog.server_url.setText("http://host")
        assert dialog._confirm_insecure_api_key() is True

    def test_allowed_when_api_key_empty(self, dialog):
        dialog.mode_server.setChecked(True)
        dialog.api_key.setText("")
        dialog.server_url.setText("http://host")
        assert dialog._confirm_insecure_api_key() is True

    def test_allowed_when_https_and_verify(self, dialog):
        dialog.mode_server.setChecked(True)
        dialog.api_key.setText("secret")
        dialog.server_url.setText("https://host")
        dialog.insecure.setChecked(False)
        assert dialog._confirm_insecure_api_key() is True

    def test_warns_on_http_url_and_user_cancels(self, dialog, monkeypatch):
        monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.No)
        dialog.mode_server.setChecked(True)
        dialog.api_key.setText("secret")
        dialog.server_url.setText("http://host")
        assert dialog._confirm_insecure_api_key() is False

    def test_warns_on_http_url_and_user_proceeds(self, dialog, monkeypatch):
        monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
        dialog.mode_server.setChecked(True)
        dialog.api_key.setText("secret")
        dialog.server_url.setText("http://host")
        assert dialog._confirm_insecure_api_key() is True

    def test_warns_when_skip_ssl_enabled(self, dialog, monkeypatch):
        shown = {}

        def fake_exec(self):
            shown["value"] = True
            return QMessageBox.StandardButton.No

        monkeypatch.setattr(QMessageBox, "exec", fake_exec)
        dialog.mode_server.setChecked(True)
        dialog.api_key.setText("secret")
        dialog.server_url.setText("https://host")
        dialog.insecure.setChecked(True)
        assert dialog._confirm_insecure_api_key() is False
        assert shown.get("value") is True


class TestCapabilityGating:
    """p2p toggles are gated by the binary's advertised capabilities."""

    def _make_dialog(self, qtbot, monkeypatch, p2p_supported=True, p2p_flags=()):
        """Build a dialog whose binary advertises the ``p2p`` subcommand with
        exactly ``p2p_flags`` (or no ``p2p`` subcommand when ``p2p_supported``
        is False). The maintenance ``state`` subcommand is always advertised, so
        this fixture exercises the p2p gates only."""
        from hsync_common.protocol.capabilities import build_capabilities

        from hsync_desktop.settings import share_editor as dialog_mod

        doc = build_capabilities(
            app_version="1.0.0",
            subcommands=["p2p", "state"] if p2p_supported else ["server", "state"],
            cli_options_by_subcommand=({"p2p": list(p2p_flags)} if p2p_supported else {}),
        )
        monkeypatch.setattr(dialog_mod, "get_binary_capabilities_cached", lambda: doc)
        dlg = make_share_editor(qtbot)
        qtbot.addWidget(dlg)
        return dlg

    def test_unsupported_flag_disables_widget_and_label(self, qtbot, monkeypatch):
        dlg = self._make_dialog(qtbot, monkeypatch, p2p_flags=["--prefer-master"])
        dlg.mode_direct.setChecked(True)
        assert not dlg.never_master.isEnabled()
        assert not dlg.p2p_trust.isEnabled()
        assert not dlg._lbl_never_master.isEnabled()
        assert dlg.never_master.toolTip() == tr("tip.capability_unsupported")

    def test_supported_flags_remain_enabled(self, qtbot, monkeypatch):
        dlg = self._make_dialog(
            qtbot,
            monkeypatch,
            p2p_flags=[
                "--prefer-master",
                "--never-master",
                "--p2p-trust",
                "--rendezvous-server",
                "--map-data-port",
                "--no-mdns",
                "--no-autotune",
                "--max-concurrent-transfers",
                "--no-delta",
                "--delta-min-file-size",
                "--delta-min-file-size-p2p",
                "--mass-delete-guard",
                "--mass-delete-threshold",
                "--mass-delete-percent",
                "--limit-upload",
                "--limit-download",
                "--no-serve-peer-blocks",
                "--no-fetch-from-peers",
                "--no-publish-inventory",
            ],
        )
        dlg.mode_direct.setChecked(True)
        assert dlg.prefer_master.isEnabled()
        assert dlg.never_master.isEnabled()
        assert dlg.p2p_trust.isEnabled()
        assert dlg.p2p_rendezvous.isEnabled()
        assert dlg.p2p_upnp.isEnabled()
        assert not dlg._unsupported_widgets

    def test_rendezvous_field_gated_on_the_rendezvous_server_flag(self, qtbot, monkeypatch):
        """The rendezvous-server field belongs to the cross-network plan."""
        dlg = self._make_dialog(
            qtbot,
            monkeypatch,
            p2p_flags=["--prefer-master", "--rendezvous-server", "--map-data-port", "--no-mdns"],
        )
        dlg.mode_direct.setChecked(True)
        assert dlg.p2p_rendezvous.isEnabled()
        dlg2 = self._make_dialog(qtbot, monkeypatch, p2p_flags=["--prefer-master"])
        dlg2.mode_direct.setChecked(True)
        assert not dlg2.p2p_rendezvous.isEnabled()
        assert dlg2.p2p_rendezvous.toolTip() == tr("tip.capability_unsupported")

    def test_no_mdns_enabled_only_with_a_discovery_server(self, qtbot, monkeypatch):
        """``--no-mdns`` removes mDNS, so it is usable only with a discovery server."""
        dlg = self._make_dialog(
            qtbot,
            monkeypatch,
            p2p_flags=["--rendezvous-server", "--no-mdns"],
        )
        dlg.mode_direct.setChecked(True)
        # No discovery server configured: the toggle would leave no discovery
        # channel at all, so it stays disabled.
        dlg.p2p_rendezvous.setText("")
        assert not dlg.no_mdns.isEnabled()
        dlg.p2p_rendezvous.setText("rdv.example.net")
        assert dlg.no_mdns.isEnabled()
        # The p2p-mode gate still applies.
        dlg.mode_server.setChecked(True)
        assert not dlg.no_mdns.isEnabled()

    def test_no_mdns_unsupported_disables_toggle(self, qtbot, monkeypatch):
        """A binary without ``--no-mdns`` disables the toggle."""
        dlg = self._make_dialog(qtbot, monkeypatch, p2p_flags=["--rendezvous-server"])
        dlg.mode_direct.setChecked(True)
        dlg.p2p_rendezvous.setText("rdv.example.net")
        assert not dlg.no_mdns.isEnabled()
        assert dlg.no_mdns.toolTip() == tr("tip.capability_unsupported")

    def test_direct_mode_unsupported_disables_the_option(self, qtbot, monkeypatch):
        dlg = self._make_dialog(qtbot, monkeypatch, p2p_supported=False)
        assert not dlg.mode_direct.isEnabled()
        assert dlg.mode_direct.toolTip() == tr("tip.capability_unsupported")
        # Without the p2p subcommand the server is the only way to connect.
        assert dlg.mode_server.isChecked()

    def test_unknown_capabilities_leave_controls_enabled(self, qtbot, monkeypatch):
        from hsync_desktop.settings import share_editor as dialog_mod

        monkeypatch.setattr(dialog_mod, "get_binary_capabilities_cached", lambda: None)
        dlg = make_share_editor(qtbot)
        qtbot.addWidget(dlg)
        dlg.mode_direct.setChecked(True)
        assert dlg.never_master.isEnabled()
        assert dlg.p2p_trust.isEnabled()
        assert not dlg._unsupported_widgets

    def test_unsupported_widget_is_unchecked(self, qtbot, monkeypatch):
        from hsync_common.protocol.capabilities import build_capabilities

        from hsync_desktop.settings import share_editor as dialog_mod

        monkeypatch.setattr(dialog_mod, "get_binary_capabilities_cached", lambda: None)
        dlg = make_share_editor(qtbot)
        qtbot.addWidget(dlg)
        dlg.never_master.setChecked(True)
        doc = build_capabilities(
            app_version="1.0.0", subcommands=["p2p"], cli_options_by_subcommand={"p2p": []}
        )
        monkeypatch.setattr(dialog_mod, "get_binary_capabilities_cached", lambda: doc)
        dlg._apply_capabilities()
        assert not dlg.never_master.isChecked()
        assert not dlg.never_master.isEnabled()

    def test_unsupported_widget_stays_disabled_after_connection_cycle(self, qtbot, monkeypatch):
        dlg = self._make_dialog(
            qtbot,
            monkeypatch,
            p2p_flags=["--prefer-master", "--never-master"],
        )
        dlg.mode_direct.setChecked(True)
        assert not dlg.p2p_trust.isEnabled()


class TestRendezvousTrustPolicy:
    """The rendezvous trust policy is a combo offering the four ADR-0035 policies."""

    def test_combo_offers_the_four_policies_and_defaults_to_auto(self, dialog, settings):
        combo = dialog.p2p_rendezvous_trust
        assert [combo.itemData(i) for i in range(combo.count())] == [
            "auto",
            "ask",
            "strict",
            "none",
        ]
        # The shared fixture seeds ``ask`` (pre-flight tests); a fresh profile
        # has no stored value and falls back to the new ``auto`` default.
        settings.remove("p2p/rendezvous_server_trust")
        dialog._load_p2p(settings)
        assert combo.currentData() == "auto"

    def test_label_sits_in_form_label_column(self, dialog):
        """The trust label is the caption of the trust combo's own form row."""

        form = dialog.p2p_rendezvous.parentWidget().layout()
        assert isinstance(form, QFormLayout)
        for row in range(form.rowCount()):
            label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if field_item is not None and field_item.widget() is dialog.p2p_rendezvous:
                rendezvous_row = row
                break
        else:
            raise AssertionError("rendezvous field not in form layout")
        for row in range(form.rowCount()):
            label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if label_item is not None and label_item.widget() is dialog._lbl_p2p_rendezvous_trust:
                trust_row = row
                break
        else:
            raise AssertionError("trust label not in form label column")
        # The rendezvous field's inline error row sits between the two.
        assert trust_row > rendezvous_row


class TestRendezvousTransport:
    """The rendezvous transport is a combo over the shared auto|quic|tcp vocabulary."""

    def test_combo_offers_the_three_transports_and_defaults_to_auto(self, dialog):
        combo = dialog.p2p_rendezvous_transport
        assert [combo.itemData(i) for i in range(combo.count())] == ["auto", "quic", "tcp"]
        assert combo.currentData() == "auto"

    def test_label_sits_under_the_trust_row_in_the_same_group(self, dialog):
        """The transport caption lives with the other discovery-server rows."""
        form = dialog.p2p_rendezvous.parentWidget().layout()
        assert isinstance(form, QFormLayout)
        trust_row = transport_row = None
        for row in range(form.rowCount()):
            label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            if label_item is not None and label_item.widget() is dialog._lbl_p2p_rendezvous_trust:
                trust_row = row
            if (
                label_item is not None
                and label_item.widget() is dialog._lbl_p2p_rendezvous_transport
            ):
                transport_row = row
        assert trust_row is not None and transport_row is not None
        assert transport_row > trust_row
        # It is an advanced row, revealed in place: hidden until advanced is on.
        assert dialog.p2p_rendezvous_transport.isHidden()
        assert dialog._lbl_p2p_rendezvous_transport.isHidden()


class TestTrustedKeysUi:
    """The fingerprint field is gone; the store is managed via the dialog."""

    def test_rendezvous_fingerprint_widget_is_absent(self, dialog):
        assert dialog.findChild(QLineEdit, "p2pRendezvousFingerprint") is None

    def test_manage_trusted_keys_buttons_open_the_matching_tab(self, dialog, monkeypatch):
        from hsync_desktop.settings import share_editor as dialog_mod

        opened: list[str] = []

        class _Fake:
            def __init__(self, parent, *, initial_tab="rendezvouss"):
                self._tab = initial_tab

            def exec(self):
                opened.append(self._tab)
                return 0

        monkeypatch.setattr(dialog_mod, "TrustedKeysDialog", _Fake)
        # Each button is only clickable in its own mode (p2p / server).
        dialog.mode_direct.setChecked(True)
        dialog.btn_manage_trusted_keys.click()
        dialog.mode_server.setChecked(True)
        dialog.btn_manage_trusted_keys_server.click()
        assert opened == ["rendezvouss", "servers"]


class TestServerTrustPolicy:
    """The server trust combo replaces the dead fingerprint field (ADR-0036)."""

    def test_combo_offers_the_four_policies_and_defaults_to_auto(self, dialog):
        combo = dialog.server_trust
        assert [combo.itemData(i) for i in range(combo.count())] == [
            "auto",
            "ask",
            "strict",
            "none",
        ]
        assert combo.currentData() == "auto"

    def test_server_cert_fingerprint_widget_is_absent(self, dialog):
        assert dialog.findChild(QLineEdit, "serverCertFingerprint") is None

    def test_test_connection_ssl_context_follows_the_policy(self, dialog):
        import ssl

        # auto -> standard verification (the CA chain is preferred)
        dialog.server_trust.setCurrentIndex(dialog.server_trust.findData("auto"))
        assert dialog._test_connection_ssl_context().verify_mode == ssl.CERT_REQUIRED
        # none -> no verification
        dialog.server_trust.setCurrentIndex(dialog.server_trust.findData("none"))
        assert dialog._test_connection_ssl_context().verify_mode == ssl.CERT_NONE
        # strict (pinning) -> no chain verification (the pin is the trust anchor)
        dialog.server_trust.setCurrentIndex(dialog.server_trust.findData("strict"))
        assert dialog._test_connection_ssl_context().verify_mode == ssl.CERT_NONE

    def test_combo_is_disabled_in_p2p_mode(self, dialog):
        dialog.mode_server.setChecked(True)
        assert dialog.server_trust.isEnabled()
        dialog.mode_direct.setChecked(True)
        assert not dialog.server_trust.isEnabled()

    def test_combo_is_disabled_while_a_sync_is_active(self, dialog):
        dialog.mode_server.setChecked(True)
        dialog.set_connection_active(True)
        assert not dialog.server_trust.isEnabled()
        dialog.set_connection_active(False)
        assert dialog.server_trust.isEnabled()

    def test_manage_keys_button_is_disabled_in_p2p_mode(self, dialog):
        dialog.mode_server.setChecked(True)
        assert dialog.btn_manage_trusted_keys_server.isEnabled()
        dialog.mode_direct.setChecked(True)
        assert not dialog.btn_manage_trusted_keys_server.isEnabled()


class TestP2pPanelGating:
    """The p2p trust controls disable with the panel when server mode is active."""

    def test_trust_controls_disabled_when_p2p_is_off(self, dialog):
        dialog.mode_direct.setChecked(True)
        assert dialog.p2p_rendezvous_trust.isEnabled()
        assert dialog.p2p_rendezvous_transport.isEnabled()
        assert dialog.btn_manage_trusted_keys.isEnabled()
        dialog.mode_server.setChecked(True)
        assert not dialog.p2p_rendezvous_trust.isEnabled()
        assert not dialog.p2p_rendezvous_transport.isEnabled()
        assert not dialog.btn_manage_trusted_keys.isEnabled()

    def test_trust_controls_disabled_while_a_sync_is_active(self, dialog):
        dialog.mode_direct.setChecked(True)
        dialog.set_connection_active(True)
        assert not dialog.p2p_rendezvous_trust.isEnabled()
        assert not dialog.p2p_rendezvous_transport.isEnabled()
        assert not dialog.btn_manage_trusted_keys.isEnabled()
        dialog.set_connection_active(False)
        assert dialog.p2p_rendezvous_trust.isEnabled()
        assert dialog.p2p_rendezvous_transport.isEnabled()
        assert dialog.btn_manage_trusted_keys.isEnabled()


class TestSyncPanelLockedDuringSync:
    """Every Sync-tab setting is locked while a sync runs (labels and widgets)."""

    def test_the_ignore_rules_editor_is_locked_too(self, dialog):
        """A rule edited mid-run would leave the computed plan out of date.

        The button sits in the Sync tab's ``sync_widgets``, so it inherits the
        banner and the shared tooltip; without this test a refactor could
        silently re-enable it.
        """
        dialog.set_connection_active(True)
        assert not dialog.btn_edit_hsyncignore.isEnabled()
        assert dialog.btn_edit_hsyncignore.toolTip() == tr("tip.disabled_during_sync")

        dialog.set_connection_active(False)
        assert dialog.btn_edit_hsyncignore.isEnabled()

    def test_behaviour_and_trash_controls_lock_together(self, dialog):
        dialog.set_connection_active(True)

        for widget in (
            dialog.auto_sync,
            dialog.auto_apply,
            dialog.trash_enabled,
            dialog.trash_retention,
            dialog.trash_max_size,
        ):
            assert not widget.isEnabled()

        dialog.set_connection_active(False)

        for widget in (dialog.auto_sync, dialog.auto_apply, dialog.trash_enabled):
            assert widget.isEnabled()

    def test_the_trash_spins_follow_the_switch_after_a_sync(self, dialog):
        """The spins answer to two locks: ending a sync must not re-enable a spin
        the trash switch keeps off."""
        dialog.trash_enabled.setChecked(False)
        dialog.set_connection_active(True)
        dialog.set_connection_active(False)

        assert not dialog.trash_retention.isEnabled()
        assert not dialog.trash_max_size.isEnabled()

        dialog.trash_enabled.setChecked(True)
        assert dialog.trash_retention.isEnabled()
        assert dialog.trash_max_size.isEnabled()


class TestEndpointNormalization:
    """Server/rendezvous fields validate + normalize through the shared grammar."""

    def test_server_url_normalizes_bare_host(self, dialog):
        dialog.server_url.setText("host.example.com")
        assert dialog._normalize_server_endpoint() == "https://host.example.com:9753"

    def test_server_url_ipv6_with_port(self, dialog):
        dialog.server_url.setText("[::1]:8443")
        assert dialog._normalize_server_endpoint() == "https://[::1]:8443"

    def test_server_url_rejects_http(self, dialog):

        dialog.server_url.setText("http://host.example.com")
        with pytest.raises(ValueError):
            dialog._normalize_server_endpoint()

    def test_rendezvous_normalizes_ipv6_composite(self, dialog):
        dialog.p2p_rendezvous.setText("[::1]:8443")
        assert dialog._normalize_rendezvous_server_endpoints() == "[::1]:8443"

    def test_rendezvous_bare_ipv6_is_unbracketed(self, dialog):
        dialog.p2p_rendezvous.setText("[::1]")
        assert dialog._normalize_rendezvous_server_endpoints() == "::1"

    def test_rendezvous_rejects_scheme(self, dialog):

        dialog.p2p_rendezvous.setText("https://rdv.example.net")
        with pytest.raises(ValueError):
            dialog._normalize_rendezvous_server_endpoints()


def _isolated_dialog(qtbot, monkeypatch, tmp_path):
    """A ShareEditor backed by an isolated INI store (never the real config)."""
    from PySide6.QtCore import QSettings

    import hsync_desktop.i18n as i18n_mod
    import hsync_desktop.settings.share_editor as dialog_mod

    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(dialog_mod, "app_settings", lambda *a, **k: store)
    # ``set_language`` (called by ``save``) reads its own QSettings instance.
    monkeypatch.setattr(i18n_mod, "app_settings", lambda *a, **k: store)
    dlg = make_share_editor(qtbot)
    qtbot.addWidget(dlg)
    return dlg, store


class TestP2PGroupPersistence:
    """Clearing the p2p group name persists an empty value that is read back
    empty — the deleted group must not be resurrected as the default."""

    def test_clearing_the_group_saves_an_empty_value(self, qtbot, monkeypatch, tmp_path):
        dlg, store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        dlg.p2p_group.setText("team-a")
        dlg._applier.flush()
        assert store.value("p2p/group", "sentinel", str) == "team-a"

        dlg.p2p_group.setText("")
        dlg._applier.flush()
        assert store.contains("p2p/group")
        assert store.value("p2p/group", "sentinel", str) == ""

    def test_group_is_saved_stripped(self, qtbot, monkeypatch, tmp_path):
        dlg, store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        dlg.p2p_group.setText("  team-a  ")
        dlg._applier.flush()
        assert store.value("p2p/group", "sentinel", str) == "team-a"

    def test_empty_group_loads_back_empty(self, qtbot, monkeypatch, tmp_path):
        dlg, store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        store.setValue("p2p/group", "")
        store.sync()

        dlg.load()

        assert dlg.p2p_group.text() == ""


class TestP2PSecretModeRepair:
    """A stored secret below the raw-key floor is saved as a shared password.

    The client rejects a raw group key shorter than 32 characters, so a legacy
    ``p2p/key_mode=raw`` install with a short secret could never start (the
    engine aborted at startup and the log panel showed only its first lines).
    The editor must repair the stored mode instead of leaving the engine to
    fail.
    """

    def test_a_short_legacy_raw_secret_is_saved_as_a_passphrase(self, qtbot, monkeypatch, tmp_path):
        dlg, store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        store_secret("p2p/key", "shortkey15chars", settings=store, account=_P2P_ACCOUNT)
        store.setValue("p2p/key_mode", "raw")
        store.sync()
        dlg.load()

        dlg._persist("p2p")

        assert store.value("p2p/key_mode", "", str) == "passphrase"

    def test_a_raw_key_at_the_floor_keeps_its_mode(self, qtbot, monkeypatch, tmp_path):
        from hsync_common.protocol.rdv_tokens import MIN_GROUP_KEY_CHARS

        dlg, store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        store_secret("p2p/key", "k" * MIN_GROUP_KEY_CHARS, settings=store, account=_P2P_ACCOUNT)
        store.setValue("p2p/key_mode", "raw")
        store.sync()
        dlg.load()

        dlg._persist("p2p")

        assert store.value("p2p/key_mode", "", str) == "raw"

    def test_an_unavailable_store_warns_and_keeps_the_previous_secret(
        self, qtbot, monkeypatch, tmp_path
    ):
        import hsync_desktop.credential_store_ui as cs_ui
        import hsync_desktop.crypto as crypto

        dlg, store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        store_secret("p2p/key", "k" * 64, settings=store, account=_P2P_ACCOUNT)
        store.setValue("p2p/key_mode", "raw")
        store.sync()
        dlg.load()
        warned: list[str] = []
        monkeypatch.setattr(
            cs_ui.QMessageBox, "warning", staticmethod(lambda *a: warned.append(a[2]))
        )
        crypto._keyring.fail_on_write = True

        dlg.p2p_port.setValue(40123)  # saved on its own: no secret change yet
        dlg.p2p_key.setText("a-brand-new-shared-password")
        dlg._commit_p2p_key()

        assert warned == [tr("credential_store.unavailable_msg")]
        assert store.value("p2p/key") == f"keyring::{_P2P_ACCOUNT}"
        assert crypto.load_secret("p2p/key", settings=store) == "k" * 64
        assert store.value("p2p/key_mode", "", str) == "raw"
        assert store.value("p2p/port", 0, int) == 40123

    def test_a_refused_secret_does_not_block_the_rest_of_its_area(
        self, qtbot, monkeypatch, tmp_path
    ):
        """The secret is written last, so the area's other keys still save."""
        import hsync_desktop.credential_store_ui as cs_ui
        import hsync_desktop.crypto as crypto

        dlg, store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        dlg.load()
        monkeypatch.setattr(cs_ui.QMessageBox, "warning", staticmethod(lambda *a: None))
        crypto._keyring.fail_on_write = True
        dlg.p2p_key.setText("a-brand-new-shared-password")

        dlg.p2p_port.setValue(40124)

        assert store.value("p2p/port", 0, int) == 40124
        assert store.value("p2p/key", "") == ""

    def test_an_edited_field_is_a_passphrase(self, qtbot, monkeypatch, tmp_path):
        dlg, store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        store_secret("p2p/key", "k" * 64, settings=store, account=_P2P_ACCOUNT)
        store.setValue("p2p/key_mode", "raw")
        store.sync()
        dlg.load()

        dlg.p2p_key.setText("k" * 64 + "-changed")
        dlg._commit_p2p_key()

        assert store.value("p2p/key_mode", "", str) == "passphrase"


class TestPreferMasterDirectionGuard:
    """Prefer-primary and a directional sync are mutually exclusive: declining
    the proposed fix must restore the invariant, not leave it broken."""

    @staticmethod
    def _non_bidirectional_index(dlg) -> int:
        for i in range(dlg.sync_direction_combo.count()):
            if dlg.sync_direction_combo.itemData(i) != "bidirectional":
                return i
        raise AssertionError("no non-bidirectional direction in the combo")

    def test_declining_reverts_the_direction_to_bidirectional(self, qtbot, monkeypatch, tmp_path):
        dlg, _store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        dlg.mode_direct.setChecked(True)
        dlg.prefer_master.setChecked(True)
        monkeypatch.setattr(dlg, "_maybe_warn_prefer_master", lambda *a, **k: False)

        dlg.sync_direction_combo.setCurrentIndex(self._non_bidirectional_index(dlg))

        assert dlg.sync_direction_combo.currentData() == "bidirectional"
        assert dlg.prefer_master.isChecked() is True

    def test_accepting_disables_prefer_master(self, qtbot, monkeypatch, tmp_path):
        dlg, _store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        dlg.mode_direct.setChecked(True)
        dlg.prefer_master.setChecked(True)
        monkeypatch.setattr(dlg, "_maybe_warn_prefer_master", lambda *a, **k: True)

        dlg.sync_direction_combo.setCurrentIndex(self._non_bidirectional_index(dlg))

        assert dlg.prefer_master.isChecked() is False

    def test_declining_prefer_master_reverts_the_toggle(self, qtbot, monkeypatch, tmp_path):
        dlg, _store = _isolated_dialog(qtbot, monkeypatch, tmp_path)
        dlg.mode_direct.setChecked(True)
        dlg.sync_direction_combo.setCurrentIndex(self._non_bidirectional_index(dlg))
        monkeypatch.setattr(dlg, "_maybe_warn_prefer_master", lambda *a, **k: False)

        dlg.prefer_master.setChecked(True)

        assert dlg.prefer_master.isChecked() is False
        assert dlg.sync_direction_combo.currentData() != "bidirectional"


class TestTimeSettingFloors:
    """Too-small intervals are rejected at the widget/load boundary."""

    def test_resync_snaps_between_zero_and_the_minimum(self, qtbot, monkeypatch, tmp_path):
        dlg, _store = _isolated_dialog(qtbot, monkeypatch, tmp_path)

        dlg.resync.setValue(5)
        assert dlg.resync.value() == 20
        dlg.resync.setValue(0)
        assert dlg.resync.value() == 0

    def test_defaults_are_permissive_and_bounded(self, qtbot, monkeypatch, tmp_path):
        dlg, _store = _isolated_dialog(qtbot, monkeypatch, tmp_path)

        assert dlg.max_wait.value() == defaults.MAX_WAIT_TIMEOUT_DEFAULT
        assert dlg.max_wait.minimum() == 60
        assert dlg.retry_delay.minimum() == 5
        assert dlg.http_timeout.minimum() == 5
        assert dlg.rendezvous_timeout.minimum() == 5
        assert dlg.resync.maximum() == 3600


class TestFolderOwnershipGate:
    """The one-folder-per-share check vetoes an edit, never a pre-existing claim."""

    def test_an_unchanged_folder_is_never_vetoed(self, dialog, settings, tmp_path):
        settings.setValue("path/local", str(tmp_path / "team"))
        dialog.load()
        dialog._folder_in_use = lambda _folder, _exclude: True

        assert dialog._validate_shared_path() is None

    def test_a_changed_folder_claimed_by_another_share_is_reported(
        self, dialog, settings, tmp_path
    ):
        stored = settings.value("path/local", "", str)
        dialog._folder_in_use = lambda _folder, _exclude: True
        dialog.shared_path.setText(str(tmp_path / "another-share"))
        dialog._applier.flush()

        assert dialog._err_shared_path.text()
        assert settings.value("path/local", "", str) == stored


class TestValidatorsNameTheEditedShare:
    """The ownership checks exclude the edited share, whatever share it is."""

    def test_the_folder_check_receives_the_edited_share_id(self, dialog, tmp_path):
        asked: list[tuple[str, str]] = []
        dialog._folder_in_use = lambda folder, exclude: asked.append((folder, exclude)) or False
        dialog.shared_path.setText(str(tmp_path / "elsewhere"))

        assert dialog._validate_shared_path() is None
        assert asked == [(str(tmp_path / "elsewhere"), TEST_SHARE_ID)]

    def test_the_bucket_check_receives_the_edited_share_id(self, dialog, settings):
        settings.setValue("p2p/enabled", True)
        settings.setValue("sync/bucket", "team")
        dialog.load()
        asked: list[tuple[str, str]] = []
        dialog._p2p_bucket_in_use = lambda bucket, exclude: asked.append((bucket, exclude)) or False
        dialog.bucket.setText("other")

        assert dialog._validate_p2p_bucket() is None
        assert asked == [("other", TEST_SHARE_ID)]


class TestP2pBucketOwnershipGate:
    """One Direct-mode share per bucket: an edit is vetoed, a stored pairing never."""

    def _direct(self, dialog, settings, *, enabled=True):
        settings.setValue("p2p/enabled", enabled)
        settings.setValue("sync/bucket", "team")
        dialog.load()
        dialog._p2p_bucket_in_use = lambda _bucket, _exclude: True

    def test_the_stored_direct_mode_bucket_is_never_vetoed(self, dialog, settings):
        self._direct(dialog, settings)

        assert dialog._validate_p2p_bucket() is None

    def test_a_changed_bucket_another_direct_share_uses_is_refused(self, dialog, settings):
        self._direct(dialog, settings)
        dialog.bucket.setText("other")
        dialog._applier.flush()

        assert dialog._err_bucket.text() == tr("shares.error.bucket_duplicate")
        assert settings.value("sync/bucket", "", str) == "team"

    def test_switching_to_direct_mode_on_a_taken_bucket_is_refused(self, dialog, settings):
        self._direct(dialog, settings, enabled=False)
        dialog.mode_direct.setChecked(True)
        dialog._applier.flush()

        assert dialog._err_mode.text() == tr("shares.error.bucket_duplicate")
        assert settings.value("p2p/enabled", True, bool) is False

    def test_server_mode_releases_a_refused_bucket(self, dialog, settings):
        self._direct(dialog, settings)
        dialog.bucket.setText("other")
        dialog._applier.flush()
        assert dialog._err_bucket.text()

        dialog.mode_server.setChecked(True)
        dialog._applier.flush()

        assert not dialog._err_bucket.text()
        assert settings.value("sync/bucket", "", str) == "other"
        assert settings.value("p2p/enabled", True, bool) is False


class TestSubfolderFilterGate:
    """A non-empty filter that is not bucket-relative blocks the save."""

    def test_an_invalid_filter_is_reported_inline(self, dialog):
        dialog.filter_path.setText("/absolute/path")
        dialog._applier.flush()

        assert dialog._err_filter_path.text() == tr("settings.invalid_filter_path")

        dialog.filter_path.setText("photos/2025")
        dialog._applier.flush()
        assert dialog._err_filter_path.text() == ""


class TestLanguageCombo:
    """The Preferences language list is alphabetical by endonym and never translated."""

    def test_listed_alphabetically_by_endonym(self, preferences):
        from hsync_desktop.i18n import AUTO_LANGUAGE, SUPPORTED_LANGUAGES

        # Item 0 is the "System default" entry; the rest are the endonyms.
        assert preferences.lang_combo.itemData(0) == AUTO_LANGUAGE
        names = [
            preferences.lang_combo.itemText(i) for i in range(1, preferences.lang_combo.count())
        ]

        assert len(names) == len(SUPPORTED_LANGUAGES)
        assert names == sorted(names, key=str.casefold)


class TestLanguageAutoDefault:
    """The default preference is "System default" (follow the system locale)."""

    def test_default_selection_is_system(self, preferences, settings, monkeypatch):
        from hsync_desktop.i18n import AUTO_LANGUAGE

        dlg = preferences

        assert dlg.lang_combo.currentData() == AUTO_LANGUAGE

    def test_the_automatic_entry_names_the_language_it_resolves_to(
        self, preferences, settings, monkeypatch
    ):
        """A fresh install reads which language "System default" resolves to."""
        import hsync_desktop.i18n as i18n_mod

        monkeypatch.setattr(i18n_mod, "_detect_system_language", lambda: "it")

        dlg = preferences
        dlg._apply_translations()

        assert dlg.lang_combo.currentData() == i18n_mod.AUTO_LANGUAGE
        assert dlg.lang_combo.itemText(0) == i18n_mod.auto_entry_label()
        assert dlg.lang_combo.itemText(0).endswith(i18n_mod.SUPPORTED_LANGUAGES["it"])

    def test_an_unrelated_appearance_change_does_not_write_the_language(
        self, preferences, settings, monkeypatch
    ):
        """Only a language change writes ``appearance/language``.

        Storing the combo's value on every appearance commit would let a theme
        edit pin (or clobber) the language preference.
        """
        dlg, store = preferences, settings
        assert not store.contains("appearance/language")

        dlg.tooltips_enabled.setChecked(not dlg.tooltips_enabled.isChecked())

        assert store.contains("appearance/tooltips")
        assert not store.contains("appearance/language")

    def test_choosing_system_default_persists_the_auto_sentinel(
        self, preferences, settings, monkeypatch
    ):
        import hsync_desktop.i18n as i18n_mod

        dlg, store = preferences, settings
        monkeypatch.setattr(i18n_mod, "_current_lang", i18n_mod.get_language())
        store.setValue("appearance/language", "it")
        store.sync()
        dlg._load()

        dlg.lang_combo.setCurrentIndex(dlg.lang_combo.findData(i18n_mod.AUTO_LANGUAGE))

        assert store.value("appearance/language", "sentinel", str) == i18n_mod.AUTO_LANGUAGE


class TestFontScalePersistence:
    """The global font-size preference round-trips and falls back safely."""

    def test_round_trips(self, preferences, settings, monkeypatch):
        from hsync_desktop.config import FONT_SCALE_COMPACT

        dlg, store = preferences, settings
        dlg.font_scale_combo.setCurrentIndex(dlg.font_scale_combo.findData(FONT_SCALE_COMPACT))
        assert store.value("appearance/font_scale", "", str) == FONT_SCALE_COMPACT

        dlg._load()
        assert dlg.font_scale_combo.currentData() == FONT_SCALE_COMPACT

    def test_unknown_saved_value_falls_back_to_standard(self, preferences, settings, monkeypatch):
        from hsync_desktop.config import FONT_SCALE_STANDARD

        dlg, store = preferences, settings
        store.setValue("appearance/font_scale", "huge")
        store.sync()

        dlg._load()

        assert dlg.font_scale_combo.currentData() == FONT_SCALE_STANDARD


class TestAppearanceOrder:
    """The Preferences font-size selector sits immediately below Theme."""

    def test_font_size_row_is_immediately_below_theme(self, preferences):
        form = preferences.font_scale_combo.parentWidget().layout()
        assert isinstance(form, QFormLayout)

        def row_of(widget):
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                if item is not None and item.widget() is widget:
                    return row
            return -1

        assert row_of(preferences.font_scale_combo) == row_of(preferences.theme_combo) + 1


class TestNotificationCategoriesUi:
    """The master switch gates the per-event category toggles."""

    def test_master_toggle_disables_the_category_rows(self, preferences):
        preferences.notifications_enabled.setChecked(False)
        assert not preferences._lbl_notifications_categories.isEnabled()
        assert all(
            not toggle.isEnabled() and not label.isEnabled()
            for toggle, label in preferences.notification_toggles.values()
        )

        preferences.notifications_enabled.setChecked(True)
        assert preferences._lbl_notifications_categories.isEnabled()
        assert all(
            toggle.isEnabled() and label.isEnabled()
            for toggle, label in preferences.notification_toggles.values()
        )

    def test_categories_default_to_enabled(self, preferences):
        dlg = preferences

        assert all(toggle.isChecked() for toggle, _label in dlg.notification_toggles.values())

    def test_categories_round_trip(self, preferences, settings, monkeypatch):
        dlg, store = preferences, settings
        dlg.notification_toggles["peers"][0].setChecked(False)

        assert store.value("appearance/notifications/peers", True, bool) is False

        dlg._load()

        assert dlg.notification_toggles["peers"][0].isChecked() is False


class TestSettingsTarget:
    """The editor reads and writes its target only; app keys stay in the app store."""

    @staticmethod
    def _sentinel_editor(qtbot, monkeypatch, tmp_path):
        from PySide6.QtCore import QSettings

        from hsync_desktop.shares.target import ShareTarget
        from tests._helpers import _patch_settings_qsettings

        app = QSettings(str(tmp_path / "app.ini"), QSettings.Format.IniFormat)
        app.setValue("sync/retry_delay", 11)
        app.setValue("ui/show_advanced", True)
        _patch_settings_qsettings(monkeypatch, app)
        target_store = QSettings(str(tmp_path / "target.ini"), QSettings.Format.IniFormat)
        target_store.setValue("sync/retry_delay", 33)
        target = ShareTarget(
            settings=target_store,
            share_id="sentinel",
            is_active=False,
            secret_account=lambda key: f"shares/sentinel/{key}",
        )
        return make_share_editor(qtbot, target=target), app, target_store

    def test_it_shows_the_target_values(self, qtbot, monkeypatch, tmp_path):
        dlg, _app, _target = self._sentinel_editor(qtbot, monkeypatch, tmp_path)
        assert dlg.retry_delay.value() == 33

    def test_it_writes_the_target_only(self, qtbot, monkeypatch, tmp_path):
        dlg, app, target = self._sentinel_editor(qtbot, monkeypatch, tmp_path)

        dlg.retry_delay.setValue(44)

        assert target.value("sync/retry_delay", 0, int) == 44
        assert app.value("sync/retry_delay", 0, int) == 11

    def test_the_app_wide_advanced_switch_comes_from_the_app_store(
        self, qtbot, monkeypatch, tmp_path
    ):
        dlg, _app, _target = self._sentinel_editor(qtbot, monkeypatch, tmp_path)
        assert dlg._show_advanced

    def test_a_secret_lands_in_the_target_share_account(self, qtbot, monkeypatch, tmp_path):
        import hsync_desktop.crypto as crypto

        dlg, app, target = self._sentinel_editor(qtbot, monkeypatch, tmp_path)
        monkeypatch.setattr(type(dlg), "_confirm_rdv_key_update", lambda self: True)
        dlg.p2p_key.setText("a-long-enough-shared-password")
        dlg._commit_p2p_key()

        assert target.value("p2p/key") == "keyring::shares/sentinel/p2p/key"
        assert crypto.load_secret("p2p/key", settings=target) == "a-long-enough-shared-password"
        assert not app.contains("p2p/key")
        assert not any(user == "p2p/key" for _svc, user in crypto._keyring.entries)


class TestActiveShareSecretAccount:
    def test_the_flat_target_writes_the_share_account(self, dialog, settings, monkeypatch):
        import hsync_desktop.crypto as crypto

        monkeypatch.setattr(type(dialog), "_confirm_rdv_key_update", lambda self: True)
        dialog.p2p_key.setText("a-long-enough-shared-password")
        dialog._commit_p2p_key()

        assert settings.value("p2p/key") == f"keyring::{_P2P_ACCOUNT}"
        assert not any(user == "p2p/key" for _svc, user in crypto._keyring.entries)
