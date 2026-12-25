# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the share editor's Advanced tab and the Preferences theme.

Covers the three share tabs, the Advanced engine-tuning controls, their
persistence, capability gating, the disabled-while-syncing behaviour and the
advanced-options visibility, plus the theme choice of Preferences.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings

from hsync_desktop.settings.tab_indices import (
    _ADVANCED_TAB_INDEX,
    _CONNECTION_TAB_INDEX,
    _DELETED_FILES_TAB_INDEX,
    _SYNC_TAB_INDEX,
)
from tests._helpers import make_share_editor


def _make_dialog(qtbot, monkeypatch, tmp_path, values: dict | None = None):
    import hsync_desktop.settings.share_editor as dialog_mod

    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    for key, value in (values or {}).items():
        store.setValue(key, value)
    store.sync()
    monkeypatch.setattr(dialog_mod, "app_settings", lambda *a, **k: store)
    dlg = make_share_editor(qtbot)
    qtbot.addWidget(dlg)
    return dlg, store


class TestTabStructure:
    def test_has_the_four_share_tabs(self, qtbot, monkeypatch, tmp_path):
        from hsync_desktop.i18n import tr

        dlg, _ = _make_dialog(qtbot, monkeypatch, tmp_path)
        assert dlg._tabs.count() == 4
        assert [dlg._tabs.tabText(i) for i in range(4)] == [
            tr("settings.sync"),
            tr("settings.connection"),
            tr("settings.deleted_files"),
            tr("settings.advanced"),
        ]
        indices = (
            _SYNC_TAB_INDEX,
            _CONNECTION_TAB_INDEX,
            _DELETED_FILES_TAB_INDEX,
            _ADVANCED_TAB_INDEX,
        )
        assert indices == (0, 1, 2, 3)

    def test_advanced_groups_exist(self, dialog):
        for attr in (
            "_grp_advanced_perf",
            "_grp_advanced_delta",
            "_grp_advanced_early",
            "_grp_advanced_logging",
            "_grp_advanced_maintenance",
        ):
            assert dialog._tabs.widget(_ADVANCED_TAB_INDEX).isAncestorOf(getattr(dialog, attr))

    def test_the_logging_group_holds_only_the_log_file(self, dialog):
        group = dialog._grp_advanced_logging
        assert group.isAncestorOf(dialog.logfile)
        assert not hasattr(dialog, "verbose")
        assert not hasattr(dialog, "bandwidth_upload")

    def test_the_app_preferences_are_not_share_fields(self, dialog):
        for attr in ("start_at_login", "show_log_panel", "theme_combo", "lang_combo"):
            assert not hasattr(dialog, attr)

    def test_peer_roles_live_in_the_sharing_group(self, dialog):
        for widget in (
            dialog.serve_blocks,
            dialog.fetch_from_peers,
            dialog.publish_inventory,
            dialog.peer_read_cap,
            dialog.peer_sources_max,
        ):
            assert dialog._grp_p2p_sharing.isAncestorOf(widget)


class TestPersistence:
    def test_round_trip(self, qtbot, monkeypatch, tmp_path):
        dlg, store = _make_dialog(
            qtbot,
            monkeypatch,
            tmp_path,
            {
                "advanced/autotune": False,
                "advanced/max_concurrent_transfers": 4,
                "advanced/delta_enabled": False,
                "advanced/delta_min_file_size_kb": 128,
                "advanced/early_transfer": True,
                "advanced/mass_delete_guard": False,
                "advanced/mass_delete_threshold": 7,
                "advanced/mass_delete_percent": 25,
                "p2p/serve_blocks": False,
                "p2p/fetch_from_peers": False,
                "p2p/publish_inventory": False,
                "p2p/peer_read_cap": 5,
                "p2p/peer_sources_max": 2,
            },
        )
        assert dlg.autotune.isChecked() is False
        assert dlg.max_concurrent_transfers.value() == 4
        assert dlg.delta_enabled.isChecked() is False
        assert dlg.delta_min_file_size.value() == 128
        assert dlg.early_transfer.isChecked() is True
        # The other devices need it too, so the sentence is not a tooltip.
        note = dlg._lbl_early_transfer_note
        assert note.text() and note.isVisibleTo(dlg._grp_advanced_early)
        assert dlg.mass_delete_guard.isChecked() is False
        assert dlg.mass_delete_threshold.value() == 7
        assert dlg.mass_delete_percent.value() == 25
        assert dlg.serve_blocks.isChecked() is False
        assert dlg.fetch_from_peers.isChecked() is False
        assert dlg.publish_inventory.isChecked() is False
        assert dlg.peer_read_cap.value() == 5
        assert dlg.peer_sources_max.value() == 2

        # The change is stored on its own (no Apply).
        dlg.max_concurrent_transfers.setValue(6)
        assert store.value("advanced/max_concurrent_transfers", 0, int) == 6


