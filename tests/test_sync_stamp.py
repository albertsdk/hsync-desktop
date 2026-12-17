# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The "last sync" claim: two facts, one wording, and it survives a restart."""

from __future__ import annotations

from hsync_desktop.i18n import tr
from hsync_desktop.sync_stamp import (
    SyncStamp,
    format_relative,
    load_stamp,
    save_stamp,
    to_display,
)

NOW = 1_800_000_000.0
MINUTE = 60.0
HOUR = 3600.0
DAY = 86400.0


class TestRelativeWording:
    def test_nothing_to_report_is_empty(self):
        assert format_relative(0, NOW) == ""

    def test_a_fresh_sync_reads_just_now(self):
        """Under a minute is "now", whichever language is active."""
        assert format_relative(NOW - 10, NOW) == tr("time.just_now")

    def test_minutes_hours_and_days(self):
        # Against ``tr``, not a literal: another test may leave a language set.
        assert format_relative(NOW - 3 * MINUTE, NOW) == tr("time.minutes_ago", 3)
        assert format_relative(NOW - 2 * HOUR, NOW) == tr("time.hours_ago", 2)
        assert format_relative(NOW - 3 * DAY, NOW) == tr("time.days_ago", 3)
        assert format_relative(NOW - 1 * DAY, NOW) == tr("time.days_ago", 1)

    def test_beyond_a_week_the_date_takes_over(self):
        """A relative wording stops helping on a scale of weeks."""
        assert "/" in format_relative(NOW - 9 * DAY, NOW) or ":" in format_relative(
            NOW - 9 * DAY, NOW
        )


class TestDisplay:
    def test_unknown_stamp_renders_nothing(self):
        assert to_display(SyncStamp(), NOW) == ("", "")

    def test_a_successful_cycle_names_the_last_sync(self):
        stamp = SyncStamp(last_success_at=NOW - 5 * MINUTE)

        bar, tooltip = to_display(stamp, NOW)

        prefix, _, suffix = tr("status.last_sync").partition("{when}")
        assert bar.startswith(prefix) and bar.endswith(suffix)
        assert format_relative(NOW - 5 * MINUTE, NOW) in bar
        assert tooltip.startswith(tr("tip.last_sync_absolute").split("{time}")[0].strip())

    def test_a_failed_attempt_after_the_success_is_named(self):
        """Otherwise "last sync 5 min ago" would read as a sync that just worked."""
        stamp = SyncStamp(last_success_at=NOW - 5 * MINUTE)
        stamp.record_failure(when=NOW - MINUTE)

        bar, _tooltip = to_display(stamp, NOW)

        assert bar == tr("status.last_sync_failed").replace(
            "{when}", format_relative(NOW - 5 * MINUTE, NOW)
        )

    def test_a_failure_never_moves_the_success_stamp(self):
        stamp = SyncStamp(last_success_at=NOW - HOUR)

        stamp.record_failure(when=NOW)

        assert stamp.last_success_at == NOW - HOUR
        assert stamp.last_attempt_failed is True

    def test_a_success_clears_the_failure(self):
        stamp = SyncStamp(last_success_at=NOW - HOUR)
        stamp.record_failure(when=NOW - MINUTE)

        stamp.record_success(when=NOW)

        assert stamp.last_success_at == NOW
        assert stamp.last_attempt_failed is False

    def test_conflicts_without_failures_keep_the_sync_and_flag_it(self):
        """Nothing gave up, so the sync stands, but the leftovers stay visible."""
        stamp = SyncStamp()
        stamp.record_success(when=NOW, conflicts=2)

        bar, tooltip = to_display(stamp, NOW)

        assert bar.startswith(tr("status.last_sync").split("{when}")[0])
        assert "⚠" in bar
        assert stamp.last_attempt_failed is False
        assert (
            tr("tip.last_sync_warn").format(
                failed=tr("problems.failures", 0), conflicts=tr("sync.conflicts_count", 2)
            )
            in tooltip
        )


class TestPersistence:
    def test_a_stamp_survives_a_restart_for_the_same_share(self, settings, monkeypatch):
        import hsync_desktop.sync_stamp as module

        monkeypatch.setattr(module, "QSettings", lambda *_a, **_k: settings)
        stamp = SyncStamp(last_success_at=NOW, last_attempt_at=NOW, last_check_at=NOW)

        save_stamp(stamp, "/share")

        assert load_stamp("/share").last_success_at == NOW
        assert load_stamp("/share").last_check_at == NOW

    def test_another_share_does_not_inherit_the_claim(self, settings, monkeypatch):
        import hsync_desktop.sync_stamp as module

        monkeypatch.setattr(module, "QSettings", lambda *_a, **_k: settings)
        save_stamp(SyncStamp(last_success_at=NOW), "/share")

        assert load_stamp("/elsewhere") == SyncStamp()

    def test_the_engine_counters_survive_a_restart(self, settings, monkeypatch):
        import hsync_desktop.sync_stamp as module

        monkeypatch.setattr(module, "QSettings", lambda *_a, **_k: settings)
        stamp = SyncStamp()
        stamp.record_failure(when=NOW, failed=2, conflicts=1)

        save_stamp(stamp, "/share")
        restored = load_stamp("/share")

        assert restored.last_attempt_failed_count == 2
        assert restored.last_attempt_conflicts == 1
        assert restored.warning is True
