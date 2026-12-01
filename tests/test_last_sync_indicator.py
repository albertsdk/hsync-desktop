# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The status bar shows the last synchronization time and its outcome."""

from __future__ import annotations

from hsync_desktop.file_panel.utils import format_mtime
from hsync_desktop.i18n import tr


def _label(window):
    return window._last_sync_label


class TestLastSyncIndicator:
    def test_a_fresh_window_hides_the_label(self, window):
        # No completed synchronization: no misleading "-".
        assert _label(window).isHidden()

    def test_a_clean_cycle_stamps_and_shows_a_check(self, window, settings):
        window._on_sync_completed({"failed": 0, "conflicts": 0})

        label = _label(window)
        assert not label.isHidden()
        assert "✓" in label.text()
        assert label.toolTip() == tr("tip.last_sync_ok")
        assert float(settings.value("sync/last_sync_at")) > 0

    def test_a_cycle_with_errors_shows_a_warning(self, window):
        window._on_sync_completed({"failed": 2, "conflicts": 1})

        label = _label(window)
        assert "⚠" in label.text()
        assert label.toolTip() == tr("tip.last_sync_warn").format(failed=2, conflicts=1)

    def test_a_serving_pass_stamps_the_master_too(self, window):
        # A serving master never runs apply cycles: the pass must stamp it.
        window._on_status_pass_started()
        window._on_status_pass_ended()

        assert not _label(window).isHidden()

    def test_restart_restores_the_previous_sync(self, window, settings, qtbot):
        window._record_last_sync(0, 0)
        saved = window._last_sync_at

        from hsync_desktop.engine import HsyncEngine
        from hsync_desktop.main_window import MainWindow

        again = MainWindow(HsyncEngine(binary_path="/fake/hsync"))
        qtbot.addWidget(again)

        assert again._last_sync_at == saved
        assert _label(again).text() == (
            tr("sync.last_sync").format(time=format_mtime(saved)) + " ✓"
        )

    def test_a_preview_event_does_not_stamp(self, window, settings):
        assert settings.value("sync/last_sync_at") is None
        window._on_file_status("to_download", "/base/x.bin", 4)
        # A preview/status event is not a completed synchronization.
        assert settings.value("sync/last_sync_at") is None