class TestDisabledDuringSync:
    def test_advanced_grayed_while_the_share_syncs(self, dialog):
        dialog.set_connection_active(True)
        assert not dialog.autotune.isEnabled()
        assert not dialog.mass_delete_guard.isEnabled()

    def test_preferences_stay_live_while_a_share_syncs(self, preferences):
        # Preferences belong to no share: a running sync never locks them.
        assert preferences.theme_combo.isEnabled()
        assert preferences.start_at_login.isEnabled()

    def test_advanced_restored_when_sync_stops(self, dialog):
        dialog.set_connection_active(True)
        dialog.set_connection_active(False)
        assert dialog.autotune.isEnabled()
        assert dialog.mass_delete_guard.isEnabled()


class TestCapabilityGating:
    def _with_flags(self, qtbot, monkeypatch, tmp_path, flags: list[str]):
        from hsync_common.protocol.capabilities import build_capabilities

        import hsync_desktop.settings.share_editor as dialog_mod
        from tests._helpers import _patch_settings_qsettings, _settings

        doc = build_capabilities(
            app_version="1.0.0",
            subcommands=["p2p"],
            cli_options_by_subcommand={"p2p": flags},
        )
        monkeypatch.setattr(dialog_mod, "get_binary_capabilities_cached", lambda: doc)
        # Isolated store in p2p mode: the p2p switches are mode-dependent, so a
        # host's stored mode would decide the outcome instead of the flags.
        _patch_settings_qsettings(monkeypatch, _settings(tmp_path))
        dlg = make_share_editor(qtbot)
        qtbot.addWidget(dlg)
        return dlg

    def test_missing_flags_disable_advanced_controls(self, qtbot, monkeypatch, tmp_path):
        dlg = self._with_flags(qtbot, monkeypatch, tmp_path, [])
        assert not dlg.autotune.isEnabled()
        assert not dlg.mass_delete_threshold.isEnabled()
        assert not dlg.serve_blocks.isEnabled()
        assert not dlg.fetch_from_peers.isEnabled()
        assert not dlg.publish_inventory.isEnabled()

    def test_advertised_flags_keep_controls_enabled(self, qtbot, monkeypatch, tmp_path):
        dlg = self._with_flags(
            qtbot,
            monkeypatch,
            tmp_path,
            [
                "--no-serve-peer-blocks",
                "--no-fetch-from-peers",
                "--no-publish-inventory",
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
            ],
        )
        assert dlg.mode_direct.isChecked()  # the isolated store runs in p2p mode
        assert dlg.autotune.isEnabled()
        assert dlg.mass_delete_threshold.isEnabled()
        for widget in (dlg.serve_blocks, dlg.fetch_from_peers, dlg.publish_inventory):
            assert widget.isEnabled()

    def test_each_peer_role_switch_follows_its_own_flag(self, qtbot, monkeypatch, tmp_path):
        """An engine that lacks one flag disables exactly that switch."""
        dlg = self._with_flags(
            qtbot,
            monkeypatch,
            tmp_path,
            ["--no-serve-peer-blocks", "--no-publish-inventory"],
        )
        assert dlg.serve_blocks.isEnabled()
        assert dlg.publish_inventory.isEnabled()
        assert not dlg.fetch_from_peers.isEnabled()

    def test_the_peer_role_switches_follow_the_mode(self, qtbot, monkeypatch, tmp_path):
        """The flags gate the switches; the mode decides where they apply."""
        dlg = self._with_flags(
            qtbot,
            monkeypatch,
            tmp_path,
            [
                "--no-serve-peer-blocks",
                "--no-fetch-from-peers",
                "--no-publish-inventory",
            ],
        )
        for widget in (dlg.serve_blocks, dlg.fetch_from_peers, dlg.publish_inventory):
            assert widget.isEnabled()

        dlg.mode_server.setChecked(True)
        for widget in (dlg.serve_blocks, dlg.fetch_from_peers, dlg.publish_inventory):
            assert not widget.isEnabled()

        dlg.mode_direct.setChecked(True)
        for widget in (dlg.serve_blocks, dlg.fetch_from_peers, dlg.publish_inventory):
            assert widget.isEnabled()


