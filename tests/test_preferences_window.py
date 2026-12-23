# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The Preferences window: instant apply, app-wide keys, closing and chrome."""

from __future__ import annotations

import pytest
from hsync_common.format import mbps_to_bps
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence

import hsync_desktop.preferences.dialog as preferences_mod
from hsync_desktop.i18n import set_language, tr
from hsync_desktop.preferences.dialog import ADVANCED_PAGE, NETWORK_PAGE
from hsync_desktop.settings.cli_args import get_bandwidth_limits
from hsync_desktop.shares.keys import SHARE_KEYS
from hsync_desktop.widgets import config_window
from tests._helpers import make_preferences


def _press_escape(widget) -> None:
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    widget.keyPressEvent(event)


class TestInstantApply:
    def test_a_switch_is_stored_as_it_changes(self, preferences, settings):
        preferences.tooltips_enabled.setChecked(not preferences.tooltips_enabled.isChecked())
        assert settings.value("appearance/tooltips", None, bool) is (
            preferences.tooltips_enabled.isChecked()
        )

    def test_the_theme_is_stored_as_it_changes(self, preferences, settings):
        preferences.theme_combo.setCurrentIndex(preferences.theme_combo.findData("dark"))
        assert settings.value("appearance/theme", "", str) == "dark"

    def test_the_bandwidth_caps_are_app_keys(self, preferences, settings):
        preferences.bandwidth_upload.setValue(5.0)
        preferences._applier.commit_now(preferences.bandwidth_upload)

        upload, download = get_bandwidth_limits()
        assert upload == mbps_to_bps(5.0)
        assert download is None
        assert settings.contains("network/bandwidth_upload")

    def test_no_bandwidth_or_network_key_belongs_to_a_share(self):
        assert not [key for key in SHARE_KEYS if key.startswith("network/")]
        assert "sync/bandwidth_upload" not in SHARE_KEYS

    def test_detailed_output_is_an_app_key(self, preferences, settings, monkeypatch):
        monkeypatch.setattr(preferences_mod, "confirm", lambda *a, **k: False)
        preferences.verbose.setChecked(True)
        assert settings.value("output/verbose", False, bool) is True

    def test_a_pending_value_is_stored_when_the_window_closes(self, preferences, settings):
        preferences.bandwidth_download.setValue(2.0)
        preferences.close()
        assert get_bandwidth_limits()[1] == mbps_to_bps(2.0)

    def test_a_language_change_retranslates_the_open_window(self, preferences):
        set_language("it")
        try:
            assert preferences._lbl_language.text() == tr("settings.language")
            assert preferences._tabs.tabText(NETWORK_PAGE) == tr("settings.group.network")
        finally:
            set_language("en")


class TestDetailedOutputPrompt:
    def test_it_offers_the_log_panel_when_output_would_go_nowhere(
        self, preferences, settings, monkeypatch
    ):
        asked: list[str] = []
        monkeypatch.setattr(
            preferences_mod, "confirm", lambda *a, **k: asked.append(k["title"]) or True
        )
        preferences.show_log_panel.setChecked(False)

        preferences.verbose.setChecked(True)

        assert asked == [tr("warn.verbose_no_log_title")]
        assert preferences.show_log_panel.isChecked()

    def test_a_log_file_on_the_active_share_needs_no_panel(
        self, preferences, settings, monkeypatch
    ):
        asked: list[str] = []
        monkeypatch.setattr(preferences_mod, "confirm", lambda *a, **k: asked.append("x"))
        settings.setValue("output/logfile", "/tmp/hsync.log")
        preferences.show_log_panel.setChecked(False)

        preferences.verbose.setChecked(True)

        assert asked == []


class TestResetDismissedWarnings:
    def test_it_clears_the_deletion_risk_choice(self, preferences, settings, monkeypatch):
        shown: list[str] = []
        monkeypatch.setattr(
            preferences_mod.QMessageBox, "information", lambda *a, **k: shown.append(a[2])
        )
        settings.setValue("ui/deletion_risk_ack", "digest")

        preferences.btn_reset_warnings.click()

        assert not settings.contains("ui/deletion_risk_ack")
        assert shown == [tr("notif.reset_warnings_done")]


class TestClosing:
    def test_close_is_bound_to_the_standard_shortcut(self, preferences):
        bindings = QKeySequence.keyBindings(QKeySequence.StandardKey.Close) or [
            QKeySequence("Ctrl+W")
        ]
        assert preferences._close_action.shortcuts() == bindings

    @pytest.mark.parametrize(("platform", "closes"), [("linux", True), ("win32", True)])
    def test_escape_closes_outside_macos(self, preferences, qtbot, monkeypatch, platform, closes):
        monkeypatch.setattr(config_window, "escape_closes", lambda: platform != "darwin")
        preferences.show()
        _press_escape(preferences)
        assert preferences.isVisible() is not closes

    def test_escape_does_nothing_on_macos(self, preferences, monkeypatch):
        monkeypatch.setattr(config_window, "escape_closes", lambda: False)
        preferences.show()
        _press_escape(preferences)
        assert preferences.isVisible()

    def test_escape_closes_reports_the_platform_rule(self):
        assert config_window.escape_closes("darwin") is False
        assert config_window.escape_closes("linux") is True
        assert config_window.escape_closes("win32") is True

    def test_it_reopens_on_the_page_it_was_left_on(self, preferences, qtbot, monkeypatch):
        preferences.set_current_page(ADVANCED_PAGE)
        preferences.close()
        again = make_preferences(qtbot)
        assert again.current_page() == ADVANCED_PAGE


class TestMacosChrome:
    def test_the_title_is_the_visible_page_and_minimize_zoom_are_off(
        self, qtbot, monkeypatch, settings
    ):
        monkeypatch.setattr(preferences_mod.sys, "platform", "darwin")
        from hsync_desktop import platform_ui

        monkeypatch.setattr(
            preferences_mod, "preferences_entry", lambda: platform_ui.preferences_entry("darwin")
        )
        window = make_preferences(qtbot)

        window.set_current_page(NETWORK_PAGE)

        assert window.windowTitle() == tr("settings.group.network")
        flags = window.windowFlags()
        assert not flags & Qt.WindowType.WindowMinimizeButtonHint
        assert not flags & Qt.WindowType.WindowMaximizeButtonHint

    def test_elsewhere_the_title_is_the_platform_label(self, qtbot, monkeypatch, settings):
        from hsync_desktop import platform_ui

        monkeypatch.setattr(
            preferences_mod, "preferences_entry", lambda: platform_ui.preferences_entry("win32")
        )
        window = make_preferences(qtbot)
        window.set_current_page(NETWORK_PAGE)
        assert window.windowTitle() == tr("menu.preferences.windows_title")
