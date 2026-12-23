# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the exclusion report dialog."""

import pytest
from hsync_common.format import format_bytes
from hsync_common.ignore import ExclusionReason, IgnoreMatcher
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QHeaderView

import hsync_desktop.file_panel.exclusions_dialog as exclusions_dialog_mod
from hsync_desktop.file_panel.exclusions import rule_label
from hsync_desktop.file_panel.exclusions_dialog import ExclusionsDialog
from hsync_desktop.i18n import tr


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    """Keep the Size-column width in a per-test store (no host QSettings leak)."""
    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(exclusions_dialog_mod, "app_settings", lambda *a, **k: store)
    return store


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

        # Two entries — the log (3 B) and the engine's own `.hsyncignore` —
        # under two rules, so the summary must not drop either. Its size is the
        # on-disk file (newlines may be more than one byte off POSIX).
        ignore_size = (tmp_path / ".hsyncignore").stat().st_size
        assert dialog._lbl_summary.text() == tr("exclusions.summary", 2).format(
            rules=tr("exclusions.rules_count", 2), size=format_bytes(3 + ignore_size)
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


class TestReportLayout:
    """Rule rows: total size, collapsed groups, compact persisted Size column."""

    def _logs(self, tmp_path):
        (tmp_path / ".hsyncignore").write_text("*.log\n")
        (tmp_path / "debug.log").write_text("abc")

    def test_a_rule_row_shows_its_total_size_and_the_count(self, qtbot, tmp_path):
        self._logs(tmp_path)

        dialog = _dialog(qtbot, tmp_path)

        group_item = dialog._tree.topLevelItem(0)
        assert group_item.text(1) == format_bytes(3)  # the 3-byte debug.log
        assert "1" in group_item.text(0)  # "1 entries" moved into the label

    def test_a_group_of_only_directories_shows_a_dash(self, qtbot, tmp_path):
        build = tmp_path / "build"
        build.mkdir()
        (build / "artifact.bin").write_text("x" * 5)
        (tmp_path / ".hsyncignore").write_text("build/\n")

        dialog = _dialog(qtbot, tmp_path)

        group_item = next(
            dialog._tree.topLevelItem(index)
            for index in range(dialog._tree.topLevelItemCount())
            if dialog._tree.topLevelItem(index).childCount() == 1
            and dialog._tree.topLevelItem(index).child(0).text(0) == "build/"
        )
        assert group_item.text(1) == "—"

    def test_groups_start_collapsed(self, qtbot, tmp_path):
        self._logs(tmp_path)

        dialog = _dialog(qtbot, tmp_path)

        group_item = dialog._tree.topLevelItem(0)
        assert group_item.childCount() == 1
        assert group_item.isExpanded() is False
        assert group_item.child(0).isHidden() is False

    def test_the_filter_expands_matching_groups(self, qtbot, tmp_path):
        self._logs(tmp_path)
        dialog = _dialog(qtbot, tmp_path)

        dialog._filter.setText("debug")
        assert dialog._tree.topLevelItem(0).isExpanded() is True

        dialog._filter.setText("")
        assert dialog._tree.topLevelItem(0).isExpanded() is False

    def test_the_rule_label_uses_the_bold_delegate_but_plain_display_role(self, qtbot, tmp_path):
        self._logs(tmp_path)

        dialog = _dialog(qtbot, tmp_path)

        assert dialog._tree.itemDelegateForColumn(0) is dialog._label_delegate
        group_item = dialog._tree.topLevelItem(0)
        parts = group_item.data(0, exclusions_dialog_mod._RULE_PARTS_ROLE)
        assert parts[1] == "*.log"  # the bolded token
        assert "".join(parts) == group_item.text(0)

    def test_size_column_is_compact_resizable_and_persisted(
        self, qtbot, tmp_path, _isolated_settings
    ):
        self._logs(tmp_path)

        first = _dialog(qtbot, tmp_path)
        header = first._tree.header()
        assert header.stretchLastSection() is False
        assert header.sectionResizeMode(1) == QHeaderView.ResizeMode.Interactive
        assert header.sectionSize(1) == exclusions_dialog_mod._DEFAULT_SIZE_COL_WIDTH

        header.resizeSection(1, 140)
        first.done(0)
        assert int(_isolated_settings.value(exclusions_dialog_mod._SIZE_COL_WIDTH_KEY)) == 140

        second = _dialog(qtbot, tmp_path)
        assert second._tree.header().sectionSize(1) == 140

    def test_the_bold_delegate_paints_without_error(self, qtbot, tmp_path):
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QPainter, QPixmap
        from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

        self._logs(tmp_path)
        dialog = _dialog(qtbot, tmp_path)
        tree = dialog._tree
        index = tree.indexFromItem(tree.topLevelItem(0), 0)

        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, 240, 20)
        option.font = tree.font()
        option.palette = tree.palette()
        option.widget = tree
        option.state = QStyle.StateFlag.State_Enabled

        pixmap = QPixmap(240, 20)
        painter = QPainter(pixmap)
        try:
            dialog._label_delegate.paint(painter, option, index)
        finally:
            painter.end()
        assert not pixmap.isNull()
