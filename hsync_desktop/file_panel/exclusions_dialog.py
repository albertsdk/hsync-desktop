# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The exclusion report: what the ignore rules keep out, and why.

The file list shows exactly what the sync works on, so an excluded entry is
silently absent. This dialog walks the share with the engine's own matcher and
lists every skipped entry under the rule that skipped it — the GUI counterpart
of ``git check-ignore -v``, because a path alone leaves the reader guessing which
of a dozen patterns fired.

Consumers: the file panel's header menu
(``hsync_desktop/file_panel/panel.py::FilePanel._show_exclusions_dialog``) and the
``.hsyncignore`` editor (``hsync_desktop/settings/hsyncignore_dialog.py``).
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

from hsync_common.format import format_bytes
from hsync_common.ignore import IgnoreMatcher
from PySide6.QtCore import QSettings, Qt, QThread, Signal, Slot
from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG
from hsync_desktop.docs_links import IGNORE_RULES
from hsync_desktop.file_panel.exclusions import ExclusionsReport, rule_label_parts
from hsync_desktop.file_panel.workers import ExclusionScanWorker
from hsync_desktop.i18n import tr
from hsync_desktop.settings.hsyncignore_dialog import HsyncIgnoreEditorDialog
from hsync_desktop.widgets.links import insert_help_link_above

__all__ = ["ExclusionsDialog"]

# Same bounded join as the panel: a walk still running when the dialog closes is
# cancelled, and this is how long the close waits for it to leave its loop.
_THREAD_STOP_WAIT_MS = 5000

# The Size column is a compact, user-resizable column whose width is remembered
# between sessions (the QTreeView last-section stretch would otherwise fill it).
_SIZE_COL_WIDTH_KEY = "exclusions/size_column_width"
_DEFAULT_SIZE_COL_WIDTH = 90
_MIN_SIZE_COL_WIDTH = 60

# Item role holding (prefix, token, suffix) so the delegate can bold only the
# rule pattern; DisplayRole keeps the plain text for tooltips/accessibility.
_RULE_PARTS_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class _RuleLabelDelegate(QStyledItemDelegate):
    """Paint a rule row with only its pattern (or engine name) bold."""

    def paint(self, painter, option, index):
        parts = index.data(_RULE_PARTS_ROLE)
        if not isinstance(parts, tuple) or len(parts) != 3:
            super().paint(painter, option, index)
            return
        prefix, token, suffix = parts

        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        opt.text = ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        normal = QFont(opt.font)
        bold = QFont(opt.font)
        bold.setBold(True)

        painter.save()
        text_rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, opt.widget)
        painter.setClipRect(text_rect)
        painter.setFont(normal)
        metrics = painter.fontMetrics()
        baseline = (
            text_rect.top() + (text_rect.height() + metrics.ascent() - metrics.descent()) // 2
        )
        painter.setPen(opt.palette.color(role))
        x = text_rect.left()
        for text, font in ((prefix, normal), (token, bold), (suffix, normal)):
            painter.setFont(font)
            painter.drawText(x, baseline, text)
            x += painter.fontMetrics().horizontalAdvance(text)
        painter.restore()