class TestAdvancedToggle:
    """The Advanced tab and sections are hidden until the toggle is enabled."""

    def test_advanced_is_hidden_by_default(self, qtbot, monkeypatch, tmp_path):
        dlg, _ = _make_dialog(qtbot, monkeypatch, tmp_path)

        assert not dlg._show_advanced
        assert not dlg._tabs.isTabVisible(_ADVANCED_TAB_INDEX)
        # Whole groups that are advanced-only.
        for group in dlg._advanced_groups:
            assert group.isHidden()
        # Rows revealed in place inside always-visible groups.
        for widgets in dlg._advanced_widgets:
            for widget in widgets:
                assert widget.isHidden()

    def test_enabling_restores_the_advanced_areas(self, qtbot, monkeypatch, tmp_path):
        dlg, _ = _make_dialog(qtbot, monkeypatch, tmp_path)

        dlg.set_show_advanced(True)

        assert dlg._tabs.isTabVisible(_ADVANCED_TAB_INDEX)
        for group in dlg._advanced_groups:
            assert not group.isHidden()
        for widgets in dlg._advanced_widgets:
            for widget in widgets:
                assert not widget.isHidden()

    def test_persisted_choice_is_restored(self, qtbot, monkeypatch, tmp_path):
        dlg, store = _make_dialog(qtbot, monkeypatch, tmp_path, {"ui/show_advanced": True})

        assert dlg._show_advanced
        assert dlg._tabs.isTabVisible(_ADVANCED_TAB_INDEX)

        # The editor never writes the app-wide switch: the Shares window does.
        dlg.set_show_advanced(False)
        assert not dlg._tabs.isTabVisible(_ADVANCED_TAB_INDEX)
        assert store.value("ui/show_advanced", False, bool) is True

    def test_a_hidden_tab_falls_back_to_a_visible_one(self, qtbot, monkeypatch, tmp_path):
        dlg, _ = _make_dialog(qtbot, monkeypatch, tmp_path)

        dlg.set_current_tab(_ADVANCED_TAB_INDEX)

        assert dlg._tabs.currentIndex() != _ADVANCED_TAB_INDEX
        assert dlg._tabs.isTabVisible(dlg._tabs.currentIndex())


class TestThemeSystem:
    """The Preferences theme combo carries stable item data and supports "system"."""

    def test_items_carry_stable_data(self, preferences):
        assert preferences.theme_combo.itemData(0) == "light"
        assert preferences.theme_combo.itemData(1) == "dark"
        assert preferences.theme_combo.itemData(2) == "system"

    def test_the_system_item_uses_the_platform_label(self, preferences):
        from hsync_desktop.i18n import tr
        from hsync_desktop.platform_ui import system_theme_label_key

        assert preferences.theme_combo.itemText(2) == tr(system_theme_label_key())

    def test_system_is_the_default(self, preferences):
        assert preferences.theme_combo.currentData() == "system"

    def test_a_stored_light_value_selects_the_light_item(self, preferences, settings):
        settings.setValue("appearance/theme", "light")
        preferences._load()

        assert preferences.theme_combo.currentData() == "light"

    def test_saving_stores_the_item_data(self, preferences, settings):
        preferences.theme_combo.setCurrentIndex(0)

        # Picking a theme stores it at once: no Apply button confirms it.
        preferences.theme_combo.setCurrentIndex(2)  # system

        assert settings.value("appearance/theme", "", str) == "system"


class TestThemeSetting:
    """The raw theme preference resolves "system" through the OS scheme."""

    def test_defaults_to_system(self, monkeypatch, tmp_path):
        import hsync_desktop.settings.cli_args as cli

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(cli, "app_settings", lambda *a, **k: store)

        assert cli.get_theme_setting() == "system"

    def test_returns_the_saved_value(self, monkeypatch, tmp_path):
        import hsync_desktop.settings.cli_args as cli

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        store.setValue("appearance/theme", "dark")
        monkeypatch.setattr(cli, "app_settings", lambda *a, **k: store)

        assert cli.get_theme_setting() == "dark"

    def test_system_resolves_to_the_os_scheme(self, monkeypatch, tmp_path):
        import hsync_desktop.settings.cli_args as cli

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(cli, "app_settings", lambda *a, **k: store)
        monkeypatch.setattr(cli, "detect_system_theme", lambda: "dark")

        assert cli.get_saved_theme() == "dark"


class TestDismissedWarningsReset:
    """The silenced deletion-risk notice has a way back in Preferences."""

    def test_the_control_lives_in_the_warnings_group(self, preferences):
        from hsync_desktop.i18n import tr
        from hsync_desktop.preferences.dialog import GENERAL_PAGE

        group = preferences._grp_warnings
        assert preferences._tabs.widget(GENERAL_PAGE).isAncestorOf(group)
        assert group.isAncestorOf(preferences.btn_reset_warnings)
        assert group.isAncestorOf(preferences._lbl_reset_warnings)
        assert preferences.btn_reset_warnings.text() == tr("settings.reset_warnings")
        assert preferences._lbl_reset_warnings.text() == tr("settings.reset_warnings_hint")

    def test_the_share_editor_has_no_such_button(self, dialog):
        assert dialog._grp_advanced_maintenance.isAncestorOf(dialog.btn_reset_state)
        assert not hasattr(dialog, "btn_deletion_risk_reset")
        assert not hasattr(dialog, "btn_reset_warnings")

    def test_it_forgets_the_acknowledgement_and_says_so(self, preferences, settings, monkeypatch):
        from PySide6.QtWidgets import QMessageBox

        settings.setValue("ui/deletion_risk_ack", "1|download-only|0123456789abcdef")
        told: list[tuple] = []
        monkeypatch.setattr(
            QMessageBox,
            "information",
            lambda *args, **kwargs: told.append(args) or QMessageBox.StandardButton.Ok,
        )

        preferences.btn_reset_warnings.click()

        assert not settings.contains("ui/deletion_risk_ack")
        assert len(told) == 1
