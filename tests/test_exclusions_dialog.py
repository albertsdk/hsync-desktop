# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the exclusion report dialog."""

from hsync_common.format import format_bytes
from hsync_common.ignore import ExclusionReason, IgnoreMatcher

from hsync_desktop.file_panel.exclusions import rule_label
from hsync_desktop.file_panel.exclusions_dialog import ExclusionsDialog
from hsync_desktop.i18n import tr


def _dialog(qtbot, folder, *, editable: bool = True) -> ExclusionsDialog:
    """A dialog whose walk has already finished."""
    dialog = ExclusionsDialog(str(folder), IgnoreMatcher(str(folder)), editable=editable)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog._thread is None, timeout=5000)
    return dialog


class TestRuleLabel:
    """The label names the rule *and* where it lives."""

    def test_hsyncignore_rule_carries_its_line(self):
        label = rule_label(ExclusionReason("hsyncignore", "*.log", 4))

        assert "*.log" in label
        assert "4" in label

    def test_extra_and_default_rules_are_distinguished(self):
        assert "*.log" in rule_label(ExclusionReason("extra", "*.log"))
        assert "*.log" in rule_label(ExclusionReason("default", "*.log"))
        assert rule_label(ExclusionReason("extra", "*.log")) != rule_label(
            ExclusionReason("default", "*.log")
        )

    def test_internal_names_are_reported_by_name(self):
        assert ".hsyncignore" in rule_label(ExclusionReason("internal", ".hsyncignore"))


class TestExclusionsDialog:
    def test_groups_entries_under_their_rule(self, qtbot, tmp_path):
        (tmp_path / ".hsyncignore").write_text("*.log\n")
        (tmp_path / "debug.log").write_text("abc")

        dialog = _dialog(qtbot, tmp_path)

        group_item = dialog._tree.topLevelItem(0)
        assert "*.log" in group_item.text(0)
        assert group_item.childCount() == 1
        assert group_item.child(0).text(0) == "debug.log"

    def test_summary_reports_the_totals(self, qtbot, tmp_path):
        (tmp_path / ".hsyncignore").write_text("*.log\n")
        (tmp_path / "debug.log").write_text("abc")

        dialog = _dialog(qtbot, tmp_path)

        # Two entries — the log (3 B) and the engine's own `.hsyncignore`
        # (6 B) — under two rules, so the summary must not drop either.
        assert dialog._lbl_summary.text() == tr("exclusions.summary").format(
            count=2, rules=2, size=format_bytes(9)
        )

    def test_an_empty_report_says_so(self, qtbot, tmp_path):
        (tmp_path / "keep.txt").write_text("x")

        dialog = _dialog(qtbot, tmp_path)

        assert dialog._lbl_summary.text() == tr("exclusions.summary_empty")
        assert not dialog._tree.isVisibleTo(dialog)
        assert dialog._lbl_empty.isVisibleTo(dialog)

    def test_the_filter_hides_non_matching_entries(self, qtbot, tmp_path):
        (tmp_path / ".hsyncignore").write_text("*.log\n")
        (tmp_path / "debug.log").write_text("x")
        (tmp_path / "other.log").write_text("x")

        dialog = _dialog(qtbot, tmp_path)
        dialog._filter.setText("debug")

        group_item = dialog._tree.topLevelItem(0)
        visible = [
            group_item.child(index).text(0)
            for index in range(group_item.childCount())
            if not group_item.child(index).isHidden()
        ]
        assert visible == ["debug.log"]

    def test_a_group_disappears_when_nothing_in_it_matches(self, qtbot, tmp_path):
        (tmp_path / ".hsyncignore").write_text("*.log\nThumbs.db\n")
        (tmp_path / "debug.log").write_text("x")
        (tmp_path / "Thumbs.db").write_text("x")

        dialog = _dialog(qtbot, tmp_path)
        dialog._filter.setText("debug")

        hidden = [
            dialog._tree.topLevelItem(index).isHidden()
            for index in range(dialog._tree.topLevelItemCount())
        ]
        assert hidden.count(True) >= 1
        assert hidden.count(False) == 1

    def test_the_rules_editor_button_follows_editable(self, qtbot, tmp_path):
        (tmp_path / "keep.txt").write_text("x")

        editable = _dialog(qtbot, tmp_path)
        readonly = _dialog(qtbot, tmp_path, editable=False)

        assert not editable._btn_edit.isHidden()
        assert editable._btn_edit.isEnabled()
        assert readonly._btn_edit.isHidden()

    def test_the_editor_button_can_be_blocked_with_a_reason(self, qtbot, tmp_path):
        (tmp_path / "keep.txt").write_text("x")

        dialog = ExclusionsDialog(
            str(tmp_path),
            IgnoreMatcher(str(tmp_path)),
            edit_blocked_tip=tr("tip.disabled_during_sync"),
        )
        qtbot.addWidget(dialog)
        qtbot.waitUntil(lambda: dialog._thread is None, timeout=5000)

        # Visible but disabled: the reader learns the editor exists and why it is
        # closed (a sync is running), instead of finding a mute grey item.
        assert not dialog._btn_edit.isHidden()
        assert not dialog._btn_edit.isEnabled()
        assert dialog._btn_edit.toolTip() == tr("tip.disabled_during_sync")
