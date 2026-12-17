# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The status bar shows the last synchronization time and its outcome."""

from __future__ import annotations

import time

from hsync_desktop.i18n import tr
from hsync_desktop.sync_stamp import format_relative
from tests._helpers import _isolate_startup_sweep


def _label(window):
    return window._last_sync_label


def _relative_to_now(epoch: float) -> str:
    return format_relative(epoch, time.time())


class TestLastSyncIndicator:
    def test_a_fresh_window_hides_the_label(self, window):
        # No completed synchronization: no misleading "-".
        assert _label(window).isHidden()

    def test_a_clean_cycle_says_when_it_ran(self, window, settings):
        window._on_sync_completed({"failed": 0, "conflicts": 0})

        label = _label(window)
        assert not label.isHidden()
        assert label.text() == tr("status.last_sync").replace(
            "{when}", _relative_to_now(window._sync_stamp.last_success_at)
        )
        assert label.toolTip().endswith(tr("tip.last_sync_ok"))
        assert float(settings.value("sync/last_sync")) > 0

    def test_a_failed_first_attempt_still_warns(self, window):
        """Nothing synced yet, so the bar cannot date a success — but it warns."""
        window._on_sync_completed({"failed": 2, "conflicts": 1})

        label = _label(window)
        assert label.text() == tr("status.sync_never")
        assert (
            tr("tip.last_sync_warn").format(
                failed=tr("problems.failures", 2), conflicts=tr("sync.conflicts_count", 1)
            )
            in label.toolTip()
        )

    def test_a_failed_attempt_after_a_success_names_the_failure(self, window):
        window._on_sync_completed({"failed": 0, "conflicts": 0})

        window._on_sync_completed({"failed": 2, "conflicts": 0})

        label = _label(window)
        assert label.text().startswith(tr("status.last_sync_failed").split("{when}")[0])
        assert (
            tr("tip.last_sync_warn").format(
                failed=tr("problems.failures", 2), conflicts=tr("sync.conflicts_count", 0)
            )
            in label.toolTip()
        )

    def test_conflicts_alone_warn_without_failing(self, window):
        """Nothing gave up, so the sync stands, but the leftovers stay visible."""
        window._on_sync_completed({"failed": 0, "conflicts": 1})

        label = _label(window)
        assert "⚠" in label.text()
        assert (
            tr("tip.last_sync_warn").format(
                failed=tr("problems.failures", 0), conflicts=tr("sync.conflicts_count", 1)
            )
            in label.toolTip()
        )

    def test_a_failed_cycle_keeps_the_last_success(self, window):
        window._on_sync_completed({"failed": 0, "conflicts": 0})
        succeeded_at = window._sync_stamp.last_success_at

        window._on_sync_completed({"failed": 3, "conflicts": 0})

        assert window._sync_stamp.last_success_at == succeeded_at
        assert window._sync_stamp.last_attempt_failed is True

    def test_a_serving_pass_does_not_stamp_an_applied_sync(self, window):
        # A serving pass is verification, not an applied cycle: it must not
        # pretend the master just synced.
        window._on_status_pass_started()
        window._on_status_pass_ended()

        assert window._sync_stamp.last_success_at == 0
        assert _label(window).isHidden()

    def test_restart_restores_the_previous_sync(self, window, qtbot, monkeypatch):
        from hsync_desktop.engine import HsyncEngine
        from hsync_desktop.main_window import MainWindow

        window._set_path("/share/folder")
        window._on_sync_completed({"failed": 0, "conflicts": 0})
        saved = window._sync_stamp.last_success_at

        _isolate_startup_sweep(monkeypatch)
        again = MainWindow(HsyncEngine(binary_path="/fake/hsync"))
        qtbot.addWidget(again)
        monkeypatch.setattr(again._file_panel, "load_local_files", lambda _path: None)
        again._load_local_files("/share/folder")

        assert again._sync_stamp.last_success_at == saved
        assert not _label(again).isHidden()
        assert again._sync_stamp.last_attempt_failed is False

    def test_another_share_does_not_inherit_the_claim(self, window, qtbot, monkeypatch):
        from hsync_desktop.engine import HsyncEngine
        from hsync_desktop.main_window import MainWindow

        window._set_path("/share/folder")
        window._on_sync_completed({"failed": 0, "conflicts": 0})

        _isolate_startup_sweep(monkeypatch)
        again = MainWindow(HsyncEngine(binary_path="/fake/hsync"))
        qtbot.addWidget(again)
        monkeypatch.setattr(again._file_panel, "load_local_files", lambda _path: None)
        again._load_local_files("/share/other")

        assert _label(again).isHidden()

    def test_a_preview_event_does_not_stamp(self, window, settings):
        assert settings.value("sync/last_sync") is None
        window._on_file_status("to_download", "/base/x.bin", 4)
        # A preview/status event is not a completed synchronization.
        assert settings.value("sync/last_sync") is None
