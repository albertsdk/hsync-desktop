# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Help → Check for Updates: how the release-probe result is rendered."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from PySide6.QtCore import QSettings

from hsync_desktop import docs_links, release_assets, updates
from hsync_desktop.engine.async_probe import ProbeOutcome
from hsync_desktop.i18n import tr
from hsync_desktop.main_window import actions
from tests._helpers import _resolve_dialog

NEWER = "99.0.0"


@pytest.fixture
def update_store(tmp_path, monkeypatch):
    """Redirect the persisted update state to a throwaway INI file."""
    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(updates, "_settings", lambda: store)
    return store


def _outcome(value: str = "", ok: bool = True) -> ProbeOutcome:
    return ProbeOutcome(ok=ok, value=value, reason="" if ok else "unreachable")


class TestManualCheck:
    """The Help-menu path always answers: newer, up to date, or failed."""

    def test_a_newer_release_offers_the_download(self, window, update_store, monkeypatch):
        offered: list[tuple[str, bool]] = []
        monkeypatch.setattr(
            window, "_offer_update", lambda latest, manual: offered.append((latest, manual))
        )
        window._update_manual = True

        window._on_update_checked(_outcome(NEWER))

        assert offered == [(NEWER, True)]

    def test_an_up_to_date_build_reports_the_running_version(
        self, window, update_store, monkeypatch
    ):
        from hsync_desktop import __version__

        shown: list[str] = []
        monkeypatch.setattr(window, "_show_up_to_date", lambda current: shown.append(current))
        window._update_manual = True

        window._on_update_checked(_outcome(__version__))

        assert shown == [__version__]

    def test_a_failure_is_reported_to_the_operator(self, window, update_store, monkeypatch):
        warnings: list[tuple] = []
        monkeypatch.setattr(
            actions.QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args)
        )
        window._update_manual = True

        window._on_update_checked(_outcome(""))

        assert len(warnings) == 1


class TestStartupCheck:
    """The opt-in path stays silent unless a new release is worth reporting."""

    def test_a_failure_is_silent(self, window, update_store, monkeypatch):
        warnings: list[tuple] = []
        monkeypatch.setattr(
            actions.QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args)
        )
        window._update_manual = False

        window._on_update_checked(_outcome(""))

        assert warnings == []

    def test_a_dismissed_release_is_not_reported_again(self, window, update_store, monkeypatch):
        offered: list[tuple[str, bool]] = []
        monkeypatch.setattr(
            window, "_offer_update", lambda latest, manual: offered.append((latest, manual))
        )
        updates.set_dismissed_version(NEWER)
        window._update_manual = False

        window._on_update_checked(_outcome(NEWER))

        assert offered == []
        # The check still runs: only the reminder for that release is suppressed.
        assert updates._stored_epoch(updates._KEY_LAST_CHECK) is not None

    def test_the_startup_check_runs_only_when_opted_in(self, window, update_store, monkeypatch):
        started: list[bool] = []
        monkeypatch.setattr(window, "_start_update_check", lambda manual: started.append(manual))

        window.maybe_check_updates_on_startup()
        assert started == []  # opt-in, off by default

        updates.set_enabled(True)
        window.maybe_check_updates_on_startup()
        assert started == [False]  # automatic, not a manual click

    def test_the_check_is_not_repeated_within_the_interval(self, window, update_store, monkeypatch):
        started: list[bool] = []
        monkeypatch.setattr(window, "_start_update_check", started.append)
        updates.set_enabled(True)
        updates.record_check(None, automatic=True)

        window.maybe_check_updates_on_startup()

        assert started == []

    def test_a_manual_check_leaves_the_startup_schedule_untouched(
        self, window, update_store, monkeypatch
    ):
        """Enabling the option inside a manual dialog must not silence it.

        The manual answer already recorded the release; the startup path must
        still be due, or the option appears broken until the next day.
        """
        monkeypatch.setattr(window, "_offer_update", lambda latest, manual: None)
        updates.set_enabled(True)
        window._update_manual = True

        window._on_update_checked(_outcome(NEWER))

        assert updates.should_check() is True

    def test_an_automatic_check_spends_the_interval(self, window, update_store, monkeypatch):
        monkeypatch.setattr(window, "_offer_update", lambda latest, manual: None)
        updates.set_enabled(True)
        window._update_manual = False

        window._on_update_checked(_outcome(NEWER))

        assert updates.should_check() is False

    def test_the_cached_release_is_reported_without_a_request(
        self, window, update_store, monkeypatch
    ):
        """Inside the interval the reminder still answers, from the last result."""
        offered: list[tuple[str, bool]] = []
        monkeypatch.setattr(
            window, "_offer_update", lambda latest, manual: offered.append((latest, manual))
        )
        monkeypatch.setattr(
            window,
            "_start_update_check",
            lambda manual: pytest.fail("no request inside the interval"),
        )
        updates.set_enabled(True)
        updates.record_check(NEWER, automatic=True)

        window.maybe_check_updates_on_startup()

        assert offered == [(NEWER, False)]

    def test_a_disabled_check_never_offers_the_cached_release(
        self, window, update_store, monkeypatch
    ):
        """Opted out means no reminder either: the cache is not a licence."""
        offered: list[tuple[str, bool]] = []
        monkeypatch.setattr(
            window, "_offer_update", lambda latest, manual: offered.append((latest, manual))
        )
        updates.set_enabled(False)
        updates.record_check(NEWER, automatic=True)

        window.maybe_check_updates_on_startup()

        assert offered == []

    def test_a_cached_release_that_is_already_running_is_not_offered(
        self, window, update_store, monkeypatch
    ):
        from hsync_desktop import __version__

        offered: list[tuple[str, bool]] = []
        monkeypatch.setattr(
            window, "_offer_update", lambda latest, manual: offered.append((latest, manual))
        )
        updates.set_enabled(True)
        updates.record_check(__version__, automatic=True)

        window.maybe_check_updates_on_startup()

        assert offered == []

    def test_a_dismissed_cached_release_is_not_offered_again(
        self, window, update_store, monkeypatch
    ):
        offered: list[tuple[str, bool]] = []
        monkeypatch.setattr(
            window, "_offer_update", lambda latest, manual: offered.append((latest, manual))
        )
        updates.set_enabled(True)
        updates.record_check(NEWER, automatic=True)
        updates.set_dismissed_version(NEWER)

        window.maybe_check_updates_on_startup()

        assert offered == []

    def test_a_tray_start_checks_only_once_the_window_is_shown(
        self, window, update_store, monkeypatch, qtbot
    ):
        """``--minimized`` defers the check: no dialog over a background start."""
        started: list[bool] = []
        monkeypatch.setattr(window, "_start_update_check", lambda manual: started.append(manual))
        updates.set_enabled(True)

        window.schedule_startup_update_check(deferred=True)
        assert started == []

        window.show()
        qtbot.waitUntil(lambda: started == [False])

    def test_a_normal_start_checks_immediately(self, window, update_store, monkeypatch):
        started: list[bool] = []
        monkeypatch.setattr(window, "_start_update_check", lambda manual: started.append(manual))
        updates.set_enabled(True)

        window.schedule_startup_update_check(deferred=False)

        assert started == [False]


