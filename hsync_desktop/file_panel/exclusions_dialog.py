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

from hsync_common.format import format_bytes
from hsync_common.ignore import IgnoreMatcher
from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.docs_links import IGNORE_RULES
from hsync_desktop.file_panel.exclusions import ExclusionsReport, rule_label
from hsync_desktop.file_panel.workers import ExclusionScanWorker
from hsync_desktop.i18n import tr
from hsync_desktop.settings.hsyncignore_dialog import HsyncIgnoreEditorDialog
from hsync_desktop.widgets.links import insert_help_link_above

__all__ = ["ExclusionsDialog"]

# Same bounded join as the panel: a walk still running when the dialog closes is
# cancelled, and this is how long the close waits for it to leave its loop.
_THREAD_STOP_WAIT_MS = 5000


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
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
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
            group_item.setText(0, rule_label(group.reason))
            group_item.setText(1, tr("exclusions.group_count").format(count=group.count))
            rows: list[tuple[QTreeWidgetItem, str]] = []
            for entry in group.entries:
                child = QTreeWidgetItem(group_item)
                child.setText(0, entry.path)
                # A directory is reported, not measured: its subtree is
                # excluded with it and was never walked.
                child.setText(1, "—" if entry.is_dir else format_bytes(entry.size))
                rows.append((child, entry.path.casefold()))
            group_item.setExpanded(True)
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

    # ── Rules editor ──────────────────────────────────────────────────────

    def _on_edit_rules(self) -> None:
        """Open the ``.hsyncignore`` editor, then report the saved rules."""
        editor = HsyncIgnoreEditorDialog(Path(self._base), self)
        if editor.exec() != QDialog.DialogCode.Accepted:
            return
        self._matcher.reload()
        self.rules_changed.emit()
        self._start_scan()
