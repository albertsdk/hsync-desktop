# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the preview confirmation: plan model, wording, layout, buttons."""

from __future__ import annotations

from hsync_common.format import format_bytes
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox, QPushButton, QTreeWidgetItem

from hsync_desktop.i18n import format_count, tr
from hsync_desktop.preview_summary_dialog import (
    DETAIL_CAP,
    LARGEST_CAP,
    PreviewItem,
    PreviewStats,
    PreviewSummaryDialog,
    _format_time,
)


def _stats(**counts: int) -> PreviewStats:
    stats = PreviewStats()
    for key, value in counts.items():
        setattr(stats, key, value)
    return stats


def _button_texts(dialog: PreviewSummaryDialog) -> list[str]:
    return [button.text() for button in dialog.findChildren(QPushButton)]


def _groups(dialog: PreviewSummaryDialog) -> list[str]:
    tree = dialog._tree
    return [tree.topLevelItem(index).text(0) for index in range(tree.topLevelItemCount())]


def _children(group_item: QTreeWidgetItem) -> list[tuple[str, str]]:
    return [
        (group_item.child(index).text(0), group_item.child(index).text(1))
        for index in range(group_item.childCount())
    ]


class TestPlanModel:
    """PreviewStats is the plan: counts, sizes, bounded detail lists."""

    def test_transfers_keep_counts_sizes_and_the_largest_first(self):
        stats = PreviewStats()
        stats.record_transfer("download", "small.bin", 1)
        stats.record_transfer("download", "big.bin", 100)
        stats.record_transfer("upload", "middle.bin", 50)

        assert (stats.to_download, stats.download_size) == (2, 101)
        assert (stats.to_upload, stats.upload_size) == (1, 50)
        assert [item.path for item in stats.largest] == ["big.bin", "middle.bin", "small.bin"]
        assert stats.transfer_size == 151
        assert stats.action_count == 3

    def test_the_largest_list_is_bounded(self):
        stats = PreviewStats()
        for index in range(LARGEST_CAP + 5):
            stats.record_transfer("upload", f"f{index}", index)

        assert len(stats.largest) == LARGEST_CAP
        assert stats.to_upload == LARGEST_CAP + 5
        assert stats.largest[0].size == LARGEST_CAP + 4

    def test_many_large_uploads_still_list_the_downloads(self):
        stats = PreviewStats()
        for index in range(LARGEST_CAP + 5):
            stats.record_transfer("upload", f"up{index}", 1_000_000 + index)
        stats.record_transfer("download", "small.bin", 10)

        downloads = [item.path for item in stats.largest if item.action == "download"]
        uploads = [item for item in stats.largest if item.action == "upload"]
        assert downloads == ["small.bin"]
        assert len(uploads) == LARGEST_CAP
        assert min(item.size for item in uploads) == 1_000_005

    def test_deletions_and_renames_are_counted_and_listed(self):
        stats = PreviewStats()
        stats.record_delete("gone.bin", 12)
        stats.record_rename("old.bin", "new.bin")

        assert (stats.to_delete, stats.delete_size) == (1, 12)
        assert stats.deletes == [PreviewItem("delete", "gone.bin", 12)]
        assert stats.renames == [PreviewItem("rename", "new.bin", src="old.bin")]
        assert stats.truncated_deletes() == 0

    def test_retiring_a_transfer_keeps_the_counters_and_list_honest(self):
        stats = PreviewStats()
        stats.record_transfer("download", "a.bin", 10)
        stats.record_transfer("download", "b.bin", 20)

        stats.retire_verdict("to_download", "a.bin", 10)

        assert (stats.to_download, stats.download_size) == (1, 20)
        assert [item.path for item in stats.largest] == ["b.bin"]

    def test_retiring_a_transfer_outside_the_largest_list_still_balances_it(self):
        stats = PreviewStats()
        for index in range(LARGEST_CAP + 1):
            stats.record_transfer("upload", f"f{index}", index + 1)

        stats.retire_verdict("to_upload", "f0", 1)

        assert stats.to_upload == LARGEST_CAP
        assert stats.upload_size == sum(range(2, LARGEST_CAP + 2))

    def test_retiring_deletes_and_renames_drops_their_details(self):
        stats = PreviewStats()
        stats.record_delete("gone.bin", 12)
        stats.record_rename("old.bin", "new.bin")

        stats.retire_verdict("to_delete", "gone.bin", 12)
        stats.retire_verdict("to_rename", "old.bin", 0)

        assert (stats.to_delete, stats.delete_size) == (0, 0)
        assert stats.deletes == []
        assert (stats.to_rename, stats.renames) == (0, [])

    def test_the_detail_lists_are_bounded_but_the_counts_are_exact(self):
        stats = PreviewStats()
        for index in range(DETAIL_CAP + 3):
            stats.record_delete(f"f{index}", 1)

        assert len(stats.deletes) == DETAIL_CAP
        assert stats.to_delete == DETAIL_CAP + 3
        assert stats.truncated_deletes() == 3

    def test_reset_forgets_everything(self):
        stats = PreviewStats()
        stats.record_transfer("download", "a", 1)
        stats.record_delete("b", 2)
        stats.record_rename("c", "d")
        stats.skipped_deletes = 4
        stats.guard_deletes = 5
        stats.guard_local = 6
        stats.synced = 7

        stats.reset()

        assert stats == PreviewStats()

    def test_has_work_follows_every_action_kind(self):
        assert not PreviewStats().has_work()
        for field in ("to_download", "to_upload", "to_delete", "to_rename"):
            stats = PreviewStats()
            setattr(stats, field, 1)
            assert stats.has_work(), field


