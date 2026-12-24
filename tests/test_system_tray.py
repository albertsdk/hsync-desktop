# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the system tray tooltip."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from hsync_desktop.i18n import tr
from hsync_desktop.platform_ui import preferences_entry
from hsync_desktop.system_tray import SystemTray, tray_is_reachable


@pytest.fixture
def tray(qapp) -> Iterator[SystemTray]:
    """A tray icon whose wrapper is released with its Qt object.

    The language-callback registry holds weak references and the context menu
    is parented when a window exists, so the wrapper is collectible without the
    old crash at interpreter exit. The fixture still deletes the C++ object for
    deterministic teardown.
    """
    widget = SystemTray()
    yield widget
    widget.hide()
    menu = widget.contextMenu()
    if menu is not None:
        widget.setContextMenu(None)
    widget.deleteLater()


class TestSimulationNote:
    """The tray tooltip repeats the mode so it is visible while minimised."""

    def test_tooltip_gains_and_loses_the_mode_note(self, tray):
        tray.update_status("connected")
        assert tr("status.connected") in tray.toolTip()
        assert tr("simulation.badge") not in tray.toolTip()

        tray.set_simulation(True)
        assert tr("simulation.badge") in tray.toolTip()

        tray.set_simulation(False)
        assert tr("simulation.badge") not in tray.toolTip()


class TestPreviewChangesEntry:
    """The tray entry answers in both states: only the window's rule disables it."""

    def test_the_entry_shows_the_windows_wording(self, tray):
        """The tray has no other text, so the window pushes the sentence.

        The same entry answers differently in the two engine states; the window
        owns that choice (``set_preview_changes_tooltip``), and the menu has to be
        told to show it.
        """
        assert tray._act_preview_changes.toolTip() == tr("tip.preview_changes")
        menu = tray.contextMenu()
        assert menu is not None
        assert menu.toolTipsVisible()

        tray.set_preview_changes_tooltip(tr("tip.compare_waiting"))
        assert tray._act_preview_changes.toolTip() == tr("tip.compare_waiting")

    def test_it_emits_its_signal_with_its_own_rule(self, tray):
        emitted: list[int] = []
        tray.preview_changes_requested.connect(lambda: emitted.append(1))

        # Start's rule no longer applies to it: it answers while running.
        tray.set_start_enabled(False)
        assert tray._act_preview_changes.isEnabled()

        tray.set_preview_changes_enabled(False)
        assert not tray._act_preview_changes.isEnabled()

        tray.set_preview_changes_enabled(True)
        assert tray._act_preview_changes.text() == tr("tray.preview_changes")

        tray._act_preview_changes.trigger()
        assert emitted == [1]

    def test_only_a_stop_disables_it(self, tray):
        tray.set_running(True)
        assert tray._act_preview_changes.isEnabled()

        tray.set_running(False)
        assert tray._act_preview_changes.isEnabled()

        tray.set_stopping()
        assert not tray._act_preview_changes.isEnabled()


class TestStoppingState:
    """The tray follows the window while a stop is in flight."""

    def test_stopping_names_the_state_and_disables_the_run_actions(self, tray):
        tray.set_running(True)
        tray.update_status("stopping")

        assert tr("status.stopping") in tray.toolTip()
        assert tray._act_stop.isEnabled()

        tray.set_stopping()

        assert not tray._act_start.isEnabled()
        assert not tray._act_stop.isEnabled()
        assert not tray._act_preview_changes.isEnabled()


class TestMenuOwnership:
    def test_the_context_menu_is_parented_to_the_window(self, qapp):
        """QSystemTrayIcon does not own its context menu; the window must."""
        from PySide6.QtWidgets import QWidget

        parent = QWidget()
        widget = SystemTray(parent)
        try:
            menu = widget.contextMenu()
            assert menu is not None
            assert menu.parent() is parent
        finally:
            widget.setContextMenu(None)
            widget.deleteLater()
            parent.deleteLater()