class ExclusionsDialog(QDialog):
    """Every excluded entry, grouped by the rule that excluded it."""

    # The rules were edited and reloaded: whoever else lists exclusions (the
    # panel's greyed rows) must rebuild them from the new rules.
    rules_changed = Signal()

    def __init__(
        self,
        base: str,
        matcher: IgnoreMatcher,
        parent: QWidget | None = None,
        *,
        editable: bool = True,
        edit_blocked_tip: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._base = base
        self._matcher = matcher
        # False when the caller already came from the rules editor (a preview of
        # unsaved text): sending the reader back to the editor would drop it.
        self._editable = editable
        # Set when the editor exists but must not be opened right now (a sync is
        # running): the button stays visible, disabled, and says why.
        self._edit_blocked_tip = edit_blocked_tip
        self._thread: QThread | None = None
        self._worker: ExclusionScanWorker | None = None
        # Guards the QSettings write while the saved width is being applied.
        self._restoring_columns = False
        # (group item, [(entry item, lowercase path)]) for the filter.
        self._rows: list[tuple[QTreeWidgetItem, list[tuple[QTreeWidgetItem, str]]]] = []
        self._build_ui()
        self._start_scan()

    # ── UI ────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.setWindowTitle(tr("exclusions.title"))
        self.resize(760, 540)

        layout = QVBoxLayout(self)

        self._lbl_desc = QLabel(tr("exclusions.description"), self)
        self._lbl_desc.setWordWrap(True)
        layout.addWidget(self._lbl_desc)

        self._lbl_summary = QLabel(tr("exclusions.scanning"), self)
        self._lbl_summary.setWordWrap(True)
        layout.addWidget(self._lbl_summary)

        self._filter = QLineEdit(self)
        self._filter.setPlaceholderText(tr("exclusions.filter"))
        self._filter.setClearButtonEnabled(True)
        self._filter.textChanged.connect(self._apply_filter)
        layout.addWidget(self._filter)

        self._tree = QTreeWidget(self)
        self._tree.setColumnCount(2)
        self._tree.setHeaderLabels([tr("exclusions.col_item"), tr("exclusions.col_size")])
        self._tree.setUniformRowHeights(True)
        header = self._tree.header()
        # A QTreeView stretches the last section by default, which would let the
        # Size column fill the view; disable it so the compact width below holds.
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setMinimumSectionSize(_MIN_SIZE_COL_WIDTH)
        self._restore_size_column_width()
        header.sectionResized.connect(self._on_section_resized)
        self._label_delegate = _RuleLabelDelegate(self._tree)
        self._tree.setItemDelegateForColumn(0, self._label_delegate)
        layout.addWidget(self._tree, 1)

        self._lbl_empty = QLabel(tr("exclusions.empty"), self)
        self._lbl_empty.setWordWrap(True)
        self._lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_empty.hide()
        layout.addWidget(self._lbl_empty, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        self._btn_edit = buttons.addButton(
            tr("exclusions.edit_rules"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self._btn_edit.setToolTip(self._edit_blocked_tip or tr("tip.exclusions_edit_rules"))
        self._btn_edit.setVisible(self._editable)
        self._btn_edit.setEnabled(self._edit_blocked_tip is None)
        self._btn_edit.clicked.connect(self._on_edit_rules)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        insert_help_link_above(buttons, "help.open_guide", IGNORE_RULES)

    def _restore_size_column_width(self) -> None:
        """Apply the remembered Size width (clamped) without re-saving it."""
        raw = QSettings(SETTINGS_ORG, SETTINGS_APP).value(
            _SIZE_COL_WIDTH_KEY, _DEFAULT_SIZE_COL_WIDTH
        )
        try:
            width = int(cast("int | str", raw))
        except (TypeError, ValueError):
            width = _DEFAULT_SIZE_COL_WIDTH
        width = max(width, _MIN_SIZE_COL_WIDTH)
        self._restoring_columns = True
        try:
            self._tree.header().resizeSection(1, width)
        finally:
            self._restoring_columns = False

    def _on_section_resized(self, index: int, _old: int, new: int) -> None:
        if index == 1 and not self._restoring_columns:
            self._save_size_width(new)

    def _save_size_width(self, width: int | None = None) -> None:
        if width is None:
            width = self._tree.header().sectionSize(1)
        QSettings(SETTINGS_ORG, SETTINGS_APP).setValue(_SIZE_COL_WIDTH_KEY, int(width))

    # ── Scan lifecycle ────────────────────────────────────────────────────

    def _start_scan(self) -> None:
        """Walk the share again, replacing the current report when it lands."""
        self._lbl_summary.setText(tr("exclusions.scanning"))
        thread = QThread(self)
        worker = ExclusionScanWorker(self._base, self._matcher)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.scanned.connect(self._on_scanned, Qt.ConnectionType.QueuedConnection)
        self._thread = thread
        self._worker = worker
        thread.start()

    def _stop_scan(self) -> None:
        """Cancel and join the walk (a close must never leave a thread running)."""
        thread, worker = self._thread, self._worker
        self._thread = None
        self._worker = None
        if worker is not None:
            worker.cancel()
        if thread is not None:
            thread.quit()
            thread.wait(_THREAD_STOP_WAIT_MS)
            thread.deleteLater()

    @Slot(object)
    def _on_scanned(self, report: ExclusionsReport | None) -> None:
        self._stop_scan()
        if report is None:
            self._lbl_summary.setText(tr("exclusions.failed"))
            return
        self._render(report)

    def done(self, result: int) -> None:
        self._stop_scan()
        self._save_size_width()
        super().done(result)

    # ── Rendering ─────────────────────────────────────────────────────────

    def _render(self, report: ExclusionsReport) -> None:
        """List the report: one top-level item per rule, one child per entry."""
        self._tree.clear()
        self._rows = []
        if report.is_empty:
            self._tree.hide()
            self._lbl_empty.show()
            summary = tr("exclusions.summary_empty")
            if report.cancelled:
                summary = f"{summary} {tr('exclusions.partial')}"
            self._lbl_summary.setText(summary)
            return
        self._lbl_empty.hide()
        self._tree.show()
        for group in report.groups:
            group_item = QTreeWidgetItem(self._tree)
            prefix, token, suffix = rule_label_parts(group.reason)
            # The Size column now carries bytes, so the entry count moves into the
            # normal-weight description; the painted text then matches DisplayRole.
            suffix = f"{suffix} · {tr('exclusions.group_count').format(count=group.count)}"
            group_item.setText(0, f"{prefix}{token}{suffix}")
            group_item.setData(0, _RULE_PARTS_ROLE, (prefix, token, suffix))
            has_file = any(not entry.is_dir for entry in group.entries)
            group_item.setText(1, format_bytes(group.file_bytes) if has_file else "—")
            rows: list[tuple[QTreeWidgetItem, str]] = []
            for entry in group.entries:
                child = QTreeWidgetItem(group_item)
                child.setText(0, entry.path)
                # A directory is reported, not measured: its subtree is
                # excluded with it and was never walked.
                child.setText(1, "—" if entry.is_dir else format_bytes(entry.size))
                rows.append((child, entry.path.casefold()))
            self._rows.append((group_item, rows))
        summary = tr("exclusions.summary").format(
            count=report.entry_count,
            rules=len(report.groups),
            size=format_bytes(report.file_bytes),
        )
        if report.cancelled:
            summary = f"{summary} {tr('exclusions.partial')}"
        self._lbl_summary.setText(summary)
        self._apply_filter(self._filter.text())

    @Slot(str)
    def _apply_filter(self, text: str) -> None:
        """Keep the entries whose path contains *text*, and their rule."""
        query = text.strip().casefold()
        for group_item, rows in self._rows:
            visible = 0
            for child, path in rows:
                matches = not query or query in path
                child.setHidden(not matches)
                visible += 1 if matches else 0
            group_item.setHidden(visible == 0)
            # Groups start collapsed; a live filter expands the ones with hits so
            # the results are reachable, and clears back to collapsed.
            if query and visible:
                group_item.setExpanded(True)
            elif not query:
                group_item.setExpanded(False)

    # ── Rules editor ──────────────────────────────────────────────────────

    def _on_edit_rules(self) -> None:
        """Open the ``.hsyncignore`` editor, then report the saved rules."""
        editor = HsyncIgnoreEditorDialog(Path(self._base), self)
        if editor.exec() != QDialog.DialogCode.Accepted:
            return
        self._matcher.reload()
        self.rules_changed.emit()
        self._start_scan()