class TestDownloadTarget:
    """Download must land where this installation's package is actually listed."""

    def test_the_button_opens_the_artifact_of_this_installation(
        self, window, update_store, monkeypatch
    ):
        """A `.deb` host downloads the `.deb`, not the releases index.

        The index renders only the first ten assets behind a "Show all N assets"
        toggle, so the package the operator needs is invisible there.
        """
        monkeypatch.setattr(release_assets, "install_channel", lambda **_: "deb")
        monkeypatch.setattr(release_assets.platform, "machine", lambda: "x86_64")
        calls = _resolve_dialog(monkeypatch, tr("updates.download"))

        with patch.object(docs_links.QDesktopServices, "openUrl") as open_url:
            window._offer_update(NEWER, manual=True)

        assert calls  # the dialog was rendered
        assert open_url.call_args.args[0].toString() == (
            "https://github.com/albertsdk/hsync-desktop/releases/download/v99.0.0/"
            "hsync-desktop-amd64.deb"
        )

    def test_an_unresolvable_channel_opens_the_release_tag_page(
        self, window, update_store, monkeypatch
    ):
        """A snap refreshes itself: the tag page carries every asset instead."""
        monkeypatch.setattr(release_assets, "install_channel", lambda **_: "snap")
        _resolve_dialog(monkeypatch, tr("updates.download"))

        with patch.object(docs_links.QDesktopServices, "openUrl") as open_url:
            window._offer_update(NEWER, manual=False)

        assert open_url.call_args.args[0].toString() == (
            "https://github.com/albertsdk/hsync-desktop/releases/tag/v99.0.0"
        )

    def test_dismissing_the_dialog_opens_nothing(self, window, update_store, monkeypatch):
        _resolve_dialog(monkeypatch, tr("updates.later"))

        with patch.object(docs_links.QDesktopServices, "openUrl") as open_url:
            window._offer_update(NEWER, manual=False)

        open_url.assert_not_called()
