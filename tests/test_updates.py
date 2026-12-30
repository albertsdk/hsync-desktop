# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Release update check: pinned lookup and persisted state."""

from __future__ import annotations

import pytest
from hsync_common import releases
from PySide6.QtCore import QSettings

from hsync_desktop import updates

RELEASE_URL = "https://github.com/albertsdk/hsync-desktop/releases/tag/v1.0.12"


class _Response:
    """Minimal urlopen() stand-in exposing the final URL of the redirect."""

    def __init__(self, url: str) -> None:
        self._url = url

    def geturl(self) -> str:
        return self._url

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """Redirect the persisted update state to a throwaway INI file."""
    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(updates, "_settings", lambda: store)
    return store


def test_the_lookup_target_is_pinned_to_the_project_releases(monkeypatch):
    """The request URL is a fixed constant, never built from remote data."""
    seen: list[str] = []

    def fake_urlopen(request, *_a, **_k):
        seen.append(request.full_url)
        return _Response(RELEASE_URL)

    monkeypatch.setattr(releases, "urlopen", fake_urlopen)
    updates.fetch_latest_version()
    assert seen == ["https://github.com/albertsdk/hsync-desktop/releases/latest"]


def test_automatic_checks_are_opt_in_by_default(settings):
    assert updates.is_enabled() is False
    assert updates.should_check() is False


def test_should_check_respects_the_interval_and_the_opt_in(settings, monkeypatch):
    monkeypatch.setattr(updates.time, "time", lambda: 1_000_000)
    updates.set_enabled(True)
    assert updates.should_check() is True  # never checked before

    updates.record_check("1.0.12", automatic=True)
    assert updates.should_check() is False  # just checked
    assert updates.should_check(now=1_000_000 + updates.CHECK_INTERVAL_SECONDS) is True
    # A clock that jumped far into the past must not postpone the check.
    assert updates.should_check(now=1_000_000 - 2 * updates.CHECK_INTERVAL_SECONDS) is True


def test_a_manual_check_does_not_postpone_the_automatic_one(settings, monkeypatch):
    """Help → Check for Updates must not spend the startup check's slot.

    Both paths record the answer, but only the automatic one schedules the next
    attempt: otherwise enabling the option from a manual dialog would leave the
    startup check silent for a whole day, which reads as "it does not work".
    """
    monkeypatch.setattr(updates.time, "time", lambda: 1_000_000)
    updates.set_enabled(True)

    updates.record_check("1.0.12")  # a manual click
    assert updates.last_auto_attempt_epoch() is None
    assert updates.should_check() is True

    updates.record_check("1.0.12", automatic=True)  # the startup path
    assert updates.last_auto_attempt_epoch() == 1_000_000
    assert updates.should_check() is False


def test_record_check_keeps_the_version_and_the_attempt_time(settings):
    updates.record_check("1.0.12", now=42)
    assert updates.cached_latest_version() == "1.0.12"
    assert updates._stored_epoch(updates._KEY_LAST_CHECK) == 42

    # A failed attempt keeps the timestamp but clears the discovered version.
    updates.record_check(None, now=84)
    assert updates.cached_latest_version() is None
    assert updates._stored_epoch(updates._KEY_LAST_CHECK) == 84


def test_check_now_records_the_attempt_when_offline(settings, monkeypatch):
    monkeypatch.setattr(updates, "fetch_latest_version", lambda *_a, **_k: None)
    monkeypatch.setattr(updates.time, "time", lambda: 7)
    assert updates.check_now() is None
    assert updates._stored_epoch(updates._KEY_LAST_CHECK) == 7
    assert updates.cached_latest_version() is None


def test_dismissed_version_is_per_release(settings):
    assert updates.is_dismissed("1.0.12") is False
    updates.set_dismissed_version("1.0.12")
    assert updates.is_dismissed("1.0.12") is True
    assert updates.is_dismissed("1.0.13") is False
    assert updates.is_dismissed("") is False


def test_the_check_only_consults_the_stable_latest_release():
    """Prereleases are excluded structurally, not by a filter to maintain.

    The probe reads the repository's ``releases/latest`` redirect, which GitHub
    resolves to the newest **non-prerelease** only: the release workflow marks a
    tag containing ``-`` as a prerelease and never as ``latest``. No alpha/beta
    can therefore reach the dialog, whatever the local version is.
    """
    from hsync_desktop import docs_links

    assert docs_links.LATEST_RELEASE.endswith("/releases/latest")
    # ``/releases/latest`` is the one GitHub endpoint that already excludes
    # prereleases; asking ``/releases`` (the index) would mix them in.
    assert "/releases/tag/" not in docs_links.LATEST_RELEASE