class TestButtons:
    """Applying a plan is never the default; a simulation cannot apply it."""

    def test_simulation_replaces_sync_with_close(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_upload=2), simulation=True)
        qtbot.addWidget(dialog)

        assert _button_texts(dialog) == [tr("preview_summary.close")]
        assert dialog.windowTitle() == (
            f"{tr('preview_summary.title')}{tr('simulation.window_title_suffix')}"
        )
        assert tr("preview_summary.simulation") in dialog._lbl_context.text()

    def test_a_real_run_makes_cancel_the_default(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_upload=2))
        qtbot.addWidget(dialog)

        assert _button_texts(dialog) == [
            tr("preview_summary.cancel"),
            tr("preview_summary.sync"),
        ]
        assert dialog.windowTitle() == tr("preview_summary.title_plan")
        buttons = dialog._button_box.buttons()
        defaults = [button for button in buttons if button.isDefault()]
        assert [button.text() for button in defaults] == [tr("preview_summary.cancel")]

    def test_the_title_follows_the_intent(self, qtbot):
        """A run that will apply is a plan, not a preview that never applies."""
        plan = PreviewSummaryDialog(_stats(to_upload=1))
        preview = PreviewSummaryDialog(_stats(to_upload=1), intent="preview")
        qtbot.addWidget(plan)
        qtbot.addWidget(preview)

        assert plan.windowTitle() == tr("preview_summary.title_plan")
        assert preview.windowTitle() == tr("preview_summary.title")
        assert plan.windowTitle() != preview.windowTitle()

    def test_the_preview_intent_closes_by_default(self, qtbot):
        """A preview run asked to see the plan: Close ends it, nothing applied."""
        dialog = PreviewSummaryDialog(_stats(to_upload=2), intent="preview")
        qtbot.addWidget(dialog)

        assert _button_texts(dialog) == [
            tr("preview_summary.close"),
            tr("preview_summary.sync_now"),
        ]
        box = dialog._button_box
        defaults = [button.text() for button in box.buttons() if button.isDefault()]
        assert defaults == [tr("preview_summary.close")]
        # Roles are what map the click to reject/accept: Close applies nothing,
        # Sync now is the same apply path a confirmed Start uses.
        by_text = {button.text(): button for button in box.buttons()}
        assert box.buttonRole(by_text[tr("preview_summary.close")]) == (
            QDialogButtonBox.ButtonRole.RejectRole
        )
        assert box.buttonRole(by_text[tr("preview_summary.sync_now")]) == (
            QDialogButtonBox.ButtonRole.AcceptRole
        )

    def test_the_preview_intent_cannot_override_a_simulation(self, qtbot):
        for intent in ("start", "preview"):
            dialog = PreviewSummaryDialog(_stats(to_upload=2), simulation=True, intent=intent)
            qtbot.addWidget(dialog)

            assert _button_texts(dialog) == [tr("preview_summary.close")]

    def test_the_preview_intent_keeps_ok_for_an_empty_plan(self, qtbot):
        dialog = PreviewSummaryDialog(PreviewStats(), intent="preview")
        qtbot.addWidget(dialog)

        assert _button_texts(dialog) == [tr("preview_summary.ok")]

    def test_nothing_to_do_keeps_ok_in_both_modes(self, qtbot):
        for simulation in (False, True):
            dialog = PreviewSummaryDialog(PreviewStats(), simulation=simulation)
            qtbot.addWidget(dialog)

            assert _button_texts(dialog) == [tr("preview_summary.ok")]


