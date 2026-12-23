# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the share editor's layout, help links and controls.

Covers the editor's pages (Sync, connection, Advanced), the inline help, the
tooltips mirrored onto labels, and the application preferences that sit in
the Preferences window instead.
"""

from __future__ import annotations

import time
from unittest.mock import patch

import pytest
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QBoxLayout,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMessageBox,
)

from hsync_desktop import docs_links
from hsync_desktop.i18n import tr
from hsync_desktop.preferences.dialog import ADVANCED_PAGE, GENERAL_PAGE
from hsync_desktop.settings.share_editor import (
    _ADVANCED_TAB_INDEX,
    _CONNECTION_TAB_INDEX,
    _DELETED_FILES_TAB_INDEX,
    _SYNC_TAB_INDEX,
)
from hsync_desktop.widgets.text import escape_mnemonics
from tests._helpers import make_share_editor


class TestConnectionPageStartsAtTheChoice:
    """The connection page explains itself through its options, not a purpose line.

    The two options carry the sentences, so the page opens straight on the choice
    and stays as tall as one mode. No settings tab has a purpose line: the group
    titles and the options read as their own index.
    """

    def test_the_mode_box_comes_first(self, dialog):
        content = dialog._tabs.widget(_CONNECTION_TAB_INDEX).layout().itemAt(0).widget()
        assert content is not None
        groups = content.findChildren(QGroupBox)
        assert groups[0] is dialog._grp_mode

    def test_the_option_sentences_stay_readable_while_a_mode_is_hidden(self, dialog):
        dialog.mode_direct.setChecked(True)
        assert not dialog.server_url.isEnabled()
        # Both sentences explain the choice, so hiding a mode must not gray them.
        for label in dialog._connection_hint_labels():
            assert label.isEnabled()


class TestAdvancedLoggingPanel:
    """The share's log file sits in the editor's Advanced tab; verbosity and the
    log panel toggle are application preferences."""

    def test_the_editor_logging_group_holds_the_logfile(self, dialog):
        assert dialog._grp_advanced_logging.isAncestorOf(dialog.logfile)
        assert not hasattr(dialog, "verbose")

    def test_verbose_is_in_the_preferences_logging_group(self, preferences):
        assert preferences._grp_logging.isAncestorOf(preferences.verbose)
        page = preferences._tabs.widget(ADVANCED_PAGE)
        assert page.isAncestorOf(preferences._grp_logging)

    def test_show_log_panel_is_in_general(self, preferences):
        page = preferences._tabs.widget(GENERAL_PAGE)
        assert page.isAncestorOf(preferences.show_log_panel)

    def test_show_log_panel_label_is_translated(self, preferences):
        assert preferences._lbl_show_log_panel.text() == tr("settings.show_log_panel")


class TestP2pTooltips:
    """The p2p panel's fields explain themselves through tooltips."""

    _KEYS = {
        "p2p_rendezvous": "tip.p2p_rendezvous",
        "p2p_rendezvous_trust": "tip.p2p_rendezvous_trust",
        "p2p_rendezvous_transport": "tip.p2p_rendezvous_transport",
        "btn_manage_trusted_keys": "tip.manage_trusted_keys",
        "p2p_upnp": "tip.p2p_upnp",
    }

    def test_tooltips_shown_when_enabled(self, dialog, monkeypatch):
        monkeypatch.setattr(type(dialog), "_tips_enabled", lambda self: True)
        dialog._unsupported_widgets.clear()
        dialog._apply_tooltips()
        for name, key in self._KEYS.items():
            assert getattr(dialog, name).toolTip() == tr(key)

    def test_tooltips_hidden_when_disabled(self, dialog, monkeypatch):
        monkeypatch.setattr(type(dialog), "_tips_enabled", lambda self: False)
        dialog._unsupported_widgets.clear()
        dialog._apply_tooltips()
        for name in self._KEYS:
            assert getattr(dialog, name).toolTip() == ""


