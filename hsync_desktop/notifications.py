# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
System notification manager for HSYNC Desktop.

Uses QSystemTrayIcon.showMessage on Windows and macOS (balloon tips,
notification centre). On Linux and the BSDs the XDG desktop portal comes first
(``hsync_desktop/portal_notifications.py``): a tray host is optional there, and
the tray balloon is only the fallback when the portal is missing.

Policy:
- One notification per *burst* of sync activity, never one per file.
- Notify on errors.
- Do NOT notify when the user explicitly stops the process.
- While the main window is in the foreground every system notification is
  suppressed: errors and warnings are surfaced by the in-app toast, and routine
  events are already visible in the app UI.
- The tray menu can silence every notification for a while (the pattern every
  sync client offers), because the master switch lives in Settings.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from time import monotonic

from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtWidgets import QSystemTrayIcon

from hsync_desktop.config import NOTIFICATION_CATEGORIES
from hsync_desktop.i18n import tr
from hsync_desktop.notification_batch import (
    SYNC_NOTIFY_MIN_INTERVAL_S,
    SyncNotificationBatch,
)
from hsync_desktop.portal_notifications import PortalNotifier
from hsync_desktop.system_tray import tray_is_reachable


class NotificationManager:
    """Emits desktop push notifications via the system tray icon."""

    def __init__(
        self,
        tray_icon: QSystemTrayIcon,
        is_foreground: Callable[[], bool] | None = None,
        now: Callable[[], float] = monotonic,
        portal: PortalNotifier | None = None,
    ) -> None:
        self._tray = tray_icon
        # Preferred over the tray balloon where the platform offers it.
        self._portal = portal
        # ``True`` while the main window is focused: routine events are then
        # already on screen, so their system notification is skipped.
        self._is_foreground = is_foreground or (lambda: False)
        self._now = now
        self._enabled = True
        self._categories: frozenset[str] = frozenset(NOTIFICATION_CATEGORIES)
        self.user_stopped = False  # set True when user clicks Stop
        # Sync activity awaiting its one notification (``flush``) and the moment
        # the previous one went out: together they pace the summaries.
        self._batch = SyncNotificationBatch()
        self._last_sync_notification_at: float | None = None
        # Cumulative downloads: what the per-file events named, and what the
        # engine's cycles reported. Their difference is the work no event
        # accounted for, so a cycle closing after a mid-burst flush cannot count
        # the same files twice.
        self._events_downloads = 0
        self._reported_downloads = 0
        self._paused_until = 0.0
        self._flush_timer: QTimer | None = None

    # ── Public API ───────────────────────────────────────────────────────

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value
        if not value:
            # A batch that was never announced must not surface later as stale
            # news once notifications are back on.
            self._batch.clear()

    @property
    def categories(self) -> frozenset[str]:
        return self._categories

    @categories.setter
    def categories(self, value: Iterable[str]) -> None:
        self._categories = frozenset(value)
        if "sync" not in self._categories:
            self._batch.clear()

    @property
    def paused(self) -> bool:
        """True while the tray's notification pause is in effect."""
        return self._now() < self._paused_until

    def notify(
        self,
        title: str,
        message: str,
        icon: QSystemTrayIcon.MessageIcon = QSystemTrayIcon.MessageIcon.Information,
        duration_ms: int = 5000,
        category: str = "sync",
    ) -> None:
        """Show a desktop notification if enabled.

        Suppressed while the main window is in the foreground: the event is
        surfaced in-app instead (the window shows a toast for errors/warnings,
        and routine events are part of the UI). Suppressed as well while the
        tray pause is in effect, errors included: a pause is the user asking for
        silence, and the badge plus the log panel keep the fact on record.
        """
        if not self._enabled or self.paused:
            return
        if category not in self._categories:
            return
        if self._is_foreground():
            return
        if self._portal is not None and self._portal.show(title, message, icon):
            return
        if tray_is_reachable(self._tray):
            self._tray.showMessage(title, message, icon, duration_ms)

    # ── Convenience helpers ──────────────────────────────────────────────

    def info(self, title: str, message: str, category: str = "sync") -> None:
        self.notify(title, message, QSystemTrayIcon.MessageIcon.Information, category=category)

    def warning(self, title: str, message: str, category: str = "connection") -> None:
        self.notify(title, message, QSystemTrayIcon.MessageIcon.Warning, category=category)

    def error(self, title: str, message: str, category: str = "errors") -> None:
        """Notify an error (unless the user just stopped the process)."""
        if self.user_stopped:
            return
        self.notify(
            title,
            message,
            QSystemTrayIcon.MessageIcon.Critical,
            8000,
            category=category,
        )

    # ── Notification pause (tray menu) ───────────────────────────────────

    def pause_for(self, seconds: float) -> None:
        """Silence every system notification for *seconds*.

        Activity during the pause is dropped rather than deferred: a "12 changes
        synced" told half an hour late is noise. In-app toasts and banners are
        unaffected, so a real error still shows on screen and in the badge.
        """
        self._paused_until = self._now() + max(float(seconds), 0.0)
        self._batch.clear()

    def resume(self) -> None:
        """End a notification pause immediately."""
        self._paused_until = 0.0

    # ── Sync activity (buffered) ─────────────────────────────────────────

    def file_downloaded(self, filename: str) -> None:
        """Buffer a completed download; its burst is announced once."""
        if self.paused:
            return
        self._events_downloads += 1
        self._batch.add_download(filename, self._now())
        self._arm_flush()

    def cycle_finished(self, counters: Mapping[str, int] | None) -> None:
        """Buffer a finished cycle's counters.

        A cycle that moved nothing says nothing: the periodic resync runs whether
        or not anything changed, so announcing it every interval is a heartbeat
        nobody asked for. Only the *deficit* between the cumulative reported
        downloads and the events seen joins the batch, so a cycle closing after a
        mid-stream flush cannot count the same files twice. Uploads stay out: they
        are the user's own local work, already visible in the window.
        """
        if self.paused:
            return
        payload = counters or {}
        downloaded = max(int(payload.get("downloaded", 0) or 0), 0)
        other = max(int(payload.get("deleted", 0) or 0), 0) + max(
            int(payload.get("renamed", 0) or 0), 0
        )
        if not downloaded and not other:
            return
        self._reported_downloads += downloaded
        unnamed = max(self._reported_downloads - self._events_downloads, 0) + other
        if self._batch.add_unnamed(unnamed, self._now()):
            self._arm_flush()

    def flush(self) -> None:
        """Announce the buffered activity as a single notification.

        One downloaded file is named — that is the whole news — while a larger
        batch is only counted: the per-file detail already lives in the window,
        the file panel and the log panel.
        """
        batch = self._batch
        if batch.empty or self.paused:
            batch.clear()
            return
        now = self._now()
        if self._last_sync_notification_at is not None:
            if now - self._last_sync_notification_at < SYNC_NOTIFY_MIN_INTERVAL_S:
                # Too soon: keep accumulating instead of stacking a second
                # summary on the first.
                self._arm_flush()
                return
        name = batch.lone_download
        if name is not None:
            self.download_complete(name)
        else:
            message = tr("notif.sync_summary", batch.total)
            self.info(tr("notif.sync_complete"), message)
        self._last_sync_notification_at = now
        batch.clear()

    def _arm_flush(self) -> None:
        """(Re)start the one-shot wake-up at the batch's next due moment."""
        due = self._batch.due_at(self._now())
        if due is None:
            return
        if self._last_sync_notification_at is not None:
            due = max(due, self._last_sync_notification_at + SYNC_NOTIFY_MIN_INTERVAL_S)
        timer = self._timer()
        if timer is not None:
            timer.start(max(int((due - self._now()) * 1000), 0))

    def _timer(self) -> QTimer | None:
        """The flush timer, created on first use.

        Without a running application (unit tests) nothing would fire it, and
        the caller drives ``flush`` itself.
        """
        if self._flush_timer is None:
            if QCoreApplication.instance() is None:
                return None
            self._flush_timer = QTimer()
            self._flush_timer.setSingleShot(True)
            self._flush_timer.timeout.connect(self.flush)
        return self._flush_timer

    def download_complete(self, filename: str) -> None:
        """Notify a single downloaded file by name (a batch of exactly one)."""
        msg = tr("notif.download_complete").replace("{filename}", filename)
        self.info(tr("notif.sync_complete"), msg)

    def peer_joined(self, connected: int, total: int) -> None:
        msg = tr("notif.peer_update_msg", total).replace("{connected}", str(connected))
        self.info(tr("notif.peer_update"), msg, category="peers")

    def became_master(self) -> None:
        self.info(tr("notif.master_elected"), tr("notif.master_elected_msg"), category="peers")
