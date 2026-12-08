# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Coalesce a burst of sync activity into a single notification.

A running sync emits one ``file_transferred`` event per file, so a first copy of
a large folder would raise thousands of system notifications. This module owns
the *policy* as a pure state machine (no Qt, no clock of its own);
``hsync_desktop/notifications.py::NotificationManager`` owns the timer and the
emission.

The engine also reports the same work again as per-cycle counters (``downloaded``,
``deleted``, ``renamed``). A deletion or a rename moves no bytes and raises no
``file_transferred`` event, so those arrive **only** as counters — and an event the
front-end missed is still work that happened. The batch therefore keeps two totals:
the files the event stream named (for the single-file wording) and the work only the
counters could account for.
"""

from __future__ import annotations

# A burst is over after this much silence: the trailing window that separates
# "a file arrived" from "a thousand files arrived".
SYNC_NOTIFY_QUIET_S = 3.0
# A continuous stream (a first copy of a large share) must still report while it
# runs, so a batch never stays open longer than this.
SYNC_NOTIFY_MAX_HOLD_S = 20.0
# Two sync notifications closer than this would carry the same news: a slow
# trickle (a file every few seconds) merges into one summary instead.
SYNC_NOTIFY_MIN_INTERVAL_S = 60.0
# Names kept for the single-file wording; a larger batch only needs its count.
_MAX_NAMES = 5


class SyncNotificationBatch:
    """Sync activity awaiting one notification."""

    def __init__(self) -> None:
        self._names: dict[str, None] = {}
        self._named = 0
        self._unnamed = 0
        self._opened_at: float | None = None
        self._last_event_at: float | None = None

    # ── Accumulation ─────────────────────────────────────────────────────

    def add_download(self, name: str, now: float) -> None:
        """Record one completed download the event stream reported."""
        self._touch(now)
        self._named += 1
        if name and len(self._names) < _MAX_NAMES:
            self._names[name] = None

    def add_unnamed(self, count: int, now: float) -> bool:
        """Record files no per-file event accounted for; ``True`` when it did.

        Deletions and renames are the normal case (they move no bytes), and a
        download whose event the front-end missed is another: both are still work
        that happened, so they join the count without a name.
        """
        if count <= 0:
            return False
        self._touch(now)
        self._unnamed += count
        return True

    def _touch(self, now: float) -> None:
        if self._opened_at is None:
            self._opened_at = now
        self._last_event_at = now

    # ── Reading ──────────────────────────────────────────────────────────

    @property
    def empty(self) -> bool:
        return not (self._named or self._unnamed)

    @property
    def total(self) -> int:
        """Files the batch accounts for."""
        return self._named + self._unnamed

    @property
    def lone_download(self) -> str | None:
        """The name of the only file, when the batch is a single download."""
        if self.total != 1 or self._named != 1 or self._unnamed or not self._names:
            return None
        return next(iter(self._names))

    def due_at(self, now: float) -> float | None:
        """Moment the batch must be flushed, or ``None`` while it is empty."""
        if self._opened_at is None or self._last_event_at is None:
            return None
        quiet = self._last_event_at + SYNC_NOTIFY_QUIET_S
        hold = self._opened_at + SYNC_NOTIFY_MAX_HOLD_S
        return max(min(quiet, hold), now)

    def clear(self) -> None:
        self._names.clear()
        self._named = 0
        self._unnamed = 0
        self._opened_at = None
        self._last_event_at = None
