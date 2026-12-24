# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Release update check for HSYNC Desktop.

The GUI only *discovers* whether a newer release exists: it never downloads or
executes an artifact. Two reasons:

- every distribution channel already has a safe upgrade path — Snap refreshes
  itself, the Windows installer upgrades in place, and ``.deb``/``.rpm`` belong
  to the system package manager;
- the release assets are not signed, so executing a downloaded file would be
  the only code path in the app that runs code with no shared trust anchor (see
  ADR-0048).

Consequently the check is opt-in, the only URL consulted is the project's own
``releases/latest`` redirect (pinned as :data:`docs_links.LATEST_RELEASE` and
allowlisted by :func:`docs_links.is_allowed_docs_url`), it uses no API token and
no credentials, and every failure is silent so an offline machine never sees a
warning. The lookup itself is shared with ``hsync-server``
(``hsync_common.releases``).

Two moments are persisted separately: ``updates/last_check`` is when an answer —
successful or not — last arrived, while ``updates/last_auto_check`` is when the
**automatic** path last spent its daily slot. A manual click therefore never
postpones the startup check, which is exactly the failure the operator sees
after enabling the option from a manual dialog.
"""

from __future__ import annotations

import time

from hsync_common.releases import fetch_latest_release
from PySide6.QtCore import QSettings

from hsync_desktop.app_settings import app_settings
from hsync_desktop.config import DEFAULT_UPDATE_CHECK
from hsync_desktop.docs_links import LATEST_RELEASE, is_allowed_docs_url

__all__ = [
    "CHECK_INTERVAL_SECONDS",
    "TIMEOUT_SECONDS",
    "cached_latest_version",
    "check_now",
    "dismissed_version",
    "fetch_latest_version",
    "is_dismissed",
    "is_enabled",
    "last_auto_attempt_epoch",
    "last_check_epoch",
    "record_check",
    "set_dismissed_version",
    "set_enabled",
    "should_check",
]

#: Request budget: the check must never delay the UI.
TIMEOUT_SECONDS = 5.0
#: At most one request per day, per installation.
CHECK_INTERVAL_SECONDS = 24 * 60 * 60

_KEY_ENABLED = "updates/check_enabled"
_KEY_LAST_CHECK = "updates/last_check"
_KEY_LAST_AUTO_ATTEMPT = "updates/last_auto_check"
_KEY_LATEST = "updates/latest_version"
_KEY_DISMISSED = "updates/dismissed_version"


def fetch_latest_version(timeout: float = TIMEOUT_SECONDS) -> str | None:
    """Return the newest published version (``1.2.3``), or None.

    Blocking: callers must run it off the UI thread (``engine/async_probe.py``).
    Returns None on any failure — offline, timeout, proxy error, no release, or
    a redirect that does not end on a release tag page — so the caller can stay
    silent instead of reporting a spurious error.
    """
    if not is_allowed_docs_url(LATEST_RELEASE):  # invariant: pinned target
        return None
    return fetch_latest_release(LATEST_RELEASE, timeout)


# ─── Persisted state ────────────────────────────────────────────────────────


def _settings() -> QSettings:
    """Return the QSettings used for the update state (patchable in tests)."""
    return app_settings()


def is_enabled() -> bool:
    """True when the operator opted into the automatic startup check."""
    return bool(_settings().value(_KEY_ENABLED, DEFAULT_UPDATE_CHECK, bool))


def set_enabled(enabled: bool) -> None:
    """Persist the opt-in flag for the automatic startup check."""
    settings = _settings()
    settings.setValue(_KEY_ENABLED, bool(enabled))
    settings.sync()


def _stored_epoch(key: str) -> int | None:
    """Return the Unix time stored under *key*, or None when absent/unusable."""
    raw = _settings().value(key, "")
    try:
        value = int(str(raw))
    except (TypeError, ValueError):
        return None
    return value or None


def last_check_epoch() -> int | None:
    """Return when the last check answered (Unix time), or None."""
    return _stored_epoch(_KEY_LAST_CHECK)


def last_auto_attempt_epoch() -> int | None:
    """Return when the automatic path last spent its interval, or None."""
    return _stored_epoch(_KEY_LAST_AUTO_ATTEMPT)


def cached_latest_version() -> str | None:
    """Return the version discovered by the last successful check, or None."""
    raw = _settings().value(_KEY_LATEST, "")
    version = str(raw).strip()
    return version or None


def record_check(latest: str | None, now: float | None = None, *, automatic: bool = False) -> None:
    """Store the outcome of a check, and spend the interval when *automatic*.

    The timestamp is recorded even when the request failed, so an offline
    machine retries tomorrow instead of on every launch. Only the automatic path
    writes the scheduling timestamp: a manual click is the operator's own answer
    and must not silence the startup check for the next day.
    """
    settings = _settings()
    timestamp = int(time.time() if now is None else now)
    settings.setValue(_KEY_LAST_CHECK, timestamp)
    settings.setValue(_KEY_LATEST, latest or "")
    if automatic:
        settings.setValue(_KEY_LAST_AUTO_ATTEMPT, timestamp)
    settings.sync()


def should_check(now: float | None = None) -> bool:
    """True when the opt-in automatic check is due.

    Only the automatic path spends the interval, so a manual check never
    postpones it. The interval also guards against a clock that jumped far into
    the past: in that case the check runs instead of waiting for the timestamp
    to catch up.
    """
    if not is_enabled():
        return False
    last = last_auto_attempt_epoch()
    if last is None:
        return True
    elapsed = int(time.time() if now is None else now) - last
    return elapsed >= CHECK_INTERVAL_SECONDS or elapsed < -CHECK_INTERVAL_SECONDS


def dismissed_version() -> str | None:
    """Return the release the operator asked not to be reminded about."""
    raw = _settings().value(_KEY_DISMISSED, "")
    version = str(raw).strip()
    return version or None


def set_dismissed_version(version: str) -> None:
    """Remember (or clear, with an empty string) a dismissed release."""
    settings = _settings()
    settings.setValue(_KEY_DISMISSED, version)
    settings.sync()


def is_dismissed(version: str) -> bool:
    """True when *version* is the release the operator dismissed."""
    return bool(version) and dismissed_version() == version


def check_now(timeout: float = TIMEOUT_SECONDS, now: float | None = None) -> str | None:
    """Look the newest release up, record the answer, and return its version.

    A one-off (manual) lookup: it records the answer but spends no automatic
    slot, so calling it can never postpone the startup check.
    """
    latest = fetch_latest_version(timeout)
    record_check(latest, now)
    return latest