class TestRendezvousTestButton:
    """'Test Connection' in the p2p panel probes the configured rendezvous."""

    def _capture(self, monkeypatch, name):
        seen: list[str] = []
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: seen.append(a[2])))
        return seen

    def test_no_rendezvous_warns_without_probing(self, dialog, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod

        warned = self._capture(monkeypatch, "warning")
        probed: list = []
        monkeypatch.setattr(
            dialog_mod, "fetch_rendezvous_fingerprint", lambda *a, **k: probed.append(a)
        )
        dialog.p2p_rendezvous.setText("")
        dialog._on_test_rendezvous()
        assert warned == [tr("settings.test_rendezvous_no_host")]
        assert probed == []

    def test_invalid_endpoint_warns(self, dialog, monkeypatch):
        warned = self._capture(monkeypatch, "warning")
        dialog.p2p_rendezvous.setText("https://rdv.example.net")
        dialog._on_test_rendezvous()
        assert warned == [tr("settings.invalid_rendezvous_endpoint")]

    def test_unreachable_warns(self, dialog, qtbot, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod

        warned = self._capture(monkeypatch, "warning")
        monkeypatch.setattr(dialog_mod, "find_hsync_binary", lambda: "/fake/hsync")
        monkeypatch.setattr(dialog_mod, "fetch_rendezvous_fingerprint", lambda *a, **k: None)
        dialog.p2p_rendezvous.setText("rdv.example.net")
        dialog._on_test_rendezvous()
        # The probe is off the UI thread: the button shows the busy state and the
        # window keeps running instead of freezing for the CLI timeout.
        assert not dialog.btn_test_rendezvous.isEnabled()
        assert dialog.btn_test_rendezvous.text() == tr("common.checking")
        qtbot.waitUntil(lambda: bool(warned), timeout=5000)
        assert warned == [tr("settings.test_rendezvous_failure")]
        assert dialog.btn_test_rendezvous.isEnabled()
        assert dialog.btn_test_rendezvous.text() == tr("settings.test_connection")

    def test_reachable_reports_the_fingerprint(self, dialog, qtbot, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod

        infos = self._capture(monkeypatch, "information")
        monkeypatch.setattr(dialog_mod, "find_hsync_binary", lambda: "/fake/hsync")
        captured: dict = {}
        fingerprint = "sha256:" + "a" * 64

        def fake_probe(binary, host, port=None):
            captured.update(binary=binary, host=host, port=port)
            return fingerprint

        monkeypatch.setattr(dialog_mod, "fetch_rendezvous_fingerprint", fake_probe)
        dialog.p2p_rendezvous.setText("rdv.example.net:443")
        dialog._on_test_rendezvous()
        qtbot.waitUntil(lambda: bool(infos), timeout=5000)
        assert captured == {"binary": "/fake/hsync", "host": "rdv.example.net", "port": 443}
        report = f"✓ rdv.example.net:443: {fingerprint}"
        assert infos == [tr("settings.test_rendezvous_success").replace("{fingerprint}", report)]

    def test_every_configured_server_is_probed(self, dialog, qtbot, monkeypatch):
        """The field is a list: one line per server, and a dead one is visible."""
        import hsync_desktop.settings.share_editor as dialog_mod

        infos = self._capture(monkeypatch, "information")
        monkeypatch.setattr(dialog_mod, "find_hsync_binary", lambda: "/fake/hsync")
        fingerprint = "sha256:" + "b" * 64
        probed: list[tuple[str, int | None]] = []

        def fake_probe(binary, host, port=None):
            probed.append((host, port))
            return None if host == "dead.example.net" else fingerprint

        monkeypatch.setattr(dialog_mod, "fetch_rendezvous_fingerprint", fake_probe)
        dialog.p2p_rendezvous.setText("live.example.net,dead.example.net:8443")
        dialog._on_test_rendezvous()
        qtbot.waitUntil(lambda: bool(infos), timeout=5000)
        assert probed == [("live.example.net", 443), ("dead.example.net", 8443)]
        report = "\n".join(
            [
                f"✓ live.example.net:443: {fingerprint}",
                "✗ dead.example.net:8443: unreachable",
            ]
        )
        assert infos == [tr("settings.test_rendezvous_success").replace("{fingerprint}", report)]

    def test_button_disabled_in_server_mode(self, dialog):
        dialog.mode_server.setChecked(True)
        assert not dialog.btn_test_rendezvous.isEnabled()
        dialog.mode_direct.setChecked(True)
        assert dialog.btn_test_rendezvous.isEnabled()


class TestServerTestConnection:
    """'Test Connection' in the Server Mode panel probes /health off-thread."""

    def _capture(self, monkeypatch, name):
        seen: list[str] = []
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: seen.append(a[2])))
        return seen

    def test_no_url_warns_without_probing(self, dialog, monkeypatch):
        warned = self._capture(monkeypatch, "warning")
        dialog.server_url.setText("")
        dialog._on_test_connection()
        assert warned == [tr("settings.test_connection_no_url")]

    def test_success(self, dialog, qtbot, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod
        from hsync_desktop.engine.probes import ServerProbeResult

        infos = self._capture(monkeypatch, "information")
        monkeypatch.setattr(
            dialog_mod,
            "probe_server_health",
            lambda *a, **k: ServerProbeResult(True, 200, 3, False),
        )
        dialog.mode_server.setChecked(True)
        dialog.server_url.setText("https://server.example.com:9753")
        dialog._on_test_connection()
        # Non-blocking: the busy state is visible before the probe returns.
        assert not dialog.btn_test_connection.isEnabled()
        assert dialog.btn_test_connection.text() == tr("common.checking")
        qtbot.waitUntil(lambda: bool(infos), timeout=5000)
        assert infos == [tr("settings.test_connection_success")]
        assert dialog.btn_test_connection.isEnabled()

    def test_failure(self, dialog, qtbot, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod
        from hsync_desktop.engine.probes import REASON_UNREACHABLE, ServerProbeResult

        warned = self._capture(monkeypatch, "warning")
        monkeypatch.setattr(
            dialog_mod,
            "probe_server_health",
            lambda *a, **k: ServerProbeResult(False, None, 3, False, REASON_UNREACHABLE),
        )
        dialog.mode_server.setChecked(True)
        dialog.server_url.setText("https://server.example.com:9753")
        dialog._on_test_connection()
        qtbot.waitUntil(lambda: bool(warned), timeout=5000)
        assert warned == [tr("settings.test_connection_failure")]

    def test_a_bare_address_falls_back_to_the_443_proxy(self, dialog, qtbot, monkeypatch):
        """A server behind a 443 reverse proxy passes from a bare host.

        The field normalizes to ``https://host:9753``; the probe must then try
        the shared 443 fallback so the test agrees with the client's startup
        resolution instead of failing a server the sync reaches.
        """
        import hsync_desktop.settings.share_editor as dialog_mod
        from hsync_desktop.engine.probes import REASON_UNREACHABLE, ServerProbeResult

        infos = self._capture(monkeypatch, "information")

        def fake_probe(base_url, **_kwargs):
            if base_url.endswith(":443"):
                return ServerProbeResult(True, 200, 3, False)
            return ServerProbeResult(False, None, 3, False, REASON_UNREACHABLE)

        monkeypatch.setattr(dialog_mod, "probe_server_health", fake_probe)
        dialog.mode_server.setChecked(True)
        dialog.server_url.setText("217.160.132.7")  # bare -> https://...:9753
        dialog._on_test_connection()

        qtbot.waitUntil(lambda: bool(infos), timeout=5000)
        assert infos == [tr("settings.test_connection_success")]

    def test_auto_trust_retries_a_self_signed_server_without_verification(
        self, dialog, qtbot, monkeypatch
    ):
        """auto falls back to TOFU when the chain is not trusted (ADR-0051)."""
        import ssl

        import hsync_desktop.settings.share_editor as dialog_mod
        from hsync_desktop.engine.probes import REASON_UNREACHABLE, ServerProbeResult

        infos = self._capture(monkeypatch, "information")
        seen: list[ssl.VerifyMode] = []

        def fake_probe(_url, *, ssl_context, timeout):
            seen.append(ssl_context.verify_mode)
            if ssl_context.verify_mode == ssl.CERT_REQUIRED:
                return ServerProbeResult(False, None, 3, False, REASON_UNREACHABLE)
            return ServerProbeResult(True, 200, 3, False)

        monkeypatch.setattr(dialog_mod, "probe_server_health", fake_probe)
        dialog.mode_server.setChecked(True)
        dialog.server_trust.setCurrentIndex(dialog.server_trust.findData("auto"))
        dialog.server_url.setText("https://self-signed.example.com:9753")
        dialog._on_test_connection()

        qtbot.waitUntil(lambda: bool(infos), timeout=5000)
        assert infos == [tr("settings.test_connection_success")]
        assert seen == [ssl.CERT_REQUIRED, ssl.CERT_NONE]

    def test_the_rendezvous_button_label_is_untouched(self, dialog, qtbot, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod
        from hsync_desktop.engine.probes import ServerProbeResult

        monkeypatch.setattr(
            dialog_mod,
            "probe_server_health",
            lambda *a, **k: ServerProbeResult(True, 200, 3, False),
        )
        infos = self._capture(monkeypatch, "information")
        dialog.mode_server.setChecked(True)
        dialog.server_url.setText("https://server.example.com:9753")
        dialog._on_test_connection()
        assert dialog.btn_test_rendezvous.text() == tr("settings.test_connection")
        qtbot.waitUntil(lambda: bool(infos), timeout=5000)

    def test_closing_the_dialog_drops_a_pending_probe(self, dialog, qtbot, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod
        from hsync_desktop.engine.probes import ServerProbeResult

        shown = self._capture(monkeypatch, "information") + self._capture(monkeypatch, "warning")

        def slow_probe(*_a, **_k):
            time.sleep(0.2)
            return ServerProbeResult(True, 200, 3, False)

        monkeypatch.setattr(dialog_mod, "probe_server_health", slow_probe)
        dialog.mode_server.setChecked(True)
        dialog.server_url.setText("https://server.example.com:9753")
        dialog._on_test_connection()
        dialog.close_editor()
        assert dialog.btn_test_connection.text() == tr("settings.test_connection")
        assert dialog.btn_test_connection.isEnabled()
        qtbot.wait(500)
        assert shown == []

    def test_an_active_sync_keeps_the_button_disabled(self, dialog, qtbot, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod
        from hsync_desktop.engine.probes import ServerProbeResult

        infos = self._capture(monkeypatch, "information")

        def slow_probe(*_a, **_k):
            time.sleep(0.2)
            return ServerProbeResult(True, 200, 3, False)

        monkeypatch.setattr(dialog_mod, "probe_server_health", slow_probe)
        dialog.mode_server.setChecked(True)
        dialog.server_url.setText("https://server.example.com:9753")
        dialog._on_test_connection()
        # A sync starting while the probe runs must keep the button locked: the
        # result never re-enables a control the connection gate disables.
        dialog.set_connection_active(True)
        qtbot.waitUntil(lambda: bool(infos), timeout=5000)
        assert not dialog.btn_test_connection.isEnabled()
        dialog.set_connection_active(False)
        assert dialog.btn_test_connection.isEnabled()

    def test_opening_with_an_active_sync_disables_the_button(self, dialog):
        """Opening the share editor while a sync runs disables the Server Mode button.

        ``start._open_settings`` calls ``set_connection_active(engine.is_running)``
        right after building the editor, before any probe, so the Test Connection
        gate runs on that call too, not only when a probe ends.
        """
        dialog.mode_server.setChecked(True)

        dialog.set_connection_active(True)

        assert not dialog.btn_test_connection.isEnabled()

        dialog.set_connection_active(False)

        assert dialog.btn_test_connection.isEnabled()


class TestConnectionSections:
    """The connection page groups one mode at a time into its own sections."""

    @staticmethod
    def _groups(dialog) -> dict[str, QGroupBox]:
        tab = dialog._tabs.widget(_CONNECTION_TAB_INDEX)
        assert tab is not None
        return {g.title(): g for g in tab.findChildren(QGroupBox)}

    def test_the_mode_box_and_both_modes_sections(self, dialog):
        # The choice, the direct-mode boxes and the server-mode ones.
        assert set(self._groups(dialog)) == {
            escape_mnemonics(tr("settings.group.connection_mode")),
            escape_mnemonics(tr("settings.group.p2p_group")),
            escape_mnemonics(tr("settings.group.p2p_clock")),
            escape_mnemonics(tr("settings.group.p2p_rendezvous")),
            escape_mnemonics(tr("settings.group.p2p_role")),
            escape_mnemonics(tr("settings.group.sharing")),
            escape_mnemonics(tr("settings.group.server")),
            escape_mnemonics(tr("settings.group.server_certificates")),
        }

    def test_fields_are_in_the_expected_section(self, dialog):
        groups = self._groups(dialog)
        mode = groups[escape_mnemonics(tr("settings.group.p2p_group"))]
        clock = groups[escape_mnemonics(tr("settings.group.p2p_clock"))]
        rendezvous = groups[escape_mnemonics(tr("settings.group.p2p_rendezvous"))]
        role = groups[escape_mnemonics(tr("settings.group.p2p_role"))]
        sharing = groups[escape_mnemonics(tr("settings.group.sharing"))]

        assert dialog.p2p_group.parent() is mode
        assert dialog.p2p_key.parent() is mode
        # The port is advanced: revealed in place under Group.
        assert dialog.p2p_port.parent() is mode
        assert dialog.p2p_rendezvous.parent() is rendezvous
        assert dialog.p2p_rendezvous_trust.parent() is rendezvous
        assert dialog.p2p_rendezvous_transport.parent() is rendezvous
        assert dialog.rendezvous_timeout.parent() is rendezvous
        assert dialog.ntp_hosts.parent() is clock
        assert dialog.p2p_upnp.parent() is rendezvous
        assert dialog.no_mdns.parent() is rendezvous
        assert dialog.prefer_master.parent() is role
        assert dialog.p2p_trust.parent() is role
        assert dialog.serve_blocks.parent() is sharing
        assert dialog.peer_sources_max.parent() is sharing


class TestClockGroup:
    """SNTP is an override: it is reachable exactly where it is the only anchor."""

    def test_it_is_visible_without_a_search_server(self, dialog):
        dialog.set_show_advanced(False)
        dialog.p2p_rendezvous.setText("")
        dialog._refresh_clock_group()
        assert dialog._grp_p2p_clock.isHidden() is False

    def test_it_follows_the_search_server_and_the_advanced_switch(self, dialog):
        dialog.set_show_advanced(False)
        dialog.p2p_rendezvous.setText("rdv.example:443")
        dialog._refresh_clock_group()
        assert dialog._grp_p2p_clock.isHidden() is True

        dialog.set_show_advanced(True)
        dialog._refresh_clock_group()
        assert dialog._grp_p2p_clock.isHidden() is False

    def test_the_restart_note_names_an_edit_the_running_sync_has_not_seen(self, dialog):
        dialog._engine_running = lambda: True
        dialog._applied_ntp_hosts = lambda: "old.example"
        dialog.ntp_hosts.setText("new.example")

        dialog._refresh_ntp_restart_note()

        assert dialog._lbl_ntp_restart.isHidden() is False
        assert dialog._lbl_ntp_restart.text() == tr("settings.ntp_hosts_restart")

        # The comparison is canonical: a trailing comma is still being typed.
        dialog._applied_ntp_hosts = lambda: "new.example"
        dialog.ntp_hosts.setText("new.example,")
        dialog._refresh_ntp_restart_note()
        assert dialog._lbl_ntp_restart.isHidden() is True

    def test_no_note_while_the_sync_is_stopped(self, dialog):
        dialog._engine_running = lambda: False
        dialog._applied_ntp_hosts = lambda: "old.example"
        dialog.ntp_hosts.setText("new.example")

        dialog._refresh_ntp_restart_note()

        assert dialog._lbl_ntp_restart.isHidden() is True

    def test_time_servers_stay_editable_while_a_sync_runs(self, dialog):
        """The client reads the list at start, so locking it only hides the remedy."""
        dialog.set_connection_active(True)

        assert dialog.ntp_hosts.isEnabled()
        assert dialog._lbl_ntp_hosts.isEnabled()
        assert dialog.ntp_hosts.toolTip() == tr("tip.ntp_hosts")
        assert not dialog.p2p_rendezvous.isEnabled()
        assert dialog.p2p_rendezvous.toolTip() == tr("tip.disabled_during_sync")

        dialog.set_connection_active(False)
        assert dialog.ntp_hosts.isEnabled()

    def test_the_restart_note_is_reachable_during_a_sync(self, dialog):
        dialog.set_connection_active(True)
        dialog._engine_running = lambda: True
        dialog._applied_ntp_hosts = lambda: "old.example"

        dialog.ntp_hosts.setText("new.example")
        dialog._refresh_ntp_restart_note()

        assert dialog.ntp_hosts.isEnabled()
        assert dialog._lbl_ntp_restart.isHidden() is False

    def test_the_restart_note_is_retranslated(self, dialog, monkeypatch):
        import hsync_desktop.settings.share_editor as dialog_mod

        dialog._engine_running = lambda: True
        dialog._applied_ntp_hosts = lambda: "old.example"
        dialog.ntp_hosts.setText("new.example")
        dialog._refresh_ntp_restart_note()
        assert dialog._lbl_ntp_restart.isHidden() is False

        monkeypatch.setattr(dialog_mod, "tr", lambda key: f"<{key}>")
        dialog._apply_translations()

        assert dialog._lbl_ntp_restart.isHidden() is False
        assert dialog._lbl_ntp_restart.text() == "<settings.ntp_hosts_restart>"


class TestShareNameLabel:
    """The remote 'bucket' is shown first, presented as 'Share name'."""

    def test_bucket_label_uses_the_settings_key(self, dialog):
        lbl = dialog.findChild(QLabel, "lblBucket")
        assert lbl is not None
        assert lbl.text() == tr("settings.bucket")

    def test_share_name_precedes_the_local_folder(self, dialog):
        form = dialog._grp_path.layout()
        assert isinstance(form, QFormLayout)
        order: list[str] = []
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if item is None:
                continue
            if item.widget() is dialog.bucket:
                order.append("bucket")
            elif item.layout() is not None and item.layout().indexOf(dialog.shared_path) >= 0:
                order.append("shared_path")
        assert order == ["bucket", "shared_path"]

    def test_p2p_group_titles_are_retranslated(self, dialog, monkeypatch):
        import hsync_desktop.settings.tab_translations as tr_mod

        monkeypatch.setattr(tr_mod, "tr", lambda key: f"<{key}>")
        dialog._apply_translations()
        assert dialog._grp_mode.title() == "<settings.group.connection_mode>"
        assert dialog._grp_p2p_group.title() == "<settings.group.p2p_group>"
        assert dialog._grp_p2p_sharing.title() == "<settings.group.sharing>"


class TestDeletedFilesTab:
    """The trash and the deletion guard share one always-visible tab."""

    def test_the_tab_sits_between_connection_and_advanced(self, dialog):
        assert dialog._tabs.tabText(_DELETED_FILES_TAB_INDEX) == tr("settings.deleted_files")
        assert _CONNECTION_TAB_INDEX < _DELETED_FILES_TAB_INDEX < _ADVANCED_TAB_INDEX
        assert not dialog._tabs.tabIcon(_DELETED_FILES_TAB_INDEX).isNull()

    def test_the_tab_is_shown_without_the_advanced_options(self, dialog):
        dialog.set_show_advanced(False)
        assert dialog._tabs.isTabVisible(_DELETED_FILES_TAB_INDEX)
        assert not dialog._grp_trash.isHidden()
        assert not dialog._grp_deletion_guard.isHidden()

    def test_trash_group_holds_its_options(self, dialog):
        tab = dialog._tabs.widget(_DELETED_FILES_TAB_INDEX)
        assert tab.isAncestorOf(dialog._grp_trash)
        for widget in (dialog.trash_enabled, dialog.trash_retention, dialog.trash_max_size):
            assert dialog._grp_trash.isAncestorOf(widget)

    def test_guard_group_holds_its_options(self, dialog):
        tab = dialog._tabs.widget(_DELETED_FILES_TAB_INDEX)
        assert tab.isAncestorOf(dialog._grp_deletion_guard)
        for widget in (
            dialog.mass_delete_guard,
            dialog.mass_delete_threshold,
            dialog.mass_delete_percent,
        ):
            assert dialog._grp_deletion_guard.isAncestorOf(widget)

    def test_the_trash_order_is_trash_then_guard(self, dialog):
        layout = dialog._grp_trash.parentWidget().layout()
        widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
        assert widgets.index(dialog._grp_trash) < widgets.index(dialog._grp_deletion_guard)

    def test_the_deletions_choice_stays_on_the_sync_tab(self, dialog):
        assert dialog._tabs.widget(_SYNC_TAB_INDEX).isAncestorOf(dialog.deletion_policy)

    def test_a_running_sync_locks_the_tab_but_not_its_help_link(self, dialog):
        dialog.mass_delete_guard.setChecked(True)
        dialog.trash_enabled.setChecked(True)
        dialog.set_connection_active(True)
        for widget in (
            dialog.trash_enabled,
            dialog.trash_retention,
            dialog.mass_delete_guard,
            dialog.mass_delete_threshold,
        ):
            assert not widget.isEnabled()
        assert not dialog._lbl_trash_retention.isEnabled()
        assert not dialog._lbl_guard_threshold.isEnabled()
        assert dialog._lbl_help_deleted_files.isEnabled()
        dialog.set_connection_active(False)
        assert dialog.mass_delete_threshold.isEnabled()
        assert dialog._lbl_guard_threshold.isEnabled()

    def test_every_tab_keeps_its_help_link_clickable_during_a_sync(self, dialog):
        dialog.set_connection_active(True)
        for link in (
            dialog._lbl_help_sync,
            dialog._lbl_help_deleted_files,
            dialog._lbl_help_advanced,
        ):
            assert link.isEnabled()

    def test_the_thresholds_follow_the_guard_switch(self, dialog):
        dialog.mass_delete_guard.setChecked(True)
        assert dialog.mass_delete_threshold.isEnabled()
        assert dialog.mass_delete_percent.isEnabled()
        dialog.mass_delete_guard.setChecked(False)
        assert not dialog.mass_delete_threshold.isEnabled()
        assert not dialog.mass_delete_percent.isEnabled()
        assert not dialog._lbl_guard_threshold.isEnabled()
        assert not dialog._lbl_guard_percent.isEnabled()

    def test_ending_a_sync_keeps_the_thresholds_off_with_the_guard_off(self, dialog):
        dialog.mass_delete_guard.setChecked(False)
        dialog.set_connection_active(True)
        dialog.set_connection_active(False)
        assert dialog.mass_delete_guard.isEnabled()
        assert not dialog.mass_delete_threshold.isEnabled()

    def test_never_delete_grays_the_rows_and_their_captions(self, dialog):
        dialog.trash_enabled.setChecked(True)
        dialog.mass_delete_guard.setChecked(True)
        index = dialog.deletion_policy.findData("keep")
        dialog.deletion_policy.setCurrentIndex(index)
        dialog._refresh_dependent_controls()
        for widget, label in dialog._deletion_label_pairs()[1:]:
            assert not widget.isEnabled()
            assert not label.isEnabled()

    def test_simulation_grays_the_captions_too(self, dialog):
        dialog.trash_enabled.setChecked(True)
        dialog.dry_run.setChecked(True)
        assert not dialog.trash_enabled.isEnabled()
        assert not dialog._lbl_trash_enabled.isEnabled()
        dialog.dry_run.setChecked(False)
        assert dialog.trash_enabled.isEnabled()
        assert dialog._lbl_trash_enabled.isEnabled()


class TestSyncGrouping:
    """The Sync tab groups: scope is visible; engine knobs advanced."""

    def test_scope_group_is_visible_and_holds_its_options(self, dialog):
        assert not dialog._grp_scope.isHidden()
        assert dialog._grp_scope.isAncestorOf(dialog.filter_path)
        assert dialog._grp_scope.isAncestorOf(dialog.ignore_patterns)
        assert dialog._grp_scope.isAncestorOf(dialog.btn_edit_hsyncignore)

    def test_sync_mode_holds_the_in_place_advanced_rows(self, dialog):
        assert dialog._grp_sync.isAncestorOf(dialog.auto_sync)
        assert dialog._grp_sync.isAncestorOf(dialog.auto_apply)
        assert dialog._grp_sync.isAncestorOf(dialog.dry_run)
        # Revealed in place: hidden until the advanced options are on.
        assert dialog.auto_apply.isHidden()
        assert dialog.dry_run.isHidden()

    def test_transfer_group_holds_the_engine_limits_and_is_advanced(self, dialog):
        assert dialog._grp_transfer.isAncestorOf(dialog.compression_enabled)
        assert dialog._grp_transfer.isAncestorOf(dialog.min_free_disk_space)
        assert dialog._grp_transfer.isAncestorOf(dialog.max_inbound_size)
        assert dialog._grp_transfer in dialog._advanced_groups
        assert dialog._grp_transfer.isHidden()


class TestLabelTooltips:
    """Tooltips are mirrored onto the paired labels, per the preference."""

    _PAIRS = [
        ("p2p_group", "lblP2pGroup", "tip.p2p_group"),
        ("ntp_hosts", "_lbl_ntp_hosts", "tip.ntp_hosts"),
        ("shared_path", "lblSharedPath", "tip.shared_path"),
        ("bucket", "lblBucket", "tip.bucket"),
        ("p2p_upnp", "_lbl_p2p_upnp", "tip.p2p_upnp"),
        ("logfile", "lblLogfile", "tip.logfile"),
    ]

    def _label(self, dialog, name):
        if name.startswith("_"):
            return getattr(dialog, name)
        return dialog.findChild(QLabel, name)

    def test_labels_mirror_the_field_tooltip(self, dialog, monkeypatch):
        monkeypatch.setattr(type(dialog), "_tips_enabled", lambda self: True)
        dialog._unsupported_widgets.clear()
        dialog._apply_tooltips()
        for _field, label_name, key in self._PAIRS:
            label = self._label(dialog, label_name)
            assert label is not None, label_name
            assert label.toolTip() == tr(key), label_name

    def test_labels_cleared_when_tooltips_disabled(self, dialog, monkeypatch):
        monkeypatch.setattr(type(dialog), "_tips_enabled", lambda self: False)
        dialog._unsupported_widgets.clear()
        dialog._apply_tooltips()
        for _field, label_name, _key in self._PAIRS:
            label = self._label(dialog, label_name)
            assert label is not None
            assert label.toolTip() == "", label_name

    def test_preferences_labels_mirror_the_field_tooltip(self, preferences, monkeypatch):
        monkeypatch.setattr(type(preferences), "_tips_enabled", lambda self: True)
        preferences._apply_tooltips()
        assert preferences._lbl_verbose.toolTip() == tr("tip.verbose")
        assert preferences._lbl_show_log_panel.toolTip() == tr("tip.show_log_panel")


class TestNoApplyCancelPair:
    """The windows apply every change as it is made: no button can confirm it.

    An OK/Apply pair would be a lie (there is nothing pending to confirm) and a
    Cancel button would promise a rollback the windows cannot do, so the share
    editor, Preferences and Shares are closed with their title bar (or Esc)
    like the platform's own preferences.
    """

    @staticmethod
    def _button_boxes(widget):
        from PySide6.QtWidgets import QDialogButtonBox

        return widget.findChildren(QDialogButtonBox)

    def test_the_share_editor_carries_no_button_box(self, dialog):
        assert self._button_boxes(dialog) == []

    def test_preferences_carries_no_button_box(self, preferences):
        assert self._button_boxes(preferences) == []

    def test_shares_carries_no_button_box(self, window, qtbot):
        from hsync_desktop.shares.dialog import SharesDialog

        shares = SharesDialog(window, window)
        qtbot.addWidget(shares)
        assert self._button_boxes(shares) == []

    def test_closing_the_editor_keeps_what_was_applied(self, dialog, settings):
        dialog.retry_delay.setValue(dialog.retry_delay.value() % 50 + 7)
        expected = dialog.retry_delay.value()
        dialog.close_editor()
        settings.sync()
        assert settings.value("sync/retry_delay", None, int) == expected

    def test_closing_preferences_keeps_what_was_applied(self, preferences, settings):
        preferences.show_log_panel.setChecked(
            not settings.value("appearance/show_log", False, bool)
        )
        expected = preferences.show_log_panel.isChecked()
        preferences.close()  # the title-bar X / Esc path
        settings.sync()
        assert settings.value("appearance/show_log", None, bool) is expected


class TestConnectionModeSwitch:
    """One mode at a time: the page shows the selected half and keeps both.

    The choice is exclusive, so the page is never as tall as the two modes: the
    option you did not pick stays one click away at the top, and its values
    survive a switch because only their visibility changes.
    """

    def test_the_selected_mode_shows_only_its_half(self, dialog):
        dialog.mode_direct.setChecked(True)
        assert not dialog._direct_section.isHidden()
        assert dialog._server_section.isHidden()

        dialog.mode_server.setChecked(True)
        assert dialog._direct_section.isHidden()
        assert not dialog._server_section.isHidden()

    def test_switching_back_keeps_the_other_modes_values(self, dialog):
        dialog.server_url.setText("https://server.example.com")
        dialog.p2p_group.setText("my-group")

        dialog.mode_direct.setChecked(True)
        dialog.mode_server.setChecked(True)

        assert dialog.server_url.text() == "https://server.example.com"
        assert dialog.p2p_group.text() == "my-group"

    def test_the_saved_mode_follows_the_selection(self, dialog, settings):
        dialog.mode_server.setChecked(True)
        assert settings.value("p2p/enabled", True, bool) is False

        dialog.mode_direct.setChecked(True)
        assert settings.value("p2p/enabled", False, bool) is True

    def test_an_invalid_endpoint_is_reported_inline(self, dialog, settings):
        """The server address validates on its own edit, with no modal veto."""
        stored = settings.value("connection/server_url", "", str)
        dialog.server_url.setText("ftp://example.com")
        assert dialog._applier is not None
        dialog._applier.flush()  # a text field commits after its typing pause
        assert dialog._err_server_url.text() == tr("settings.invalid_server_endpoint")
        assert settings.value("connection/server_url", "", str) == stored

    def test_a_valid_endpoint_is_canonical_and_stored_at_once(self, dialog, settings):
        from hsync_desktop.engine import normalize_server_endpoint

        dialog.server_url.setText("server.example.com")
        assert dialog._applier is not None
        dialog._applier.flush()
        expected = normalize_server_endpoint("server.example.com")
        assert dialog._err_server_url.text() == ""
        assert dialog.server_url.text() == expected
        assert settings.value("connection/server_url", "", str) == expected

    def test_the_choice_is_locked_during_a_sync(self, dialog):
        dialog.set_connection_active(True)
        assert not dialog.mode_direct.isEnabled()
        assert not dialog.mode_server.isEnabled()

        dialog.set_connection_active(False)
        assert dialog.mode_direct.isEnabled()
        assert dialog.mode_server.isEnabled()


class TestTabOrderAndDefaultMode:
    """The p2p tab precedes Server Mode and a fresh install defaults to p2p."""

    def test_the_connection_tab_follows_sync(self, dialog):
        assert dialog._tabs.tabText(_CONNECTION_TAB_INDEX) == tr("settings.connection")
        assert _SYNC_TAB_INDEX < _CONNECTION_TAB_INDEX < _ADVANCED_TAB_INDEX

    def test_tab_indices_point_to_the_right_pages(self, dialog):
        assert (
            dialog._tabs.widget(_CONNECTION_TAB_INDEX).findChild(QLineEdit, "p2pGroup") is not None
        )
        assert (
            dialog._tabs.widget(_CONNECTION_TAB_INDEX).findChild(QLineEdit, "serverUrl") is not None
        )

    def test_fresh_install_defaults_to_p2p_mode(self, qtbot, monkeypatch, tmp_path):
        from PySide6.QtCore import QSettings

        import hsync_desktop.settings.share_editor as dialog_mod

        s = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        assert not s.contains("p2p/enabled")
        monkeypatch.setattr(dialog_mod, "QSettings", lambda *a, **k: s)
        dlg = make_share_editor(qtbot)
        qtbot.addWidget(dlg)
        assert dlg.mode_direct.isChecked()
        # The transport selector defaults to the shared RFC 8305 default.
        assert dlg.p2p_rendezvous_transport.currentData() == "auto"

    def test_transport_selector_is_persisted(self, qtbot, monkeypatch, tmp_path):
        """The chosen transport is stored on the change and survives a reopen."""
        from PySide6.QtCore import QSettings

        import hsync_desktop.settings.share_editor as dialog_mod

        s = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(dialog_mod, "QSettings", lambda *a, **k: s)
        dlg = make_share_editor(qtbot)
        qtbot.addWidget(dlg)
        idx = dlg.p2p_rendezvous_transport.findData("tcp")
        dlg.p2p_rendezvous_transport.setCurrentIndex(max(idx, 0))
        assert s.value("p2p/rendezvous_transport") == "tcp"

        dlg2 = make_share_editor(qtbot)
        qtbot.addWidget(dlg2)
        assert dlg2.p2p_rendezvous_transport.currentData() == "tcp"


class TestActionButtonRows:
    """Manage-keys / Verify share one responsive row per panel."""

    def test_p2p_verify_button_is_labelled(self, dialog):
        assert dialog.btn_test_rendezvous.text() == tr("settings.test_connection")

    def test_server_verify_button_is_labelled(self, dialog):
        assert dialog.btn_test_connection.text() == tr("settings.test_connection")

    @staticmethod
    def _assert_row_matches_its_room(buttons) -> None:
        """Side by side when the pair fits the column, stacked when it does not.

        The column is capped, so "the window is roomy" does not imply the pair
        fits: Windows' larger metrics stack it at the default font.
        """
        parent = buttons[0].parent()
        assert parent is buttons[1].parent()
        room = parent.width()
        needed = sum(button.sizeHint().width() for button in buttons) + parent.layout().spacing()
        horizontal = parent.layout().direction() == QBoxLayout.Direction.LeftToRight
        assert horizontal == (needed <= room), (needed, room, horizontal, buttons[0].text())
        for button in buttons:
            assert button.width() >= button.sizeHint().width(), button.text()

    def test_p2p_actions_fit_or_stack_with_the_column(self, dialog, qtbot, monkeypatch):
        from PySide6.QtCore import QSize

        import hsync_desktop.settings.tab_builders as tab_builders

        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(4000, 4000))
        dialog.show()
        qtbot.waitExposed(dialog)
        dialog.set_current_tab(_CONNECTION_TAB_INDEX)
        tab_builders.fit_current_tab(dialog)
        qtbot.wait(10)

        self._assert_row_matches_its_room(
            (dialog.btn_manage_trusted_keys, dialog.btn_test_rendezvous)
        )

    def test_server_actions_fit_or_stack_with_the_column(self, dialog, qtbot, monkeypatch):
        from PySide6.QtCore import QSize

        import hsync_desktop.settings.tab_builders as tab_builders

        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(4000, 4000))
        dialog.show()
        qtbot.waitExposed(dialog)
        dialog.set_current_tab(_CONNECTION_TAB_INDEX)
        tab_builders.fit_current_tab(dialog)
        qtbot.wait(10)

        self._assert_row_matches_its_room(
            (dialog.btn_manage_trusted_keys_server, dialog.btn_test_connection)
        )


class TestDisabledDuringSyncVisual:
    """The Sync, connection and Advanced panels gray their labels while a sync runs."""

    @staticmethod
    def _labels(dialog, index: int, exclude: tuple = ()) -> list[QLabel]:
        tab = dialog._tabs.widget(index)
        assert tab is not None
        # The connection page's option sentences stay readable: they explain the
        # choice, not a setting the lock could freeze. The help link stays
        # clickable on every page.
        return [
            lbl
            for lbl in tab.findChildren(QLabel)
            if lbl not in dialog._unsupported_labels
            and lbl not in exclude
            and lbl.objectName() != "helpLink"
        ]

    def _p2p_labels(self, dialog) -> list[QLabel]:
        # Time servers stay editable while a sync runs, so their caption (and the
        # restart note beside it) follow the field, not the lock.
        return self._labels(
            dialog,
            _CONNECTION_TAB_INDEX,
            exclude=(
                *dialog._connection_hint_labels(),
                dialog._lbl_ntp_hosts,
                dialog._lbl_ntp_restart,
            ),
        )

    def test_labels_are_grayed_while_sync_is_active(self, dialog):
        dialog.mode_direct.setChecked(True)
        dialog.set_connection_active(True)
        sync_labels = self._labels(dialog, 0)
        p2p_labels = self._p2p_labels(dialog)
        assert sync_labels and p2p_labels
        assert all(not lbl.isEnabled() for lbl in sync_labels)
        assert all(not lbl.isEnabled() for lbl in p2p_labels)
        assert dialog._lbl_ntp_hosts.isEnabled()

    def test_labels_are_restored_when_sync_stops(self, dialog):
        dialog.mode_direct.setChecked(True)
        dialog.set_connection_active(True)
        dialog.set_connection_active(False)
        assert all(lbl.isEnabled() for lbl in self._labels(dialog, 0))
        assert all(lbl.isEnabled() for lbl in self._p2p_labels(dialog))

    def test_the_mode_not_in_use_leaves_no_grayed_page_after_a_sync(self, dialog):
        dialog.mode_server.setChecked(True)
        dialog.set_connection_active(True)
        dialog.set_connection_active(False)
        # The direct half is hidden, not a page of grayed controls left behind.
        assert dialog._direct_section.isHidden()
        assert not dialog._server_section.isHidden()
        assert dialog.server_url.isEnabled()


class TestServerModeSections:
    """The Server Mode tab is grouped like the other settings tabs."""

    def test_the_two_sections_exist(self, dialog):
        assert dialog._grp_server.title() == tr("settings.group.server")
        assert dialog._grp_server_certificates.title() == tr("settings.group.server_certificates")

    def test_each_section_holds_its_fields(self, dialog):
        assert dialog._grp_server.isAncestorOf(dialog.server_url)
        assert dialog._grp_server.isAncestorOf(dialog.api_key)
        assert dialog._grp_server.isAncestorOf(dialog.server_trust)
        assert dialog._grp_server.isAncestorOf(dialog.btn_manage_trusted_keys_server)
        assert dialog._grp_server.isAncestorOf(dialog.btn_test_connection)
        # The request timeout is advanced, revealed in place under Server.
        assert dialog._grp_server.isAncestorOf(dialog.http_timeout)
        assert dialog._grp_server_certificates.isAncestorOf(dialog.insecure)
        assert dialog._grp_server_certificates.isAncestorOf(dialog.ca_cert)

    def test_the_sections_live_in_the_connection_tab(self, dialog):
        tab = dialog._tabs.widget(_CONNECTION_TAB_INDEX)
        for group in (
            dialog._grp_server,
            dialog._grp_server_certificates,
        ):
            assert tab.isAncestorOf(group)

    def test_the_mode_box_holds_the_two_exclusive_options(self, dialog):
        assert dialog._grp_mode.isAncestorOf(dialog.mode_direct)
        assert dialog._grp_mode.isAncestorOf(dialog.mode_server)
        assert dialog.mode_direct.autoExclusive() and dialog.mode_server.autoExclusive()


def _activate_tab(dialog, index: int) -> None:
    """Select *index*, revealing the Advanced tab first (hidden by default)."""
    if index == _ADVANCED_TAB_INDEX:
        dialog.set_show_advanced(True)
    dialog._tabs.setCurrentIndex(index)


_TAB_HELP_LINKS = [
    (_SYNC_TAB_INDEX, "_lbl_help_sync", docs_links.SETTINGS_SYNC_GUIDE, "help.settings_sync"),
    (
        _CONNECTION_TAB_INDEX,
        "_lbl_help_connection",
        docs_links.SETTINGS_CONNECTION_GUIDE,
        "help.settings_connection",
    ),
    (
        _DELETED_FILES_TAB_INDEX,
        "_lbl_help_deleted_files",
        docs_links.SETTINGS_DELETED_FILES_GUIDE,
        "help.settings_deleted_files",
    ),
    (
        _ADVANCED_TAB_INDEX,
        "_lbl_help_advanced",
        docs_links.SETTINGS_ADVANCED_GUIDE,
        "help.settings_advanced",
    ),
]


class TestTheTabHelpLinks:
    """One documentation link per settings tab, on the tab's own page.

    The three guides mirror their tab group by group, so a link inside every group
    would repeat one destination and add a row to each of them. The single link
    sits above the first group, because the page scrolls.
    """

    @pytest.mark.parametrize(("index", "attr", "url", "text_key"), _TAB_HELP_LINKS)
    def test_the_link_sits_on_its_tab_with_the_expected_target(
        self, dialog, index, attr, url, text_key
    ):
        label = getattr(dialog, attr)
        page = dialog._tabs.widget(index)

        assert page.isAncestorOf(label)
        assert label.objectName() == "helpLink"
        assert label.property("docsUrl") == url
        assert url in label.text()
        assert tr(text_key) in label.text()
        assert label.accessibleName() == tr(text_key)

    @pytest.mark.parametrize(("index", "attr", "url", "text_key"), _TAB_HELP_LINKS)
    def test_the_link_carries_an_icon_before_the_text(self, dialog, index, attr, url, text_key):
        """The affordance is not text-only: the glyph gets its own inset."""
        label = getattr(dialog, attr)

        assert label.contentsMargins().left() > 0

    @pytest.mark.parametrize(("index", "attr", "url", "text_key"), _TAB_HELP_LINKS)
    def test_it_opens_the_page_above_the_first_group(self, dialog, index, attr, url, text_key):
        label = getattr(dialog, attr)
        content = label.parentWidget()

        assert content.layout().itemAt(0).widget() is label

    @pytest.mark.parametrize(("index", "attr", "url", "text_key"), _TAB_HELP_LINKS)
    def test_a_tab_has_exactly_one_help_link(self, dialog, index, attr, url, text_key):
        page = dialog._tabs.widget(index)

        assert len(page.findChildren(QLabel, "helpLink")) == 1

    @pytest.mark.parametrize(("index", "attr", "url", "text_key"), _TAB_HELP_LINKS)
    def test_clicking_it_opens_that_tabs_guide(self, dialog, index, attr, url, text_key):
        label = getattr(dialog, attr)
        with patch.object(docs_links.QDesktopServices, "openUrl") as open_url:
            label.linkActivated.emit(url)

        assert open_url.call_args.args[0].toString() == url

    @pytest.mark.parametrize(("index", "attr", "url", "text_key"), _TAB_HELP_LINKS)
    def test_the_link_occupies_one_text_line(self, dialog, qtbot, index, attr, url, text_key):
        """A rich-text label must not reserve three lines for one line of text."""
        _activate_tab(dialog, index)
        dialog.show()
        qtbot.wait(1)
        label = getattr(dialog, attr)

        assert label.height() <= 2 * label.fontMetrics().height()


class TestTheHelpShortcut:
    """F1 opens the guide of the tab in front.

    ``Help → Documentation`` binds F1 on the main window only, so the modal
    dialog is free to follow the desktop convention instead of stealing it.
    """

    def test_the_shortcut_is_the_platform_help_key(self, dialog):
        assert dialog._act_help_tab.shortcut() == QKeySequence(
            QKeySequence.StandardKey.HelpContents
        )

    @pytest.mark.parametrize(("index", "attr", "url", "text_key"), _TAB_HELP_LINKS)
    def test_it_opens_the_current_tabs_guide(self, dialog, index, attr, url, text_key):
        _activate_tab(dialog, index)

        with patch.object(docs_links.QDesktopServices, "openUrl") as open_url:
            dialog._act_help_tab.trigger()

        assert open_url.call_args.args[0].toString() == url


class TestThePreferencesHelpLinks:
    """Each Preferences page opens on its own section of the Preferences guide."""

    @pytest.mark.parametrize("index", range(len(docs_links.PREFERENCES_GUIDES)))
    def test_each_page_has_one_link_to_its_section(self, preferences, index):
        page = preferences._tabs.widget(index)
        links = page.findChildren(QLabel, "helpLink")
        url = docs_links.PREFERENCES_GUIDES[index]

        assert len(links) == 1
        assert links[0].property("docsUrl") == url
        assert tr("help.preferences") in links[0].text()

    @pytest.mark.parametrize("index", range(len(docs_links.PREFERENCES_GUIDES)))
    def test_the_help_key_opens_the_current_pages_section(self, preferences, index):
        preferences.set_current_page(index)
        (action,) = [
            a
            for a in preferences.actions()
            if a.shortcut() == QKeySequence(QKeySequence.StandardKey.HelpContents)
        ]
        with patch.object(docs_links.QDesktopServices, "openUrl") as open_url:
            action.trigger()

        assert open_url.call_args.args[0].toString() == docs_links.PREFERENCES_GUIDES[index]


class TestTheAutoApplyToggle:
    """*Apply changes that delete nothing* is on by default and names its scope.

    The caption dropped "without asking": the dialog still asks for any plan that
    deletes something (and for the first plan of an installation), so the label
    must not promise silence.
    """

    def test_it_is_on_by_default(self, dialog):
        assert dialog.auto_apply.isChecked() is True

    def test_the_caption_names_the_scope(self, dialog):
        assert dialog._lbl_auto_apply.text() == tr("settings.auto_apply")


class TestTheTrashRetentionRow:
    """The trash is a switch plus a restore window bounded by the shared maximum."""

    def test_it_is_bounded_and_translated(self, dialog):
        from hsync_desktop.config import TRASH_RETENTION_DAYS_MAX

        assert dialog.trash_retention.minimum() == 1
        assert dialog.trash_retention.maximum() == TRASH_RETENTION_DAYS_MAX
        assert dialog._lbl_trash_retention.text() == tr("settings.trash_retention")
        assert dialog._lbl_trash_enabled.text() == tr("settings.trash_enabled")

    def test_the_window_is_only_meaningful_while_the_trash_is_on(self, dialog):
        dialog.trash_enabled.setChecked(False)
        assert not dialog.trash_retention.isEnabled()

        dialog.trash_enabled.setChecked(True)
        assert dialog.trash_retention.isEnabled()

    def test_no_value_reads_as_disabled(self, dialog):
        """`0` is not the dialog's word for off: the switch is (ADR-0056)."""
        dialog.trash_retention.setValue(dialog.trash_retention.minimum())

        assert dialog.trash_retention.value() == 1
        assert dialog.trash_retention.text() == tr("settings.trash_retention_days", 1)


class TestTheTrashSizeRow:
    """The store budget is a whole-GB spin whose 0 hands the cap to the client."""

    def test_it_is_bounded_suffixed_and_translated(self, dialog):
        from hsync_desktop.config import GUI_TRASH_MAX_SIZE_GB_MAX

        assert dialog.trash_max_size.maximum() == GUI_TRASH_MAX_SIZE_GB_MAX
        assert dialog.trash_max_size.suffix() == " GB"
        assert dialog._lbl_trash_max_size.text() == tr("settings.trash_max_size")

    def test_zero_reads_as_auto(self, dialog):
        dialog.trash_max_size.setValue(0)

        assert dialog.trash_max_size.text() == tr("settings.auto")

    def test_both_spins_follow_the_trash_switch(self, dialog):
        # A store budget with the trash off would promise storage nothing keeps.
        dialog.trash_enabled.setChecked(False)
        assert not dialog.trash_retention.isEnabled()
        assert not dialog.trash_max_size.isEnabled()

        dialog.trash_enabled.setChecked(True)
        assert dialog.trash_retention.isEnabled()
        assert dialog.trash_max_size.isEnabled()

    def test_both_spins_are_disabled_at_load_when_the_trash_is_off(
        self, qtbot, monkeypatch, tmp_path
    ):
        """``setChecked`` in ``load`` emits no ``toggled`` at the widget default,
        so the initial gate cannot rely on the signal."""
        from tests._helpers import _patch_settings_qsettings, _settings

        store = _settings(tmp_path)
        store.setValue("sync/trash_enabled", False)
        _patch_settings_qsettings(monkeypatch, store)
        dlg = make_share_editor(qtbot)
        qtbot.addWidget(dlg)

        assert not dlg.trash_retention.isEnabled()
        assert not dlg.trash_max_size.isEnabled()


class TestEditorLayout:
    """The share's pages are tabs and every switch closes its row."""

    def test_the_share_pages_are_listed_in_order(self, dialog):
        dialog.set_show_advanced(True)
        texts = [dialog._tabs.tabText(i) for i in range(dialog._tabs.count())]
        assert texts == [
            escape_mnemonics(tr("settings.sync")),
            escape_mnemonics(tr("settings.connection")),
            escape_mnemonics(tr("settings.deleted_files")),
            escape_mnemonics(tr("settings.advanced")),
        ]

    def test_the_editor_holds_no_application_preference(self, dialog):
        assert not hasattr(dialog, "theme_combo")

    def test_every_switch_sits_at_the_end_of_its_row(self, dialog):
        from PySide6.QtWidgets import QSizePolicy

        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        toggles = dialog.findChildren(ToggleSwitch)
        assert toggles
        for toggle in toggles:
            assert toggle.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding


class TestActionRowVisibility:
    """An action row disappears with its last visible button."""

    def test_a_single_button_row_follows_its_button(self, dialog):
        row = dialog.btn_reset_state.parentWidget()
        dialog.btn_reset_state.setVisible(False)
        assert row.isHidden()
        dialog.btn_reset_state.setVisible(True)
        assert not row.isHidden()

    def test_the_group_key_action_sits_with_the_shared_password(self, dialog):
        """The key is derived from the password: its action is in the same group."""
        assert dialog._grp_p2p_group.isAncestorOf(dialog.btn_show_group_key)
        assert dialog._grp_p2p_group.isAncestorOf(dialog.p2p_key)

    def test_the_group_key_row_follows_its_button(self, dialog):
        row = dialog.btn_show_group_key.parentWidget()
        dialog.btn_show_group_key.setVisible(False)
        assert row.isHidden()
        dialog.btn_show_group_key.setVisible(True)
        assert not row.isHidden()