class TestSummary:
    """One line states how many changes and how much data they move."""

    def test_the_summary_counts_every_action_and_the_transfer_size(self, qtbot):
        stats = PreviewStats()
        stats.record_transfer("download", "a", 1000)
        stats.record_delete("b", 500)
        stats.record_rename("c", "d")
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        text = dialog._lbl_summary.text()
        assert tr("preview_summary.summary_changes").format(count=3) in text
        assert format_bytes(1000) in text

    def test_the_footnote_reports_the_already_synced_files(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_upload=1, synced=120))
        qtbot.addWidget(dialog)

        assert dialog._lbl_footnote.isVisibleTo(dialog)
        assert f"{tr('preview_summary.synced')}: 120" == dialog._lbl_footnote.text()

    def test_without_synced_files_the_footnote_is_hidden(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_upload=1))
        qtbot.addWidget(dialog)

        assert not dialog._lbl_footnote.isVisibleTo(dialog)


class TestContext:
    """Scope, direction, simulation and kept deletions are stated once."""

    def test_the_scope_and_the_direction_are_named(self, qtbot):
        dialog = PreviewSummaryDialog(
            _stats(to_upload=1), direction="upload-only", scope="photos/2024"
        )
        qtbot.addWidget(dialog)

        context = dialog._lbl_context.text()
        assert tr("preview_summary.context_scope").format(path="photos/2024") in context
        assert tr("settings.sync_direction.upload_only") in context

    def test_a_bidirectional_run_states_no_direction(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_upload=1))
        qtbot.addWidget(dialog)

        assert not dialog._lbl_context.isVisibleTo(dialog)

    def test_kept_deletions_are_reported(self, qtbot):
        stats = _stats(to_upload=1, skipped_deletes=3)
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        assert tr("preview_summary.skipped_deletions", 3) in (dialog._lbl_context.text())


class TestWarnings:
    """A destructive plan says so; a plan the guard will pause says that too."""

    def test_planned_deletions_raise_a_warning(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_delete=3))
        qtbot.addWidget(dialog)

        assert dialog._lbl_warning.isVisibleTo(dialog)
        assert tr("preview_summary.warning_delete", 3) in (dialog._lbl_warning.text())

    def test_a_trashed_deletion_promises_the_restore_window(self, qtbot):
        """ "Cannot be undone" is false while the trash keeps the bytes (ADR-0056)."""
        dialog = PreviewSummaryDialog(_stats(to_delete=3), trash_retention_days=30)
        qtbot.addWidget(dialog)

        assert (
            tr("preview_summary.warning_delete_recoverable", 3).format(
                days=tr("common.days_count", 30)
            )
            in dialog._lbl_warning.text()
        )
        assert tr("preview_summary.warning_delete", 3) not in (dialog._lbl_warning.text())

    def test_without_the_trash_the_plain_warning_stays(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_delete=3), trash_retention_days=0)
        qtbot.addWidget(dialog)

        assert tr("preview_summary.warning_delete", 3) in (dialog._lbl_warning.text())

    def test_the_guard_warning_takes_precedence(self, qtbot):
        stats = _stats(to_delete=3, guard_deletes=3, guard_local=10)
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        assert tr("preview_summary.warning_guard", 3).format(local=10) in (
            dialog._lbl_warning.text()
        )

    def test_an_irreversible_deletion_is_a_red_banner(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_delete=3), trash_retention_days=0)
        qtbot.addWidget(dialog)

        assert dialog._lbl_warning.objectName() == "planWarning"
        assert dialog._lbl_warning.property("severity") == "error"
        # Coloured by the theme rule, not by an inline stylesheet.
        assert dialog._lbl_warning.styleSheet() == ""

    def test_a_recoverable_deletion_is_a_warning_banner(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_delete=3), trash_retention_days=30)
        qtbot.addWidget(dialog)

        assert dialog._lbl_warning.property("severity") == "warning"

    def test_a_paused_plan_is_a_warning_banner(self, qtbot):
        stats = _stats(to_delete=3, guard_deletes=3, guard_local=10)
        dialog = PreviewSummaryDialog(stats, trash_retention_days=0)
        qtbot.addWidget(dialog)

        assert dialog._lbl_warning.property("severity") == "warning"

    def test_without_deletions_there_is_no_warning(self, qtbot):
        dialog = PreviewSummaryDialog(_stats(to_upload=2))
        qtbot.addWidget(dialog)

        assert not dialog._lbl_warning.isVisibleTo(dialog)


