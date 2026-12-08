# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The trash view: restore or empty the files this device deleted (ADR-0056).

The store is client-owned, so the dialog is a thin view: listing, restore and
empty go through ``hsync trash ...`` (``hsync_desktop/engine/cli.py``) and the
dialog only renders the outcome. Both commands take no folder lock, so the view
works while a sync runs. Every call is a subprocess, so it runs off the UI thread
(``hsync_desktop/engine/async_probe.py::AsyncCall``): an empty of a large store
must not freeze the window, and the dialog disables its actions while one is in
flight.

Consumers: ``hsync_desktop/main_window/actions.py::ActionsMixin._show_trash_dialog``.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from hsync_common.format import format_bytes
from hsync_common.protocol.cli_report import TrashListRow
from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.engine import (
    AsyncCall,
    TrashActionResult,
    TrashListResult,
    TrashRestoreAllResult,
)
from hsync_desktop.i18n import tr
from hsync_desktop.widgets.labels import muted_label

__all__ = ["TrashDialog"]

# Row role holding whether the entry's bytes are still in the store (UserRole
# carries the path the client expects back on restore).
_RESTORABLE_ROLE = int(Qt.ItemDataRole.UserRole) + 1


def _deleted_label(stamp: int) -> str:
    """Render a deletion timestamp in the host's locale format."""
    if stamp <= 0:
        return ""
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp))
    except (OSError, ValueError, OverflowError):
        return ""