class TestMenuEntries:
    """The menu names the state and offers the navigation and info entries."""

    def test_the_state_line_names_the_link(self, tray):
        assert tray._act_status.text() == tr("status.stopped")
        assert not tray._act_status.isEnabled()

        tray.update_status("connected")
        assert tray._act_status.text() == tr("status.connected")

        tray.update_status("waiting")
        assert tray._act_status.text() == tr("status.waiting")

    def test_the_folder_entry_follows_the_folder(self, tray):
        opened: list[int] = []
        tray.open_folder_requested.connect(lambda: opened.append(1))

        assert not tray._act_open_folder.isEnabled()
        assert tray._act_open_folder.text() == tr("tray.open_folder")

        tray.set_open_folder_enabled(True)
        assert tray._act_open_folder.isEnabled()

        tray._act_open_folder.trigger()
        assert opened == [1]

    def test_the_about_entry_opens_the_app_info(self, tray):
        shown: list[int] = []
        tray.about_requested.connect(lambda: shown.append(1))

        assert tray._act_about.text() == tr("menu.help.about")

        tray._act_about.trigger()
        assert shown == [1]

    def test_the_menu_order_keeps_navigation_runs_config_and_info_apart(self, tray):
        """State, navigation, run controls, configuration, info, quit."""
        menu = tray.contextMenu()
        assert menu is not None
        actions = [a for a in menu.actions() if not a.isSeparator()]
        labels = [a.text() for a in actions]

        assert labels == [
            tr("status.stopped"),
            tr("tray.show"),
            tr("tray.open_folder"),
            tr("tray.start"),
            tr("tray.stop"),
            tr("tray.preview_changes"),
            tr("tray.notifications"),
            tr("tray.shares"),
            tr(preferences_entry().label_key),
            tr("tray.setup_wizard"),
            tr("menu.help.about"),
            tr("tray.quit"),
        ]

    def test_the_pause_entries_ask_for_their_duration(self, tray):
        """The menu names the silence it asks for; the window owns the effect."""
        asked: list[int] = []
        tray.pause_notifications_requested.connect(asked.append)

        tray._act_pause_30.trigger()
        tray._act_pause_60.trigger()
        assert asked == [30 * 60, 60 * 60]

    def test_resume_shows_only_while_a_pause_runs(self, tray):
        resumed: list[int] = []
        tray.resume_notifications_requested.connect(lambda: resumed.append(1))

        assert tray.notifications_paused is False

        tray.show_notifications_paused(60)
        assert tray.notifications_paused is True
        tray._act_resume.trigger()
        assert resumed == [1]

        tray.clear_notifications_paused()
        assert tray.notifications_paused is False

    def test_the_pause_entry_retires_when_the_pause_expires(self, tray, qtbot):
        """A menu that outlived its silence would offer a no-op."""
        tray.show_notifications_paused(0.05)
        assert tray.notifications_paused is True

        qtbot.wait(300)

        assert tray.notifications_paused is False


class TestTrayIcon:
    """The app icon carries the link state; macOS gets a template glyph."""

    @pytest.mark.parametrize(
        ("status", "state"),
        [
            ("connected", "connected"),
            ("transferring", "connected"),
            ("connecting", "waiting"),
            ("waiting", "waiting"),
            ("stopping", "waiting"),
            ("error", "error"),
            ("disconnected", "idle"),
            ("something-new", "idle"),
        ],
    )
    def test_status_maps_to_an_icon_state(self, status, state):
        from hsync_desktop.system_tray import _icon_state

        assert _icon_state(status) == state

    def test_colour_icons_are_not_masks(self, qapp, monkeypatch):
        import hsync_desktop.system_tray as tray_mod

        icon = tray_mod._make_icon("connected", mask=False)
        assert not icon.isNull()
        assert not icon.isMask()

    def test_macos_icons_are_template_masks(self, qapp):
        import hsync_desktop.system_tray as tray_mod

        for state in tray_mod._ICON_STATES:
            icon = tray_mod._make_icon(state, mask=True)
            assert icon.isMask(), state

    def test_idle_icon_is_grey_and_error_icon_carries_the_error_colour(self, qapp):
        import hsync_desktop.system_tray as tray_mod

        size = 64
        idle = tray_mod._colour_pixmap("idle", size).toImage()
        centre = idle.pixelColor(size // 8, size // 2)
        assert centre.alpha() > 0
        assert centre.red() == centre.green() == centre.blue()

        error = tray_mod._colour_pixmap("error", size).toImage()
        badge = error.pixelColor(size * 3 // 4, size * 3 // 4)
        assert badge.name().upper() == tray_mod.COLOR_DISCONNECTED.name().upper()

    def test_initial_tooltip_is_translated(self, tray):
        assert tr("status.stopped") in tray.toolTip()


class TestTrayReachability:
    """A shown icon is reachable only when a tray host can display it."""

    def test_a_shown_icon_with_a_host_is_reachable(self, tray):
        tray.show()
        assert tray_is_reachable(tray) is True

    def test_a_shown_icon_without_a_host_is_not(self, tray, monkeypatch):
        # GNOME on Wayland without the AppIndicator extension.
        from PySide6.QtWidgets import QSystemTrayIcon

        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
        tray.show()

        assert tray.isVisible() is True
        assert tray_is_reachable(tray) is False

    def test_a_hidden_icon_or_no_icon_is_not(self, tray):
        tray.hide()
        assert tray_is_reachable(tray) is False
        assert tray_is_reachable(None) is False