class TestDetails:
    """Only the sections with work appear, destructive first, transfers by size."""

    def test_only_the_populated_sections_are_listed(self, qtbot):
        stats = PreviewStats()
        stats.record_transfer("download", "a.bin", 10)
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        assert _groups(dialog) == [f"{tr('preview_summary.downloads')}: 1"]
        assert dialog._tree.isVisibleTo(dialog)

    def test_a_section_total_sits_in_the_size_column(self, qtbot):
        stats = PreviewStats()
        stats.record_transfer("download", "a.bin", 10)
        stats.record_transfer("download", "b.bin", 20)
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        group = dialog._tree.topLevelItem(0)
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        assert group.text(1) == format_bytes(30)
        assert Qt.AlignmentFlag(group.textAlignment(1)) == right
        assert Qt.AlignmentFlag(dialog._tree.headerItem().textAlignment(1)) == right

    def test_large_counts_use_digit_grouping(self, qtbot):
        stats = PreviewStats()
        stats.record_transfer("download", "a.bin", 10)
        stats.to_download = 1205
        stats.synced = 1205
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        assert _groups(dialog)[0].endswith(f": {format_count(1205)}")
        assert dialog._lbl_footnote.text().endswith(f": {format_count(1205)}")

    def test_the_destructive_section_comes_first(self, qtbot):
        stats = PreviewStats()
        stats.record_transfer("download", "a.bin", 10)
        stats.record_delete("gone.bin", 4)
        stats.record_rename("old.bin", "new.bin")
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        labels = [group.split(":", 1)[0] for group in _groups(dialog)]
        assert labels == [
            tr("preview_summary.deletions"),
            tr("preview_summary.renames"),
            tr("preview_summary.downloads"),
        ]
        assert _children(dialog._tree.topLevelItem(0)) == [
            ("gone.bin", format_bytes(4)),
        ]
        assert _children(dialog._tree.topLevelItem(1)) == [("old.bin → new.bin", "")]

    def test_the_transfer_rows_are_the_largest_first(self, qtbot):
        stats = PreviewStats()
        stats.record_transfer("download", "small.bin", 1)
        stats.record_transfer("download", "big.bin", 1024)
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        assert _children(dialog._tree.topLevelItem(0)) == [
            ("big.bin", format_bytes(1024)),
            ("small.bin", format_bytes(1)),
        ]

    def test_the_truncated_rows_are_counted(self, qtbot):
        stats = PreviewStats()
        for index in range(DETAIL_CAP + 2):
            stats.record_delete(f"f{index}", 1)
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        rows = _children(dialog._tree.topLevelItem(0))
        assert rows[-1] == (tr("preview_summary.more_items").format(count=2), "")

    def test_no_details_without_work(self, qtbot):
        dialog = PreviewSummaryDialog(PreviewStats())
        qtbot.addWidget(dialog)

        assert not dialog._tree.isVisibleTo(dialog)


class TestEstimate:
    """The estimate uses the configured limit, and states its basis."""

    def test_a_limited_run_reports_the_estimate_and_the_rate(self, qtbot):
        stats = PreviewStats()
        stats.record_transfer("download", "a.bin", 5_000_000)
        dialog = PreviewSummaryDialog(stats, download_bps=1_000_000)
        qtbot.addWidget(dialog)

        header = _groups(dialog)[0]
        assert (
            tr("preview_summary.estimate").format(
                time=_format_time(5), rate=format_bytes(1_000_000)
            )
            in header
        )

    def test_without_a_limit_there_is_no_estimate(self, qtbot):
        stats = PreviewStats()
        stats.record_transfer("upload", "a.bin", 5_000_000)
        dialog = PreviewSummaryDialog(stats, upload_bps=None)
        qtbot.addWidget(dialog)

        assert "≈" not in _groups(dialog)[0]

    def test_the_time_drops_empty_sub_units(self):
        assert "0 " not in _format_time(120)
        assert _format_time(3660).startswith("1 ")


