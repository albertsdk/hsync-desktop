# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""When the last sync was, and whether it worked.

One value for every surface that reports it — the status bar, the details card
and the tray tooltip — so the three can never disagree about the same claim.

Two facts, never one: the moment of the last **successful** cycle and the moment
and outcome of the last **attempt**. A failed run must not move the success
stamp, or the interface would date a sync that never happened.
"""

from __future__ import annotations

from dataclasses import dataclass
from time import time

from PySide6.QtCore import QDateTime, QLocale, QSettings

from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG
from hsync_desktop.i18n import tr

_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 3600
_SECONDS_PER_DAY = 86400
# Beyond a week a relative wording stops helping ("9 days ago" beats a date for
# nobody), so the absolute form takes over.
_RELATIVE_LIMIT_SECONDS = 7 * _SECONDS_PER_DAY

# One share carries the stamp: switching shares must not carry another folder's
# claim into the new one.
_KEY = "sync/last_sync"
_KEY_SHARE = "sync/last_sync_share"
_KEY_ATTEMPT = "sync/last_sync_attempt"
_KEY_ATTEMPT_FAILED = "sync/last_sync_attempt_failed"
_KEY_CHECK = "sync/last_check"


@dataclass
class SyncStamp:
    """The cycle history the interface reports, as epoch seconds (0 = never)."""

    last_success_at: float = 0.0
    last_attempt_at: float = 0.0
    last_attempt_failed: bool = False
    last_check_at: float = 0.0

    def record_success(self, when: float | None = None) -> None:
        """A cycle completed without a failed transfer."""
        moment = time() if when is None else when
        self.last_success_at = moment
        self.last_attempt_at = moment
        self.last_attempt_failed = False

    def record_failure(self, when: float | None = None) -> None:
        """A cycle or the run failed: the success stamp keeps its own moment."""
        self.last_attempt_at = time() if when is None else when
        self.last_attempt_failed = True

    @property
    def known(self) -> bool:
        """True once there is anything to report."""
        return self.last_success_at > 0 or self.last_attempt_at > 0


def format_relative(epoch: float, now: float | None = None) -> str:
    """Human wording for how long ago *epoch* was ("3 min ago")."""
    if epoch <= 0:
        return ""
    reference = time() if now is None else now
    delta = max(0.0, reference - epoch)
    if delta < _SECONDS_PER_MINUTE:
        return tr("time.just_now")
    if delta < _SECONDS_PER_HOUR:
        return tr("time.minutes_ago").replace("{count}", str(int(delta // _SECONDS_PER_MINUTE)))
    if delta < _SECONDS_PER_DAY:
        return tr("time.hours_ago").replace("{count}", str(int(delta // _SECONDS_PER_HOUR)))
    if delta < _RELATIVE_LIMIT_SECONDS:
        return tr("time.days_ago").replace("{count}", str(int(delta // _SECONDS_PER_DAY)))
    return format_absolute(epoch)


def format_absolute(epoch: float) -> str:
    """Locale date and time of *epoch* (the form the tooltips use)."""
    if epoch <= 0:
        return ""
    moment = QDateTime.fromSecsSinceEpoch(int(epoch))
    return QLocale().toString(moment, QLocale.FormatType.ShortFormat)


def to_display(stamp: SyncStamp, now: float | None = None) -> tuple[str, str]:
    """``(bar text, tooltip)`` for *stamp*; both empty when nothing is known.

    The bar keeps the claim short and relative; the tooltip carries the absolute
    moment, which is the form a user compares against a clock. A failed attempt
    newer than the last success is named, because "last sync 3 min ago" would
    otherwise read as a sync that just succeeded.
    """
    if not stamp.known:
        return "", ""
    if stamp.last_success_at <= 0:
        return tr("status.sync_never"), tr("status.sync_never")
    relative = format_relative(stamp.last_success_at, now)
    absolute = format_absolute(stamp.last_success_at)
    tooltip = tr("tip.last_sync_absolute").replace("{time}", absolute)
    if stamp.last_attempt_failed and stamp.last_attempt_at >= stamp.last_success_at:
        return tr("status.last_sync_failed").replace("{when}", relative), tooltip
    return tr("status.last_sync").replace("{when}", relative), tooltip


def save_stamp(stamp: SyncStamp, share: str) -> None:
    """Persist *stamp* for *share*, so the claim survives a restart."""
    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    settings.setValue(_KEY_SHARE, share)
    settings.setValue(_KEY, stamp.last_success_at)
    settings.setValue(_KEY_ATTEMPT, stamp.last_attempt_at)
    settings.setValue(_KEY_ATTEMPT_FAILED, stamp.last_attempt_failed)
    settings.setValue(_KEY_CHECK, stamp.last_check_at)


def load_stamp(share: str) -> SyncStamp:
    """Read the stamp recorded for *share* (empty when the share is different)."""
    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    if str(settings.value(_KEY_SHARE, "", str)) != share:
        return SyncStamp()
    return SyncStamp(
        last_success_at=float(settings.value(_KEY, 0.0, float) or 0.0),
        last_attempt_at=float(settings.value(_KEY_ATTEMPT, 0.0, float) or 0.0),
        last_attempt_failed=bool(settings.value(_KEY_ATTEMPT_FAILED, False, bool)),
        last_check_at=float(settings.value(_KEY_CHECK, 0.0, float) or 0.0),
    )
