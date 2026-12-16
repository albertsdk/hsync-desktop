# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Tests for the Help → "Engine command…" dialog."""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication

from hsync_desktop.engine.launch_snapshot import LaunchSnapshot
from hsync_desktop.engine.manual_command import ManualCommand
from hsync_desktop.engine_command_dialog import EngineCommandDialog
from hsync_desktop.i18n import tr


def _actual() -> LaunchSnapshot:
    return LaunchSnapshot.capture(
        "/opt/hsync",
        ["p2p", "-b", "shared", "-p", "/data", "--events-json-fd", "7"],
        {
            "HSYNC_SERVER_URL": "https://srv.example",
            "HSYNC_P2P_PASSPHRASE": "sentinel-secret",
        },
        started_at=1_700_000_000.0,
    )


def _manual(*, keyless: bool = False) -> ManualCommand:
    return ManualCommand(
        command_line="hsync p2p -b shared -p /data --env-file hsync.env",
        env_file='HSYNC_SERVER_TRUST=auto\nHSYNC_P2P_PASSPHRASE="YOUR_SHARED_PASSWORD"',
        keyless=keyless,
        secret_var="HSYNC_P2P_PASSPHRASE",
    )


class TestEngineCommandDialog:
    def test_shows_both_tabs_and_the_redacted_actual_line(self, qtbot):
        actual = _actual()
        dialog = EngineCommandDialog(actual, _manual())
        qtbot.addWidget(dialog)

        assert dialog._tabs.count() == 2
        assert dialog._tabs.tabText(0) == tr("engine.command.tab.last_run")
        assert dialog._tabs.tabText(1) == tr("engine.command.tab.manual")
        assert "sentinel-secret" not in dialog._actual_text.toPlainText()
        assert "****" in dialog._actual_text.toPlainText()
        assert actual.command_line() in dialog._actual_text.toPlainText()
        assert "--events-json-fd" in dialog._actual_text.toPlainText()
        assert "7" in dialog._actual_text.toPlainText()
        assert dialog._actual_copy.isEnabled()

    def test_copying_the_actual_line_uses_the_clipboard(self, qtbot):
        actual = _actual()
        dialog = EngineCommandDialog(actual, _manual())
        qtbot.addWidget(dialog)

        dialog._actual_copy.click()

        clipboard = QGuiApplication.clipboard()
        assert clipboard is not None
        assert clipboard.text() == actual.to_text()
        assert dialog._actual_copy.text() == tr("engine.command.copied")

    def test_opens_on_the_manual_tab_when_nothing_ran(self, qtbot):
        dialog = EngineCommandDialog(None, _manual())
        qtbot.addWidget(dialog)

        assert dialog._tabs.currentIndex() == 1
        assert not dialog._actual_copy.isEnabled()
        assert dialog._actual_subtitle.text() == tr("engine.command.no_run")
        assert dialog._actual_text.toPlainText() == ""

    def test_manual_tab_copies_the_command_and_the_environment_file(self, qtbot):
        manual = _manual()
        dialog = EngineCommandDialog(None, manual)
        qtbot.addWidget(dialog)

        dialog._manual_command_copy.click()
        clipboard = QGuiApplication.clipboard()
        assert clipboard is not None
        assert clipboard.text() == manual.command_line

        dialog._manual_env_copy.click()
        assert clipboard.text() == manual.env_file

    def test_keyless_note_is_shown_only_when_keyless(self, qtbot):
        keyless = EngineCommandDialog(None, _manual(keyless=True))
        qtbot.addWidget(keyless)
        assert not keyless._manual_keyless.isHidden()
        assert keyless._manual_keyless.text() == tr("engine.command.manual.keyless")

        keyed = EngineCommandDialog(None, _manual(keyless=False))
        qtbot.addWidget(keyed)
        assert keyed._manual_keyless.isHidden()

    def test_without_a_folder_the_manual_tab_is_read_only(self, qtbot):
        dialog = EngineCommandDialog(_actual(), None)
        qtbot.addWidget(dialog)

        assert dialog._manual_intro.text() == tr("engine.command.no_folder")
        assert not dialog._manual_command_copy.isEnabled()
        assert not dialog._manual_env_copy.isEnabled()
        assert dialog._manual_command_text.toPlainText() == ""