class TestDirectionBlocked:
    """A one-way device reports refused transfers apart, never as pending work."""

    def test_blocked_count_is_separate_from_the_plan(self):
        stats = PreviewStats()
        stats.to_download = 2
        stats.blocked_download = 3
        stats.blocked_upload = 1

        assert stats.blocked_count == 4
        # The plan's own counts and "has work" ignore the blocked items.
        assert stats.action_count == 2
        assert stats.to_upload == 0

    def test_the_context_states_the_blocked_counts(self, qtbot):
        stats = PreviewStats()
        stats.blocked_download = 3
        stats.blocked_upload = 2
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        text = dialog._lbl_context.text()
        assert tr("preview_summary.blocked_download", 3) in text
        assert tr("preview_summary.blocked_upload", 2) in text

    def test_nothing_blocked_adds_no_context(self, qtbot):
        dialog = PreviewSummaryDialog(PreviewStats())
        qtbot.addWidget(dialog)

        # Nothing to state: the context line stays empty and hidden.
        assert dialog._lbl_context.text() == ""
        assert dialog._lbl_context.isHidden()


class TestRemoteDeletions:
    """A removal on the other side is not restorable from this device's trash."""

    def test_a_remote_deletion_counts_as_work_and_lists_separately(self):
        stats = PreviewStats()
        stats.record_delete("gone.bin", 12, remote=True)

        assert (stats.to_delete, stats.to_delete_remote, stats.delete_size) == (1, 1, 12)
        assert stats.deletes == [PreviewItem("delete_remote", "gone.bin", 12)]
        assert stats.action_count == 1

    def test_retiring_a_remote_deletion_balances_both_counters(self):
        stats = PreviewStats()
        stats.record_delete("gone.bin", 12, remote=True)

        stats.retire_verdict("to_delete_remote", "gone.bin", 12)

        assert (stats.to_delete, stats.to_delete_remote, stats.delete_size) == (0, 0, 0)
        assert stats.deletes == []

    def test_the_warning_names_the_other_devices(self, qtbot):
        stats = _stats(to_delete=2, to_delete_remote=2)
        dialog = PreviewSummaryDialog(stats, trash_retention_days=30)
        qtbot.addWidget(dialog)

        assert tr("preview_summary.warning_delete_remote", 2) in dialog._lbl_warning.text()
        # No local removal means this device's trash is irrelevant.
        assert tr("preview_summary.warning_delete_recoverable", 2).format(
            days=tr("common.days_count", 30)
        ) not in (dialog._lbl_warning.text())

    def test_a_mixed_plan_states_both(self, qtbot):
        stats = _stats(to_delete=3, to_delete_remote=1)
        dialog = PreviewSummaryDialog(stats, trash_retention_days=30)
        qtbot.addWidget(dialog)

        text = dialog._lbl_warning.text()
        assert (
            tr("preview_summary.warning_delete_recoverable", 2).format(
                days=tr("common.days_count", 30)
            )
            in text
        )
        assert tr("preview_summary.warning_delete_remote", 1) in text

    def test_the_tree_marks_a_remote_row(self, qtbot):
        stats = PreviewStats()
        stats.record_delete("gone.bin", 12, remote=True)
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        group = dialog._tree.topLevelItem(0)
        assert group.text(0).startswith(tr("preview_summary.deletions"))
        assert group.child(0).text(0).endswith(tr("preview_summary.on_other_devices"))

    def test_a_remote_guard_uses_its_own_wording(self, qtbot):
        stats = _stats(guard_deletes=2, guard_local=5, guard_side="remote")
        dialog = PreviewSummaryDialog(stats)
        qtbot.addWidget(dialog)

        assert tr("preview_summary.warning_guard_remote", 2) in dialog._lbl_warning.text()