class TrashDialog(QDialog):
    """List the restorable files, with restore and empty.

    The collaborators are injected so the dialog is testable without a
    subprocess: *load* returns the listing, *restore* takes one path, *empty*
    clears the store and *restore_all* puts the whole folder back in one call
    (``hsync trash restore --all``); without it the bulk button is not offered.
    A refusal is surfaced with the client's own wording.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        load: Callable[[], TrashListResult],
        restore: Callable[[str], TrashActionResult],
        empty: Callable[[], TrashActionResult],
        restore_all: Callable[[], TrashRestoreAllResult] | None = None,
    ) -> None:
        super().__init__(parent)
        self._load = load
        self._restore = restore
        self._empty = empty
        self._restore_all = restore_all
        # One subprocess at a time: the actions are mutually exclusive, and a
        # second call would read a store the first is still changing.
        self._call = AsyncCall(self)
        self._call.done.connect(self._on_done)
        self._after: Callable[[object], None] | None = None
        self._busy = False
        # Status a reload must show once it lands (a restore/empty result).
        self._status_after_reload = ""

        self.setWindowTitle(tr("trash.title"))
        self.resize(640, 420)
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self._lbl_hint = muted_label()
        layout.addWidget(self._lbl_hint)
        # How many files this share's trash holds; matches the rows below (the
        # store-wide figure would count every share and never match the list).
        self._lbl_summary = muted_label()
        layout.addWidget(self._lbl_summary)

        self._table = QTableWidget(0, 3, self)
        self._table.setHorizontalHeaderLabels(
            [tr("trash.col.path"), tr("trash.col.deleted"), tr("trash.col.size")]
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.itemSelectionChanged.connect(self._sync_buttons)
        layout.addWidget(self._table, 1)

        self._lbl_status = QLabel("", self)
        self._lbl_status.setWordWrap(True)
        layout.addWidget(self._lbl_status)

        row = QHBoxLayout()
        self._btn_restore = QPushButton(tr("trash.restore"), self)
        self._btn_restore.clicked.connect(self._on_restore)
        row.addWidget(self._btn_restore)
        # Bulk restore: one client call for the whole list, so a deletion of
        # hundreds of files is not undone one dialog click at a time.
        self._btn_restore_all: QPushButton | None = None
        if self._restore_all is not None:
            self._btn_restore_all = QPushButton(tr("trash.restore_all"), self)
            self._btn_restore_all.clicked.connect(self._on_restore_all)
            row.addWidget(self._btn_restore_all)
        self._btn_empty = QPushButton(tr("trash.empty"), self)
        self._btn_empty.clicked.connect(self._on_empty)
        row.addWidget(self._btn_empty)
        row.addStretch(1)
        layout.addLayout(row)

        self._buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_button = self._buttons.button(QDialogButtonBox.StandardButton.Close)
        close_button.setText(tr("action.close"))
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)

    # ── data ──────────────────────────────────────────────────────────────

    def reload(self) -> None:
        """Refresh the listing off the UI thread (one ``hsync trash list``)."""
        self._start(self._load, self._on_loaded)

    @Slot(object)
    def _on_done(self, result: object) -> None:
        """Run the callback the in-flight call was started with."""
        self._busy = False
        # Drop the "Loading…" line: every handler says what happened next, and a
        # refusal that only raises a box would otherwise leave it behind.
        self._lbl_status.setText("")
        after = self._after
        self._after = None
        if after is not None:
            after(result)

    def _start(self, job: Callable[[], object], after: Callable[[object], None]) -> None:
        """Run *job* off the UI thread, then *after* on it."""
        self._after = after
        self._busy = True
        self._lbl_status.setText(tr("app.loading"))
        self._sync_buttons()
        self._call.start(job)

    def _on_loaded(self, result: object) -> None:
        """Render the client's listing (or its refusal)."""
        if not isinstance(result, TrashListResult):
            result = TrashListResult(ok=False)
        self._table.setRowCount(0)
        if not result.ok:
            self._status_after_reload = ""
            self._lbl_summary.setText("")
            self._lbl_hint.setText(tr("trash.list_failed"))
            self._lbl_status.setText(result.message)
            self._sync_buttons()
            return
        self._render_summary(result.entries)
        self._lbl_hint.setText(tr("trash.empty_state") if not result.entries else tr("trash.hint"))
        for entry in result.entries:
            row = self._table.rowCount()
            self._table.insertRow(row)
            # The store can keep a record whose bytes are gone (a crash or a
            # hand-edit): say so on the row and make it unselectable for restore.
            label = (
                entry.path
                if entry.payload_present
                else f"{entry.path}  ({tr('trash.not_restorable')})"
            )
            path_item = QTableWidgetItem(label)
            path_item.setData(Qt.ItemDataRole.UserRole, entry.path)
            path_item.setData(_RESTORABLE_ROLE, entry.payload_present)
            if not entry.payload_present:
                path_item.setToolTip(tr("trash.not_restorable_tip"))
            self._table.setItem(row, 0, path_item)
            self._table.setItem(row, 1, QTableWidgetItem(_deleted_label(entry.deleted_at)))
            size_item = QTableWidgetItem(format_bytes(entry.size))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(row, 2, size_item)
        self._lbl_status.setText(self._status_after_reload)
        self._status_after_reload = ""
        self._sync_buttons()

    def _render_summary(self, entries: tuple[TrashListRow, ...]) -> None:
        """Count the files *this share's* trash holds (the rows shown)."""
        self._lbl_summary.setText(
            "" if not entries else tr("trash.summary").format(count=len(entries))
        )

    def selected_path(self) -> str:
        """Path of the selected row, or ``""`` when nothing is selected."""
        model = self._table.selectionModel()
        rows = model.selectedRows() if model is not None else []
        if not rows:
            return ""
        item = self._table.item(rows[0].row(), 0)
        return str(item.data(Qt.ItemDataRole.UserRole) or "") if item is not None else ""

    def _sync_buttons(self) -> None:
        idle = not self._busy
        self._btn_restore.setEnabled(idle and self._selected_restorable())
        if self._btn_restore_all is not None:
            self._btn_restore_all.setEnabled(idle and self._restorable_rows() > 0)
        self._btn_empty.setEnabled(idle and self._table.rowCount() > 0)

    def _restorable_rows(self) -> int:
        """How many listed entries still have their bytes in the store."""
        total = 0
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            if item is not None and bool(item.data(_RESTORABLE_ROLE)):
                total += 1
        return total

    def _selected_restorable(self) -> bool:
        """True when a row is selected and its bytes are still in the store."""
        model = self._table.selectionModel()
        rows = model.selectedRows() if model is not None else []
        if not rows:
            return False
        item = self._table.item(rows[0].row(), 0)
        return bool(item.data(_RESTORABLE_ROLE)) if item is not None else False

    # ── actions ───────────────────────────────────────────────────────────

    def _on_restore(self) -> None:
        path = self.selected_path()
        if not path or self._busy:
            return
        self._start(lambda: self._restore(path), lambda result: self._on_restored(path, result))

    def _on_restored(self, path: str, result: object) -> None:
        if isinstance(result, TrashActionResult) and result.ok:
            # Reload first: it clears the status line.
            self._status_after_reload = tr("trash.restored").format(path=path)
            self.reload()
            return
        message = result.message if isinstance(result, TrashActionResult) else ""
        QMessageBox.warning(
            self,
            tr("notif.error"),
            message or tr("trash.restore_failed").format(path=path),
        )
        self._sync_buttons()

    def _on_restore_all(self) -> None:
        if self._restore_all is None or self._restorable_rows() == 0 or self._busy:
            return
        self._start(self._restore_all, self._on_restored_all)

    def _on_restored_all(self, result: object) -> None:
        if not isinstance(result, TrashRestoreAllResult):
            result = TrashRestoreAllResult(ok=False)
        # Reload first: it clears the status line and drops the rows that came
        # back, so what stays listed is exactly what did not.
        left = result.skipped + result.failed
        if result.restored and left:
            text = tr("trash.restore_all_partial").format(restored=result.restored, left=left)
        elif result.restored:
            text = tr("trash.restore_all_done").format(restored=result.restored)
        else:
            text = tr("trash.restore_all_none")
        self._status_after_reload = text
        self.reload()
        if not result.ok and not result.restored:
            QMessageBox.warning(
                self,
                tr("notif.error"),
                result.message or tr("trash.restore_all_none"),
            )

    def _on_empty(self) -> None:
        if self._table.rowCount() == 0 or self._busy:
            return
        answer = QMessageBox.question(
            self,
            tr("trash.confirm_empty_title"),
            tr("trash.confirm_empty"),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._start(self._empty, self._on_emptied)

    def _on_emptied(self, result: object) -> None:
        if not isinstance(result, TrashActionResult) or not result.ok:
            message = result.message if isinstance(result, TrashActionResult) else ""
            QMessageBox.warning(self, tr("notif.error"), message or tr("trash.list_failed"))
            self._sync_buttons()
            return
        # Show the client's counts through our own localized wording: its stdout
        # ("Removed N entries, M B freed") is English-only.
        self._status_after_reload = tr("trash.empty_done").format(
            removed=result.removed, freed=format_bytes(result.freed)
        )
        self.reload()
