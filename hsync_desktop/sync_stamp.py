# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""When the last sync was, and whether it worked.

One value for every surface that reports it — the status bar, the details card
and the tray tooltip — so the three can never disagree about the same claim.

Two facts, never one: the moment of the last **successful** cycle and the moment
and outcome of the last **attempt**. A failed run must not move the success
stamp, or the interface would date a sync that never happened. The attempt
carries the engine's own counters (transfers that gave up, conflicts left), so
the warning the user sees names what is actually wrong instead of a bare "not
clean".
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
_KEY_ATTEMPT_CONFLICTS = "sync/last_sync_attempt_conflicts"
_KEY_CHECK = "sync/last_check"


@dataclass
class SyncStamp:
    """The cycle history the interface reports, as epoch seconds (0 = never)."""

    last_success_at: float = 0.0
    last_attempt_at: float = 0.0
    last_attempt_failed_count: int = 0
    last_attempt_conflicts: int = 0
    last_check_at: float = 0.0

    def record_success(
        self, when: float | None = None, *, conflicts: int = 0, failed: int = 0
    ) -> None:
        """A cycle completed; ``conflicts``/``failed`` are its engine counters.

        The success stamp moves unconditionally: the cycle ran to the end, and
        whatever it left behind is the attempt's warning, not a missing sync.
        """
        moment = time() if when is None else when
        self.last_success_at = moment
        self.last_attempt_at = moment
        self.last_attempt_failed_count = max(failed, 0)
        self.last_attempt_conflicts = max(conflicts, 0)

    def record_failure(
        self, when: float | None = None, *, conflicts: int = 0, failed: int = 1
    ) -> None:
        """A cycle or the run failed: the success stamp keeps its own moment."""
        self.last_attempt_at = time() if when is None else when
        self.last_attempt_failed_count = max(failed, 1)
        self.last_attempt_conflicts = max(conflicts, 0)

    @property
    def last_attempt_failed(self) -> bool:
        """True when the newest attempt had transfers that gave up."""
        return self.last_attempt_failed_count > 0

    @property
    def warning(self) -> bool:
        """True when the newest attempt left something to look at."""
        return self.last_attempt_failed_count > 0 or self.last_attempt_conflicts > 0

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
        return tr("time.minutes_ago", int(delta // _SECONDS_PER_MINUTE))
    if delta < _SECONDS_PER_DAY:
        return tr("time.hours_ago", int(delta // _SECONDS_PER_HOUR))
    if delta < _RELATIVE_LIMIT_SECONDS:
        return tr("time.days_ago", int(delta // _SECONDS_PER_DAY))
    return format_absolute(epoch)


def format_absolute(epoch: float) -> str:
    """Locale date and time of *epoch* (the form the tooltips use)."""
    if epoch <= 0:
        return ""
    moment = QDateTime.fromSecsSinceEpoch(int(epoch))
    return QLocale().toString(moment, QLocale.FormatType.ShortFormat)


def last_attempt_warning(stamp: SyncStamp) -> str:
    """The tooltip sentence naming the last attempt's failed transfers and conflicts."""
    return tr("tip.last_sync_warn").format(
        failed=tr("problems.failures", stamp.last_attempt_failed_count),
        conflicts=tr("sync.conflicts_count", stamp.last_attempt_conflicts),
    )


def to_display(stamp: SyncStamp, now: float | None = None) -> tuple[str, str]:
    """``(bar text, tooltip)`` for *stamp*; both empty when nothing is known.

    The bar keeps the claim short and relative; the tooltip carries the absolute
    moment, which is the form a user compares against a clock, followed by the
    attempt's counters. A failed attempt newer than the last success is named,
    because "last sync 3 min ago" would otherwise read as a sync that just
    succeeded; conflicts that failed nothing mark the bar with a warning glyph,
    the only one of the two facts a tooltip cannot carry on its own.
    """
    if not stamp.known:
        return "", ""
    if stamp.last_success_at <= 0:
        # Nothing ever synced: the bar says so, but a failed attempt is still a
        # fact, and the tooltip is the only place it can be named.
        never = tr("status.sync_never")
        if not stamp.warning:
            return never, never
        return never, last_attempt_warning(stamp)
    relative = format_relative(stamp.last_success_at, now)
    absolute = format_absolute(stamp.last_success_at)
    verdict = last_attempt_warning(stamp) if stamp.warning else tr("tip.last_sync_ok")
    tooltip = f"{tr('tip.last_sync_absolute').replace('{time}', absolute)} · {verdict}"
    if stamp.last_attempt_failed and stamp.last_attempt_at >= stamp.last_success_at:
        return tr("status.last_sync_failed").replace("{when}", relative), tooltip
    bar = tr("status.last_sync").replace("{when}", relative)
    if stamp.last_attempt_conflicts:
        bar = f"{bar} ⚠"
    return bar, tooltip


def save_stamp(stamp: SyncStamp, share: str) -> None:
    """Persist *stamp* for *share*, so the claim survives a restart."""
    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    settings.setValue(_KEY_SHARE, share)
    settings.setValue(_KEY, stamp.last_success_at)
    settings.setValue(_KEY_ATTEMPT, stamp.last_attempt_at)
    settings.setValue(_KEY_ATTEMPT_FAILED, stamp.last_attempt_failed_count)
    settings.setValue(_KEY_ATTEMPT_CONFLICTS, stamp.last_attempt_conflicts)
    settings.setValue(_KEY_CHECK, stamp.last_check_at)


def _stored_float(value: object) -> float:
    """A persisted number as ``float``; a corrupt value reads as "never"."""
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0


def _stored_int(value: object) -> int:
    """A persisted counter as ``int``; a corrupt value reads as zero."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, (float, str)):
        try:
            return int(float(value))
        except ValueError:
            return 0
    return 0


def load_stamp(share: str) -> SyncStamp:
    """Read the stamp recorded for *share* (empty when the share is different)."""
    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    if str(settings.value(_KEY_SHARE, "", str)) != share:
        return SyncStamp()
    return SyncStamp(
        last_success_at=_stored_float(settings.value(_KEY, 0.0)),
        last_attempt_at=_stored_float(settings.value(_KEY_ATTEMPT, 0.0)),
        last_attempt_failed_count=_stored_int(settings.value(_KEY_ATTEMPT_FAILED, 0)),
        last_attempt_conflicts=_stored_int(settings.value(_KEY_ATTEMPT_CONFLICTS, 0)),
        last_check_at=_stored_float(settings.value(_KEY_CHECK, 0.0)),
    )
