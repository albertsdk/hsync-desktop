# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.notifications module."""

from unittest.mock import MagicMock

from PySide6.QtWidgets import QSystemTrayIcon


class TestNotificationManager:
    """Test NotificationManager class."""

    def test_init_defaults(self):
        """Test initialization with default values."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)

        assert manager.enabled is True
        assert manager.user_stopped is False

    def test_enabled_property(self):
        """Test enabled property getter and setter."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)

        # Test getter
        assert manager.enabled is True

        # Test setter
        manager.enabled = False
        assert manager.enabled is False

    def test_notify_disabled(self):
        """Test that notify does nothing when disabled."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)
        manager.enabled = False

        manager.notify("Test", "Message")

        # showMessage should not be called when disabled
        tray_icon.showMessage.assert_not_called()

    def test_notify_not_visible(self):
        """Test that notify does nothing when tray is not visible."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = False

        manager = NotificationManager(tray_icon)

        manager.notify("Test", "Message")

        # showMessage should not be called when not visible
        tray_icon.showMessage.assert_not_called()

    def test_notify_enabled_and_visible(self):
        """Test that notify works when enabled and visible."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)

        manager.notify("Test Title", "Test Message")

        tray_icon.showMessage.assert_called_once()
        call_args = tray_icon.showMessage.call_args
        assert call_args[0][0] == "Test Title"
        assert call_args[0][1] == "Test Message"

    def test_info_helper(self):
        """Test info() helper method."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)

        manager.info("Title", "Message")

        tray_icon.showMessage.assert_called_once()

    def test_warning_helper(self):
        """Test warning() helper method."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)

        manager.warning("Title", "Message")

        tray_icon.showMessage.assert_called_once()

    def test_error_helper_skips_when_user_stopped(self):
        """Test error() skips notification when user stopped."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)
        manager.user_stopped = True

        manager.error("Title", "Message")

        tray_icon.showMessage.assert_not_called()

    def test_error_helper_shows_when_not_user_stopped(self):
        """Test error() shows notification when not user stopped."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)
        manager.user_stopped = False

        manager.error("Title", "Message")

        tray_icon.showMessage.assert_called_once()

    def test_download_complete_helper(self):
        """Test download_complete() helper method."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)

        manager.download_complete("test.txt")

        # Should call info which calls notify
        tray_icon.showMessage.assert_called_once()

    def test_peer_joined_helper(self):
        """Test peer_joined() helper method."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)

        manager.peer_joined(3, 5)

        tray_icon.showMessage.assert_called_once()

    def test_became_master_helper(self):
        """Test became_master() helper method."""
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True

        manager = NotificationManager(tray_icon)

        manager.became_master()

        tray_icon.showMessage.assert_called_once()


class TestForegroundSuppression:
    """Every system notification is suppressed while the window is in the
    foreground: errors and warnings are surfaced by the in-app toast instead."""

    @staticmethod
    def _manager(foreground: bool):
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True
        return NotificationManager(tray_icon, is_foreground=lambda: foreground), tray_icon

    def test_info_suppressed_when_foreground(self):
        manager, tray_icon = self._manager(True)

        manager.info("Title", "Message")

        tray_icon.showMessage.assert_not_called()

    def test_info_shown_when_background(self):
        manager, tray_icon = self._manager(False)

        manager.info("Title", "Message")

        tray_icon.showMessage.assert_called_once()

    def test_warning_suppressed_when_foreground(self):
        manager, tray_icon = self._manager(True)

        manager.warning("Title", "Message")

        tray_icon.showMessage.assert_not_called()

    def test_error_suppressed_when_foreground(self):
        manager, tray_icon = self._manager(True)

        manager.error("Title", "Message")

        tray_icon.showMessage.assert_not_called()

    def test_error_shown_when_background(self):
        manager, tray_icon = self._manager(False)

        manager.error("Title", "Message")

        tray_icon.showMessage.assert_called_once()


class TestNotificationCategories:
    """Per-event categories gate notifications under the master switch."""

    @staticmethod
    def _manager():
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True
        return NotificationManager(tray_icon), tray_icon

    def test_all_categories_enabled_by_default(self):
        from hsync_desktop.config import NOTIFICATION_CATEGORIES

        manager, _tray = self._manager()

        assert manager.categories == frozenset(NOTIFICATION_CATEGORIES)

    def test_disabled_category_suppresses_only_that_type(self):
        manager, tray_icon = self._manager()
        manager.categories = {"errors", "sync"}

        manager.peer_joined(1, 2)
        tray_icon.showMessage.assert_not_called()

        manager.info("Title", "Message")
        tray_icon.showMessage.assert_called_once()

    def test_error_uses_the_errors_category(self):
        manager, tray_icon = self._manager()
        manager.categories = {"sync"}

        manager.error("Title", "Message")

        tray_icon.showMessage.assert_not_called()


class TestSyncBatching:
    """Sync activity is announced once per burst, never once per file.

    The clock is injected so the windows can be crossed without sleeping; the
    Qt timer is only the wake-up call, and these tests drive ``flush`` directly.
    """

    @staticmethod
    def _manager(clock, foreground: bool = False):
        from hsync_desktop.notifications import NotificationManager

        tray_icon = MagicMock(spec=QSystemTrayIcon)
        tray_icon.isVisible.return_value = True
        manager = NotificationManager(
            tray_icon, is_foreground=lambda: foreground, now=lambda: clock[0]
        )
        return manager, tray_icon

    def test_a_lone_download_is_named(self):
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        manager.file_downloaded("report.pdf")
        clock[0] += 3.0
        manager.flush()

        tray_icon.showMessage.assert_called_once()
        assert "report.pdf" in tray_icon.showMessage.call_args[0][1]

    def test_a_burst_becomes_one_counted_notification(self):
        from hsync_desktop.i18n import tr

        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        for index in range(40):
            manager.file_downloaded(f"file{index}.bin")
            clock[0] += 0.01
        manager.flush()

        assert tray_icon.showMessage.call_count == 1
        expected = tr("notif.sync_summary").replace("{count}", "40")
        assert tray_icon.showMessage.call_args[0][1] == expected

    def test_a_cycle_that_moved_nothing_says_nothing(self):
        """The periodic resync runs idle too: that is not news."""
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        manager.cycle_finished({"downloaded": 0, "uploaded": 5, "deleted": 0, "renamed": 0})
        clock[0] += 60.0
        manager.flush()

        tray_icon.showMessage.assert_not_called()

    def test_deletions_and_renames_reach_the_summary(self):
        """They move no bytes, so they arrive only as cycle counters."""
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        manager.cycle_finished({"deleted": 2, "renamed": 1})
        clock[0] += 3.0
        manager.flush()

        assert "3" in tray_icon.showMessage.call_args[0][1]

    def test_a_missed_event_is_still_counted(self):
        """The counters are the engine's own record: a lost event must not hide it."""
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        manager.cycle_finished({"downloaded": 5})
        clock[0] += 3.0
        manager.flush()

        assert "5" in tray_icon.showMessage.call_args[0][1]

    def test_a_cycle_closing_after_a_summary_does_not_count_it_twice(self):
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        for index in range(3):
            manager.file_downloaded(f"file{index}.bin")
        clock[0] += 3.0
        manager.flush()
        assert "3" in tray_icon.showMessage.call_args[0][1]

        # The cycle that produced those same three downloads closes later.
        manager.cycle_finished({"downloaded": 3})
        clock[0] += 61.0
        manager.flush()

        assert tray_icon.showMessage.call_count == 1

    def test_a_second_burst_inside_the_interval_is_held(self):
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        manager.file_downloaded("a.txt")
        clock[0] += 3.0
        manager.flush()
        assert tray_icon.showMessage.call_count == 1

        manager.file_downloaded("b.txt")  # a few seconds later: the same news
        clock[0] += 5.0
        manager.flush()
        assert tray_icon.showMessage.call_count == 1

        clock[0] += 60.0
        manager.flush()
        assert tray_icon.showMessage.call_count == 2

    def test_a_lone_file_after_the_interval_is_named_again(self):
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        manager.file_downloaded("a.txt")
        clock[0] += 3.0
        manager.flush()

        clock[0] += 120.0
        manager.file_downloaded("b.txt")
        clock[0] += 3.0
        manager.flush()

        assert "b.txt" in tray_icon.showMessage.call_args[0][1]

    def test_the_quiet_window_closes_the_batch(self):
        clock = [1000.0]
        manager, _tray = self._manager(clock)

        manager.file_downloaded("a.txt")

        assert manager._batch.due_at(clock[0]) == 1000.0 + 3.0

    def test_a_continuous_stream_stops_at_the_hold_ceiling(self):
        clock = [1000.0]
        manager, _tray = self._manager(clock)

        for _ in range(30):  # one file a second: the quiet edge never arrives
            manager.file_downloaded("a.bin")
            clock[0] += 1.0

        assert manager._batch.due_at(clock[0]) == clock[0]

    def test_a_paused_manager_stays_silent_about_everything(self):
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        manager.pause_for(1800)
        manager.file_downloaded("a.txt")
        clock[0] += 10.0
        manager.flush()
        manager.error("Error", "broken")

        tray_icon.showMessage.assert_not_called()
        assert manager.paused is True

    def test_a_pause_expires_on_its_own(self):
        clock = [1000.0]
        manager, _tray = self._manager(clock)

        manager.pause_for(60)
        assert manager.paused is True

        clock[0] += 61.0
        assert manager.paused is False

        manager.resume()
        assert manager.paused is False

    def test_disabling_notifications_drops_the_pending_batch(self):
        """Stale news must not surface when notifications come back on."""
        clock = [1000.0]
        manager, tray_icon = self._manager(clock)

        manager.file_downloaded("a.txt")
        manager.enabled = False
        manager.enabled = True
        clock[0] += 3.0
        manager.flush()

        tray_icon.showMessage.assert_not_called()
