# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Sortable transfer table with hierarchical folder navigation."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from collections.abc import Collection, Iterable, Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from time import time

from hsync_common.format import format_bytes, format_duration
from hsync_common.ignore import IgnoreMatcher
from hsync_common.time_utils import SECONDS_PER_DAY
from PySide6.QtCore import (
    QAbstractTableModel,
    QByteArray,
    QItemSelectionModel,
    QModelIndex,
    QMutex,
    QMutexLocker,
    QPersistentModelIndex,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QHideEvent,
    QIcon,
    QKeyEvent,
    QPainter,
    QPalette,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHeaderView,
    QMenu,
    QMessageBox,
    QTableView,
    QWidget,
)

from hsync_desktop.app_settings import app_settings
from hsync_desktop.date_format import format_mtime, format_time
from hsync_desktop.engine import AsyncCall, TrashAddResult, find_hsync_binary, trash_add
from hsync_desktop.file_panel.delegates import ProgressBarDelegate, progress_text
from hsync_desktop.file_panel.dialogs import _confirm_dialog
from hsync_desktop.file_panel.exclusions import rule_label
from hsync_desktop.file_panel.filter import is_synced_entry
from hsync_desktop.file_panel.import_ops import target_rel_dir, validate_sources
from hsync_desktop.file_panel.models import (
    _NO_PROGRESS_STATUSES,
    DIR_BOTH,
    DIR_DELETE,
    DIR_DOWN,
    DIR_NONE,
    DIR_RENAME,
    DIR_UP,
    IN_FLIGHT_STALE_SECONDS,
    IN_FLIGHT_STATUSES,
    RESTING_STATUSES,
    STATUS_COLORS,
    STATUS_COLORS_DARK,
    STATUS_TEXT_KEYS,
    TRANSFER_WORK_STATUSES,
    AttemptState,
    DeviceRates,
    FileTransfer,
    FolderRateMeter,
    FolderWork,
    TransferStatus,
    clamp_upload_progress,
)
from hsync_desktop.file_panel.utils import (
    _COLUMN_KEYS,
    COL_ETA,
    COL_MODIFIED,
    COL_NAME,
    COL_PROGRESS,
    COL_SIZE,
    COL_SPEED,
    COL_STATUS,
    COL_TYPE,
    _classify_file,
    folder_count_text,
)
from hsync_desktop.i18n import tr
from hsync_desktop.icons import icon as get_icon
from hsync_desktop.settings.cli_args import get_deletion_policy
from hsync_desktop.subprocess_utils import no_console_kwargs
from hsync_desktop.widgets.name_dialog import ask_name
from hsync_desktop.widgets.open_path import open_local_path

# Folder aggregation status priority (lower wins) and the matching i18n keys.
# Activity outranks a failure: one failed child must not hide the transfers under
# way, and the folder names the failure beside them (``_row_status``).
_STATUS_PRIORITY = {
    TransferStatus.ERROR: 2,
    TransferStatus.DOWNLOADING: 1,
    TransferStatus.UPLOADING: 1,
    # A queued/transferring child is activity too: without these a folder of
    # pending transfers read "Local" while the table showed it moving.
    TransferStatus.QUEUED: 1,
    TransferStatus.TRANSFERRING: 1,
    TransferStatus.TO_DOWNLOAD: 3,
    TransferStatus.TO_UPLOAD: 3,
    TransferStatus.TO_DELETE: 3,
    TransferStatus.TO_RENAME: 3,
    # Nothing is moving, but the path is not settled either: a folder holding
    # one is still "to sync".
    TransferStatus.DEFERRED: 3,
    TransferStatus.COMPLETED: 4,
    TransferStatus.SYNCED: 5,
    TransferStatus.LOCAL: 6,
}
# Priorities the folder aggregation and the row renderers compare against.
_PRIORITY_ACTIVE = 1
_PRIORITY_LOCAL = 6
_PRIORITY_NONE = 100  # no child contributed a status yet
# Engine status verdict -> (row status, direction glyph). The remote delete
# (``to_delete_remote``) is a different act from a local one and shows no arrow.
_VERDICTS = {
    "synced": (TransferStatus.SYNCED, DIR_NONE),
    "to_download": (TransferStatus.TO_DOWNLOAD, DIR_DOWN),
    "to_upload": (TransferStatus.TO_UPLOAD, DIR_UP),
    "to_delete": (TransferStatus.TO_DELETE, DIR_DELETE),
    "to_delete_remote": (TransferStatus.TO_DELETE, DIR_NONE),
    "to_rename": (TransferStatus.TO_RENAME, DIR_RENAME),
    "to_download_blocked": (TransferStatus.TO_DOWNLOAD_BLOCKED, DIR_NONE),
    "to_upload_blocked": (TransferStatus.TO_UPLOAD_BLOCKED, DIR_NONE),
}
_FOLDER_STATUS_KEYS = {
    1: "folder.status.syncing",
    2: "folder.status.error",
    3: "folder.status.to_sync",
    4: "folder.status.completed",
    5: "folder.status.synced",
    6: "folder.status.local",
}
_PRIORITY_TO_STATUS = {
    1: TransferStatus.DOWNLOADING,
    2: TransferStatus.ERROR,
    3: TransferStatus.TO_DOWNLOAD,
    4: TransferStatus.COMPLETED,
    5: TransferStatus.SYNCED,
    6: TransferStatus.LOCAL,
}
_PLANNED_OP_LABELS = (
    (TransferStatus.TO_UPLOAD, "detail.to_upload"),
    (TransferStatus.TO_DOWNLOAD, "detail.to_download"),
    (TransferStatus.TO_DELETE, "detail.to_delete"),
    (TransferStatus.TO_RENAME, "detail.to_rename"),
)
_ACTIVE_COUNT_LABELS = (
    ("sending", "detail.uploading"),
    ("receiving", "detail.downloading"),
    ("errors", "status.error"),
)
# Planned (not-yet-started) statuses a comparison pass reports. They must never
# downgrade a row that is actively transferring: flipping ``UPLOADING`` to
# ``TO_UPLOAD`` hides the ETA (``speed_bps`` needs an in-flight status) while the
# progress bar keeps rendering (``TO_UPLOAD`` is not a no-progress status), and a
# serve that then aborts leaves that mismatched row visible. Only a terminal
# event ends an in-flight row (``transfer`` → synced, ``transfer_failed`` → error).
_PLANNED_STATUSES = {
    TransferStatus.TO_DOWNLOAD,
    TransferStatus.TO_UPLOAD,
    TransferStatus.TO_DELETE,
    TransferStatus.TO_RENAME,
}
# A row that already reached one of these holds the outcome of a finished
# transfer. A progress sample that arrives afterwards (the peer echoes progress
# asynchronously from the upload commit, over a relay it can trail the terminal
# event) must not restart it into a new in-flight row and strand it at the
# upload cap. Only a sample of another attempt reopens it: a live re-transfer (an
# edit, a second device pulling the file) is announced by no plan, so its
# ``transfer_id`` is what tells it from a trailing sample. ``ERROR`` is
# deliberately absent: a retry's progress must clear the row.
_SETTLED_STATUSES = {
    TransferStatus.SYNCED,
    TransferStatus.COMPLETED,
    TransferStatus.DELETED,
}
# Statuses in which the engine still owns the path: a user rename, move or
# delete would race a running or planned transfer (a finished download would
# recreate the renamed-away entry, a tombstone and an in-flight apply fight for
# ordering, a source rename aborts an upload). The context menu keeps the
# destructive actions disabled for these rows and for folders that contain one.
_BUSY_STATUSES = {
    TransferStatus.TO_DOWNLOAD,
    TransferStatus.TO_UPLOAD,
    TransferStatus.TO_DELETE,
    TransferStatus.TO_RENAME,
    TransferStatus.DOWNLOADING,
    TransferStatus.UPLOADING,
    TransferStatus.QUEUED,
    TransferStatus.TRANSFERRING,
    TransferStatus.DELETED,
    # The engine holds the path for a scheduled retry, so a user move or delete
    # would race an attempt that is already armed.
    TransferStatus.DEFERRED,
}

# Statuses in which the entry is not a complete local file on disk: a download
# commits at the end and a DELETED row is already gone, so read-only actions
# that need the actual file (Copy to) have nothing to work with.
_UNMATERIALIZED_STATUSES = {
    TransferStatus.TO_DOWNLOAD,
    TransferStatus.DOWNLOADING,
    TransferStatus.DELETED,
    TransferStatus.DEFERRED,
}

# Rows a rescan of the disk cannot bring back, because their file is not there yet.
_ABSENT_PLANNED_STATUSES = _UNMATERIALIZED_STATUSES - {TransferStatus.DELETED}

# Completed attempts whose trailing samples are still recognised. It only has to
# outlast the peer's echo, which trails the terminal event by moments.
_ENDED_TRANSFERS_MAX = 4096

# Minimum width a data column keeps when fitted, restored or dragged, in px. It
# is also the header's global minimum section size, so Qt enforces the floor on
# an interactive drag.
_MIN_COLUMN_WIDTH = 48
# Readable floor for the Name column, in px. Name is sized to the leftover
# width but never below this: when the viewport cannot hold it the column keeps
# the floor and the horizontal scrollbar reports the shortage. A Qt ``Stretch``
# section would instead be crushed to the global minimum section size with no
# scroll range, so the leftover width is applied by ``_stretch_name_column``.
_MIN_NAME_WIDTH = 320
# A profile that never saved column widths has no layout to honour, so the very
# first launch reserves a roomier Name column (the window fit widens the window
# to fit it). Once the widths are persisted the standard floor applies again:
# from then on the saved layout is the user's choice.
_MIN_NAME_FIRST_RUN = 460

# Idle time after the last column adjustment before the layout is persisted.
_STATE_SAVE_DELAY_MS = 300

# A rename can reach the UI as a `deleted` event followed, a moment later, by the
# correlated `rename` (watcher/sync ordering is not guaranteed). Hold the deleted
# marker briefly so the pair reads as one rename on screen instead of a
# delete-then-reappear flash; a genuine delete still shows the marker after it.
_DELETE_DISPLAY_GRACE_MS = 1500
# How long the deleted marker stays visible before the row is removed.
_DELETED_MARKER_MS = 1500

# Data columns whose width is fitted to the content once (Name is sized to the
# leftover width, Progress keeps its explicit default width).
# Rows that describe what the sync skips: greyed on every cell, not only Status.
_MUTED_ROW_STATUSES = frozenset(
    {
        TransferStatus.EXCLUDED,
        TransferStatus.TO_DOWNLOAD_BLOCKED,
        TransferStatus.TO_UPLOAD_BLOCKED,
    }
)

_FITTED_COLUMNS = (COL_SIZE, COL_TYPE, COL_MODIFIED, COL_STATUS, COL_ETA, COL_SPEED)

# Statuses a row passes through in an ordinary cycle. The Status column is never
# narrower than the widest of them, so a classification arriving after the
# widths were fitted (on a list that still read "Local") is not elided to
# "To …". The rarer, longer labels (deferred, blocked, excluded, the offline
# "synced") may still elide: their cells carry the full text as a tooltip.
_STATUS_FLOOR_STATUSES = (
    TransferStatus.LOCAL,
    TransferStatus.SYNCED,
    TransferStatus.TO_DOWNLOAD,
    TransferStatus.TO_UPLOAD,
    TransferStatus.TO_DELETE,
    TransferStatus.TO_RENAME,
    TransferStatus.DOWNLOADING,
    TransferStatus.UPLOADING,
    TransferStatus.DELETED,
    TransferStatus.QUEUED,
    TransferStatus.TRANSFERRING,
    TransferStatus.COMPLETED,
    TransferStatus.ERROR,
)
# Horizontal room around a cell's text (item margins plus the focus frame), px.
_CELL_TEXT_PADDING = 16
# The row icon is the file type; the operation glyph gets its own slot after
# it, so the type icons stay aligned whether or not the row has an operation.
_TABLE_ICON_PX = 16
_OP_GLYPH_PX = 12
# Cache key for the share-wide pending list (a NUL never appears in a path).
_PENDING_SCOPE_CACHE_KEY = "\x00pending"

# ``data()`` runs for every visible cell and role on each repaint: the roles are
# bound once instead of two attribute lookups per comparison, and the numeric
# alignment is computed once instead of a Python-level ``Flag.__or__`` per cell.
_DISPLAY_ROLE = Qt.ItemDataRole.DisplayRole
_DECORATION_ROLE = Qt.ItemDataRole.DecorationRole
_TEXT_ALIGNMENT_ROLE = Qt.ItemDataRole.TextAlignmentRole
_USER_ROLE = Qt.ItemDataRole.UserRole
_ACCESSIBLE_TEXT_ROLE = Qt.ItemDataRole.AccessibleTextRole
_FOREGROUND_ROLE = Qt.ItemDataRole.ForegroundRole
_FONT_ROLE = Qt.ItemDataRole.FontRole
_TOOLTIP_ROLE = Qt.ItemDataRole.ToolTipRole
_RIGHT_ALIGNMENT = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
_LEFT_ALIGNMENT = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
_CENTER_ALIGNMENT = int(Qt.AlignmentFlag.AlignCenter)
# Miss marker for a status palette lookup (a palette value may be anything).
_NO_COLOUR = object()


def _folder_status_key(status_priority: int, sending: int, receiving: int) -> str:
    """Status label for a folder, naming the direction when it is unambiguous.

    A neutral "Syncing" hides whether the folder is being sent or received, which
    is exactly what a user watching a folder sync needs to know. The direction is
    used only while the folder is actually transferring; every other
    priority keeps its own label.
    """
    if status_priority == _PRIORITY_ACTIVE:
        if sending and receiving:
            return "folder.status.syncing_both"
        if sending:
            return "folder.status.sending"
        if receiving:
            return "folder.status.receiving"
    return _FOLDER_STATUS_KEYS.get(status_priority, "folder.status.local")


def selection_subdir(filepath: str) -> str:
    """Bucket-relative folder a scoped Send/Receive on *filepath* covers.

    A folder maps to itself, a file to its containing folder (the engine scopes a
    one-shot run with ``--subdir``, never a single file). Kept here so the table
    (which decides whether a multi-selection is homogeneous) and the window
    (which builds the run) cannot disagree.
    """
    path = filepath.strip("/")
    if filepath.endswith("/"):
        return path
    return os.path.dirname(path)


def row_is_change(transfer: FileTransfer | None) -> bool:
    """Whether a row carries work the user still has to see.

    One definition serves the pending list and the count next to its button, so
    the button can never disagree with the list it controls.
    """
    return transfer is not None and transfer.status not in RESTING_STATUSES


class FileTransferModel(QAbstractTableModel):
    """Row data for :class:`FileTransferTable`, rendered on demand.

    The view computes one ``(display_name, transfer, folder_data)`` entry per
    visible folder/file and hands the list over with :meth:`set_rows`; cells are
    produced through ``data()`` roles instead of retained ``QTableWidgetItem``
    objects. That removes the per-cell item duplicate, lets the view virtualize
    its rows, and makes a single changed value repaint without a full rebuild.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[str, FileTransfer | None, dict]] = []
        # Every row the view handed over, before the text filter: filtering is a
        # pure view concern, so it never re-reads the disk.
        self._rows_all: list[tuple[str, FileTransfer | None, dict]] = []
        # Case-folded name filter, empty when the field is closed/cleared.
        self._text_filter = ""
        # Share-wide pending list instead of the folder browser (see
        # ``set_pending_scope``); the folder to return to is remembered.
        self._connected = False
        self._default_text_color = QColor()
        self._status_palette: dict = STATUS_COLORS
        self._direction_font: QFont | None = None
        # Composed Name-cell icons, keyed by type icon, glyph, colour and font.
        self._row_icon_cache: dict[tuple[str, str, str, str], QIcon] = {}
        # ``None`` keeps the natural folders-first order produced by the view;
        # a column/order is set only when the user sorts by a header.
        self._sort_column: int | None = None
        self._sort_order = Qt.SortOrder.AscendingOrder
        # When the rows were last compared with the remote (epoch seconds).
        # ``None`` means this session never completed a comparison.
        self._verified_at: float | None = None

    # ── Population ────────────────────────────────────────────────────────

    def set_rows(
        self,
        rows: list[tuple[str, FileTransfer | None, dict]],
        *,
        connected: bool,
        default_text_color: QColor,
        status_palette: dict,
        direction_font: QFont | None,
        verified_at: float | None = None,
    ) -> None:
        """Replace every row, re-applying the current user sort if any."""
        self.beginResetModel()
        self._connected = connected
        self._default_text_color = default_text_color
        self._status_palette = status_palette
        self._row_icon_cache.clear()
        self._direction_font = direction_font
        self._verified_at = verified_at if verified_at is not None else self._verified_at
        self._rows_all = self._sorted(rows)
        self._rows = self._filtered(self._rows_all)
        self.endResetModel()

    @property
    def text_filter(self) -> str:
        """The case-folded name filter currently applied (empty when off)."""
        return self._text_filter

    def set_text_filter(self, text: str) -> None:
        """Filter the visible rows by display name (case-insensitive substring).

        A pure view concern: it never re-reads the disk.
        """
        needle = text.strip().casefold()
        if needle == self._text_filter:
            return
        self._text_filter = needle
        self._refilter()

    def _refilter(self) -> None:
        self.beginResetModel()
        self._rows = self._filtered(self._rows_all)
        self.endResetModel()

    def _filtered(
        self, rows: list[tuple[str, FileTransfer | None, dict]]
    ) -> list[tuple[str, FileTransfer | None, dict]]:
        if not self._text_filter:
            return rows
        needle = self._text_filter
        return [row for row in rows if needle in row[0].casefold()]

    def clear_sort(self) -> None:
        """Drop the user sort so the view keeps the natural folders-first order."""
        self._sort_column = None

    def retranslate(self) -> None:
        """Re-emit the header after a language change (even with no rows)."""
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)

    def set_direction_font(self, font: QFont) -> None:
        self._direction_font = font
        self._row_icon_cache.clear()
        if self._rows:
            # The glyph lives in the Name cell's icon.
            self.dataChanged.emit(
                self.index(0, COL_NAME),
                self.index(len(self._rows) - 1, COL_NAME),
                [Qt.ItemDataRole.DecorationRole],
            )

    def rows(self) -> list[tuple[str, FileTransfer | None, dict]]:
        return self._rows

    def display_name(self, row: int) -> str | None:
        if 0 <= row < len(self._rows):
            return self._rows[row][0]
        return None

    # ── QAbstractTableModel ───────────────────────────────────────────────

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(_COLUMN_KEYS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            key = _COLUMN_KEYS[section]
            return tr(key) if key else ""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.TextAlignmentRole:
            # The header sits over its column's values; native styles
            # (windows11) centre it otherwise. Progress is a bar across the
            # cell, so its title is centred, which also keeps it apart from
            # the right-aligned Modified next to it.
            if section == COL_PROGRESS:
                return _CENTER_ALIGNMENT
            return self._alignment(section) or _LEFT_ALIGNMENT
        return None

    def data(self, index: QModelIndex | QPersistentModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        display_name, transfer, folder_data = self._rows[row]
        is_folder = transfer is None or transfer.filepath.endswith("/")

        if role == _DISPLAY_ROLE:
            return self._display_value(display_name, transfer, folder_data, is_folder, col)
        if role == _DECORATION_ROLE:
            return self._row_icon(transfer, folder_data, is_folder) if col == COL_NAME else None
        if role == _TEXT_ALIGNMENT_ROLE:
            return self._alignment(col)
        if role == _USER_ROLE:
            return (
                self._row_progress(transfer, folder_data, is_folder)
                if col == COL_PROGRESS
                else None
            )
        if role == _ACCESSIBLE_TEXT_ROLE and col == COL_PROGRESS:
            # The bar is painted, not displayed: give a screen reader the number.
            progress = self._row_progress(transfer, folder_data, is_folder)
            return progress_text(progress) if progress >= 0 else ""
        if role == _FOREGROUND_ROLE:
            return self._foreground(transfer, folder_data, is_folder, col)
        if role == _FONT_ROLE:
            return None
        if role == _TOOLTIP_ROLE:
            return self._tooltip(transfer, folder_data, is_folder, col)
        return None

    def flags(self, index: QModelIndex | QPersistentModelIndex) -> Qt.ItemFlag:
        """Rows the ignore rules exclude are display-only.

        Every action (send, receive, rename, trash, copy) is built from the
        selected rows, and an excluded entry is none of those: it describes what
        the sync skips. Keeping it out of the selection is what guarantees no
        surface can act on it.
        """
        flags = super().flags(index)
        if index.isValid():
            transfer = self._rows[index.row()][1]
            if transfer is not None and transfer.status in _MUTED_ROW_STATUSES:
                flags &= ~Qt.ItemFlag.ItemIsSelectable
        return flags

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_column = column
        self._sort_order = order
        self.beginResetModel()
        self._rows = self._sorted(self._rows)
        self.endResetModel()

    # ── Rendering helpers ─────────────────────────────────────────────────

    def _sorted(self, rows: list[tuple[str, FileTransfer | None, dict]]):
        """Apply the recorded sort with a per-column key.

        The key is the column's **value**, never its display text: a formatted
        string sorts lexicographically ("9.5 MB" > "10.0 MB") and the progress
        column has no display text at all (the bar is drawn from ``UserRole``),
        so a text sort there is a no-op. Text columns keep the display string;
        rows without a value sort first ascending.
        """
        if self._sort_column is None:
            return rows
        column = self._sort_column
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        return sorted(rows, key=lambda item: self._sort_key(item, column), reverse=reverse)

    def _sort_key(
        self, item: tuple[str, FileTransfer | None, dict], column: int
    ) -> int | float | str:
        """Comparable sort key for one row in ``column`` (numeric where it matters)."""
        name, transfer, folder_data = item
        is_folder = transfer is None or transfer.filepath.endswith("/")
        if column == COL_PROGRESS:
            return self._row_progress(transfer, folder_data, is_folder)
        if column == COL_SIZE:
            # A folder row shows its on-disk size (``_display_value``).
            if is_folder:
                return folder_data.get("size_bytes", 0) if folder_data else 0
            return transfer.size if transfer else 0
        if column == COL_MODIFIED:
            if folder_data:
                return folder_data.get("mtime", 0.0)
            return transfer.mtime if transfer else 0.0
        if column == COL_ETA:
            eta = self._row_eta(transfer, folder_data, is_folder)
            return eta if eta is not None else -1.0
        if column == COL_SPEED:
            if is_folder:
                return (folder_data.get("speed") or 0.0) if folder_data else 0.0
            return (transfer.speed_bps or 0.0) if transfer else 0.0
        value = self._display_value(name, transfer, folder_data, is_folder, column)
        return "" if value is None else str(value)

    def _display_value(
        self,
        display_name: str,
        transfer: FileTransfer | None,
        folder_data: dict | None,
        is_folder: bool,
        col: int,
    ) -> str:
        if col == COL_PROGRESS:
            return ""
        if col == COL_NAME:
            return display_name
        if col == COL_TYPE:
            if is_folder:
                return tr("ftype.folder")
            return tr(_classify_file(transfer.filepath)[1]) if transfer else ""
        if col == COL_SIZE:
            if is_folder:
                # The Size column reads bytes like a file row; the item count
                # belongs in the tooltip/properties. A folder with no known files
                # has no meaningful size yet.
                if not folder_data or folder_data.get("count", 0) <= 0:
                    return "—"
                return format_bytes(folder_data.get("size_bytes", 0))
            if transfer:
                return format_bytes(transfer.size)
            return ""
        if col == COL_MODIFIED:
            return format_mtime(self._row_mtime(transfer, folder_data))
        if col == COL_ETA:
            return format_duration(self._row_eta(transfer, folder_data, is_folder), style="compact")
        if col == COL_STATUS:
            return self._row_status(transfer, folder_data, is_folder)[0]
        if col == COL_SPEED:
            rate = self._row_speed(transfer, folder_data, is_folder)
            return f"{format_bytes(rate)}/s" if rate else ""
        return ""

    @staticmethod
    def _direction_text(
        transfer: FileTransfer | None,
        is_folder: bool,
        folder_data: dict | None = None,
    ) -> str:
        """Arrow for the row: the file's own, or the folder's aggregate.

        A folder cannot have one direction of its own, but while its children are
        moving it can: ``↑`` all sending, ``↓`` all receiving, ``↕`` both. Empty at
        rest — the dash placeholder is noise in a dense column and the Status
        column already carries the state.
        """
        if is_folder:
            sending = (folder_data or {}).get("sending", 0)
            receiving = (folder_data or {}).get("receiving", 0)
            if sending and receiving:
                return DIR_BOTH
            if sending:
                return DIR_UP
            if receiving:
                return DIR_DOWN
            return ""
        if transfer is None or transfer.direction in ("", "—"):
            return ""
        return transfer.direction

    def _row_icon(
        self,
        transfer: FileTransfer | None,
        folder_data: dict | None,
        is_folder: bool,
    ) -> QIcon:
        """File-type icon with the operation glyph beside it.

        The operation is a property of the row, like the type: keeping it in the
        same slot is what lets the Operation column stay opt-in. Rows without an
        operation keep the slot empty instead of drawing a placeholder, so every
        file icon is aligned at the column's left edge.
        """
        base = "folder" if (is_folder or transfer is None) else _classify_file(transfer.filepath)[0]
        glyph = self._direction_text(transfer, is_folder, folder_data)
        # The operation glyph is a status cue: it keeps the status colour.
        colour = self._status_colour(transfer, folder_data, is_folder)
        font = self._direction_font or QApplication.font()
        key = (base, glyph, colour.name(), font.key())
        cached = self._row_icon_cache.get(key)
        if cached is not None:
            return cached

        canvas = QPixmap(_TABLE_ICON_PX + _OP_GLYPH_PX, _TABLE_ICON_PX)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        try:
            painter.drawPixmap(0, 0, get_icon(base).pixmap(_TABLE_ICON_PX, _TABLE_ICON_PX))
            if glyph:
                painter.setFont(font)
                painter.setPen(colour)
                painter.drawText(
                    QRect(_TABLE_ICON_PX, 0, _OP_GLYPH_PX, _TABLE_ICON_PX),
                    Qt.AlignmentFlag.AlignCenter,
                    glyph,
                )
        finally:
            painter.end()
        icon = QIcon(canvas)
        self._row_icon_cache[key] = icon
        return icon

    @staticmethod
    def _alignment(col: int) -> int | None:
        if col in (COL_SIZE, COL_MODIFIED, COL_ETA, COL_SPEED):
            return _RIGHT_ALIGNMENT
        return None

    def _foreground(
        self,
        transfer: FileTransfer | None,
        folder_data: dict | None,
        is_folder: bool,
        col: int,
    ) -> QColor:
        """The status colour on the Status column; the theme's text elsewhere.

        A whole row in the status colour made the list a wall of colour; the
        Status cell carries it, next to its own wording. Information rows the
        user cannot act on (excluded, direction-blocked) stay muted end to end.
        """
        if col == COL_STATUS:
            return self._status_colour(transfer, folder_data, is_folder)
        _, status = self._row_status(transfer, folder_data, is_folder)
        if status in _MUTED_ROW_STATUSES:
            return self._palette_colour(status)
        return self._default_text_color

    def _status_colour(
        self, transfer: FileTransfer | None, folder_data: dict | None, is_folder: bool
    ) -> QColor:
        _, status = self._row_status(transfer, folder_data, is_folder)
        # "Local" is the resting state, not a status: only grey it while a
        # connection can compare the file.
        if status is TransferStatus.LOCAL and not self._connected:
            return self._default_text_color
        if self._synced_is_stale(status):
            return self._palette_colour(TransferStatus.LOCAL)
        return self._palette_colour(status)

    def _palette_colour(self, status: TransferStatus) -> QColor:
        """The palette colour of *status*, grey when the palette has none.

        The fallback is built only on a miss (``dict.get``'s default argument
        allocated a ``QColor`` on every cell paint) and is a fresh object each
        time, as before.
        """
        colour = self._status_palette.get(status, _NO_COLOUR)
        return QColor(128, 128, 128) if colour is _NO_COLOUR else colour

    def _tooltip(
        self,
        transfer: FileTransfer | None,
        folder_data: dict | None,
        is_folder: bool,
        col: int,
    ) -> str | None:
        if transfer is not None and transfer.status is TransferStatus.EXCLUDED:
            # The rule is the whole point of the row: name it, on every cell.
            return rule_label(transfer.exclusion) if transfer.exclusion else None
        if transfer is not None and transfer.status in (
            TransferStatus.TO_DOWNLOAD_BLOCKED,
            TransferStatus.TO_UPLOAD_BLOCKED,
        ):
            # Say why this transfer is not applied on every cell.
            return tr(STATUS_TEXT_KEYS[transfer.status])
        if col == COL_STATUS and self._synced_is_stale(
            self._row_status(transfer, folder_data, is_folder)[1]
        ):
            return self._stale_synced_tooltip()
        if not is_folder:
            if col != COL_STATUS:
                return None
            # The longer, rarer labels may be elided (``_STATUS_FLOOR_STATUSES``).
            return self._row_status(transfer, folder_data, is_folder)[0] or None
        count = (folder_data or {}).get("count", 0)
        if col == COL_SIZE:
            # The Size cell shows bytes; the item count on hover explains it (and
            # an empty folder's "—").
            return folder_count_text(count)
        # A folder's neutral aggregate status hides the mix of planned
        # operations, so spell out what will actually happen.
        if not folder_data or col not in (COL_NAME, COL_STATUS):
            return None
        parts = [folder_count_text(count)] if count else []
        ops = folder_data.get("ops") or {}
        # Planned operations and transfers in progress are different facts: the
        # tooltip names both, so "3 to upload" cannot be mistaken for "3 moving".
        counted = [(ops.get(op, 0), key) for op, key in _PLANNED_OP_LABELS]
        counted += [(folder_data.get(field, 0), key) for field, key in _ACTIVE_COUNT_LABELS]
        parts += [
            tr("folder.ops_item").format(operation=tr(key), count=n) for n, key in counted if n
        ]
        return ", ".join(parts) if parts else None

    @staticmethod
    def _row_mtime(transfer: FileTransfer | None, folder_data: dict | None) -> float:
        """Modification time of a row: a folder's newest child, or the file's own."""
        if folder_data:
            return folder_data.get("mtime", 0.0)
        return transfer.mtime if transfer else 0.0

    @staticmethod
    def _row_speed(
        transfer: FileTransfer | None, folder_data: dict | None, is_folder: bool
    ) -> float | None:
        """Bytes per second of a row: a file's own rate, a folder's aggregate."""
        if is_folder:
            return folder_data.get("speed") if folder_data else None
        return transfer.speed_bps if transfer else None

    @staticmethod
    def _row_eta(
        transfer: FileTransfer | None, folder_data: dict | None, is_folder: bool
    ) -> float | None:
        """Seconds left for a row: a file's own estimate, a folder's aggregate.

        A folder row is synthetic: its aggregated children carry the samples, so
        the folder reads the estimate ``_aggregate_folder`` derived from them.
        """
        if is_folder:
            eta = folder_data.get("eta") if folder_data else None
            return eta if eta is not None and eta > 0 else None
        return transfer.eta_seconds if transfer else None

    @staticmethod
    def _row_progress(
        transfer: FileTransfer | None, folder_data: dict | None, is_folder: bool
    ) -> int:
        """Progress percentage for a row (-1 = no measurable progress)."""
        if is_folder:
            if not folder_data:
                return -1
            status_priority = folder_data.get("status_priority", _PRIORITY_NONE)
            return folder_data.get("progress", -1) if status_priority == _PRIORITY_ACTIVE else -1
        if not transfer or transfer.status in _NO_PROGRESS_STATUSES:
            return -1
        if transfer.total_bytes <= 0:
            return -1
        percent = max(0, min(100, int(transfer.bytes_transferred / transfer.total_bytes * 100)))
        return clamp_upload_progress(percent, uploading=transfer.status is TransferStatus.UPLOADING)

    def _row_status(
        self, transfer: FileTransfer | None, folder_data: dict | None, is_folder: bool
    ) -> tuple[str, TransferStatus]:
        """Localized status text and its colour key for a row.

        ``SYNCED`` is a claim about the remote copy, so it is only asserted while
        a link exists. Offline the row keeps the last known state but says it is
        unverified: flipping it to ``LOCAL`` would be a different (and wrong)
        statement, since "Local" means the remote side was never compared.
        """
        if is_folder:
            failed = False
            if transfer is not None and transfer.status is TransferStatus.EXCLUDED:
                # Not a folder verdict: the row exists only to show the rule.
                return tr("detail.excluded"), TransferStatus.EXCLUDED
            if folder_data:
                status_priority = folder_data.get("status_priority", _PRIORITY_LOCAL)
                status_key = folder_data.get("status_key", "folder.status.local")
                failed = status_priority == _PRIORITY_ACTIVE and folder_data.get("errors", 0)
            elif transfer is not None:
                # Empty folder: use its own status. A folder created by a remote
                # peer is marked SYNCED by _on_directory_created; without this it
                # would default to "Local" because it has no children to aggregate.
                status_priority = _STATUS_PRIORITY.get(transfer.status, _PRIORITY_LOCAL)
                status_key = _FOLDER_STATUS_KEYS.get(status_priority, "folder.status.local")
            else:
                status_priority = _PRIORITY_LOCAL
                status_key = "folder.status.local"
            status = _PRIORITY_TO_STATUS.get(status_priority, TransferStatus.LOCAL)
            text = tr(status_key)
            if failed:
                text = f"{text} · {tr('folder.status.error')}"
        elif transfer:
            status = transfer.status
            text = tr(transfer.status_key)
        else:
            return "", TransferStatus.LOCAL
        if status is TransferStatus.SYNCED and not self._connected:
            text = tr("detail.synced_stale")
        elif (
            not is_folder
            and transfer is not None
            and status is TransferStatus.SYNCED
            and 0 <= transfer.holders < transfer.devices
        ):
            # Partial coverage: the content is here and on some devices, not on
            # all of them. Numbers only, so the suffix needs no translation.
            text = f"{text} · {transfer.holders}/{transfer.devices}"
        elif not is_folder and transfer is not None and status is TransferStatus.UPLOADING:
            served, expected = transfer.device_progress
            if expected > 1:
                text = f"{text} · {served}/{expected}"
            if transfer.has_failed_attempt:
                text = f"{text} · {tr('status.error')}"
        return text, status

    def _synced_is_stale(self, status: TransferStatus) -> bool:
        """True when a ``SYNCED`` row currently has no link to back the claim."""
        return status is TransferStatus.SYNCED and not self._connected

    def _stale_synced_tooltip(self) -> str:
        """Explain that the "synced" label is the last known, unverified state."""
        if self._verified_at is None:
            return tr("tip.synced_stale_unverified")
        stamp = format_time(self._verified_at)
        return tr("tip.synced_stale_verified").format(time=stamp)


class FileTransferTable(QTableView):
    """Sortable table showing file transfers with hierarchical folder navigation."""

    row_selected = Signal(object)  # Emits FileTransfer or None
    row_deselected = Signal()  # Emitted when clicking on already selected row
    properties_requested = Signal(object)  # Emits FileTransfer for properties panel
    path_changed = Signal(str)  # Emitted when current navigation path changes
    send_selection_requested = Signal(str)  # Send the selected subtree (filepath)
    receive_selection_requested = Signal(str)  # Receive the selected subtree (filepath)
    # The full selection (0..N entries), emitted on every change so the window
    # can enable the File menu from the selection instead of one row at a time.
    selected_rows_changed = Signal(list)
    # Emitted after refresh_view rebuilt the rows: the panel re-renders the
    # filter counts and the empty state from it.
    rows_refreshed = Signal()
    # Entering/leaving the share-wide pending list (see ``set_pending_scope``).
    pending_scope_changed = Signal(bool)
    # A pending row was activated: the panel reveals it in its folder.
    reveal_requested = Signal(str)
    # The header menu asked for the exclusion report: the panel owns the folder
    # and the matcher, so it opens the dialog.
    exclusions_requested = Signal()
    # The row menu asked to exclude/include the selection: the panel owns the
    # folder's ignore file, the confirmation and the reload.
    ignore_rule_toggle_requested = Signal(list)
    # The "show excluded items" view option changed: the panel owns the matcher,
    # so it fills the rows this view needs (and drops them when it is off).
    excluded_view_toggled = Signal(bool)
    # Emitted when files are dropped from the OS file manager: the accepted
    # absolute source paths, the destination folder relative to the share root,
    # and the requested action ("copy" or "move").
    files_dropped = Signal(list, str, str)
    # Files parked in the trash while no run was active (a count): nothing applies
    # the removal until the next cycle, so the window says so instead of letting
    # the rows vanish unexplained.
    trash_queued = Signal(int)

    # Persisted header layout: one QHeaderView state blob carrying the section
    # widths, the visual order and the hidden sections. Bump the version suffix
    # whenever the column set changes: restoreState does not validate the section
    # count and would apply a stale blob to the wrong sections.
    _HEADER_STATE_SETTINGS_KEY = "ui/file_table_header_state_v4"
    # Persisted "show hidden files" view option (display only).
    _SHOW_HIDDEN_SETTINGS_KEY = "ui/show_hidden_files"
    # Persisted "show excluded items" view option (display only): lists what the
    # ignore rules keep out, greyed, next to the rows that will be transferred.
    _SHOW_EXCLUDED_SETTINGS_KEY = "ui/show_excluded_items"
    _SHOW_NOT_APPLIED_SETTINGS_KEY = "ui/show_not_applied_items"
    # Optional columns that start hidden: the row icon already conveys the type,
    # and the live rate matters only while a transfer runs.
    # Type is conveyed by the row icon (which carries the operation glyph too),
    # and the two live metrics only say something while a transfer runs. Progress
    # stays visible: it is the per-file activity column.
    _DEFAULT_HIDDEN = (COL_TYPE, COL_ETA, COL_SPEED)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._transfers: dict[str, FileTransfer] = {}  # filepath -> transfer (flat)
        self._transfers_mutex = QMutex()  # Protects _transfers dict
        # Deleted markers waiting out the rename grace period, keyed by path.
        self._pending_deletes: dict[str, QTimer] = {}
        self._row_index: dict[str, int] = {}  # display key -> row index
        self._last_selected_row: int = -1
        # Restored across a file-panel reload (scoped Send/Receive): keeps the
        # user's rows selected while the fresh scan fills the table. A tuple,
        # because a multi-selection must survive the refreshes a running sync
        # triggers, not only a single restored row.
        self._sticky_selection: tuple[str, ...] | None = None
        self._sticky_applied_row: int = -1
        # True while a selection is rebuilt programmatically (sticky restore): the
        # transient empty state Qt reports must not reach the window.
        self._restoring_selection: bool = False
        self._base_directory: str = ""
        # The trash batch in flight, keyed by the absolute path the client echoes
        # back, so each result drops exactly its own row.
        self._trash_batch: dict[str, str] = {}
        self._trash_call: AsyncCall | None = None
        self._sync_active: bool = False  # A sync is running: Send/Receive disabled
        self._connected: bool = False  # A connection is active: "Local" rows are grey
        self._drop_copy_only = False
        self._drop_enabled: bool = True  # Drops accepted (off while importing)
        # Temporary mode: copy-only drops, optional drops and mutations.
        self._temporary_drops_forbidden = False
        self._mutations_enabled = True
        # Last completed comparison with the remote (epoch seconds): the
        # unverified tooltip reports it. Kept across a disconnect on purpose.
        self._last_verified_at: float | None = None
        self._show_hidden: bool = bool(
            app_settings().value(self._SHOW_HIDDEN_SETTINGS_KEY, False, bool)
        )
        # Rows the ignore rules keep out, keyed like ``_transfers``. They live in
        # their own map so no engine path can ever see them: the aggregation,
        # the pending list, the status snapshot and every transfer action are
        # built from ``_transfers`` alone.
        self._excluded: dict[str, FileTransfer] = {}
        self._show_excluded: bool = bool(
            app_settings().value(self._SHOW_EXCLUDED_SETTINGS_KEY, False, bool)
        )
        # Direction-blocked rows (a transfer a one-way direction refuses): a
        # diagnostic map like ``_excluded``, never part of ``_transfers``.
        self._blocked: dict[str, FileTransfer] = {}
        self._show_not_applied: bool = bool(
            app_settings().value(self._SHOW_NOT_APPLIED_SETTINGS_KEY, False, bool)
        )
        # Column-layout state: the first populated refresh seeds sensible widths
        # from the content until the user saves a layout; `_restoring_columns`
        # suppresses the save handler while the layout is applied (it starts on
        # so the setup-time resizeSection calls are not persisted).
        self._columns_sized: bool = False
        self._restoring_columns: bool = True

        # Debounced layout save: a drag resizes (and emits) on every pixel.
        self._state_save_timer = QTimer(self)
        self._state_save_timer.setSingleShot(True)
        self._state_save_timer.setInterval(_STATE_SAVE_DELAY_MS)
        self._state_save_timer.timeout.connect(self._save_header_state)

        # Hierarchical navigation state
        self._current_path: str = ""  # Current folder (relative to base, "" = root)
        self._nav_history: list[str] = [""]  # Navigation history stack
        self._nav_index: int = 0  # Current position in history

        # Timer to distinguish single-click from double-click
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(QApplication.doubleClickInterval())
        self._click_timer.timeout.connect(self._on_single_click_confirmed)
        self._pending_click_row: int = -1
        # Modifiers held during the click that armed ``_click_timer``: the
        # click-to-deselect toggle only applies to a plain click, never to a
        # Ctrl/Shift click that extends the selection.
        self._pending_click_modifiers = Qt.KeyboardModifier.NoModifier

        # Debounce timer for refresh_view during batch loading
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(100)  # 100ms debounce
        self._refresh_timer.timeout.connect(self._do_refresh_view)
        # An upload's wire total being handed over is not its commit: past the
        # short grace the row says it awaits the peer's confirmation.
        self._upload_commit_timer = QTimer(self)
        self._upload_commit_timer.setInterval(500)
        self._upload_commit_timer.timeout.connect(self._flag_awaited_commits)
        self._refresh_pending = False

        # Cache for computed items at current level to avoid redundant computation
        self._cached_items: list[tuple[str, FileTransfer | None, dict]] | None = None
        # Share-wide pending list instead of the folder browser (see
        # ``set_pending_scope``); the folder to return to is remembered.
        self._pending_scope = False
        self._scope_return_path = ""
        # Rows selected when the list was entered, restored when it is left.
        self._scope_return_selection: tuple[str, ...] = ()
        self._pending_count = 0
        self._cached_path: str = ""
        # Rate meters of the folders shown at the current level that hold
        # transfer work, keyed by folder path (``_get_items_at_current_level``).
        self._folder_meters: dict[str, FolderRateMeter] = {}
        # Whether some row carries a pinned ``plan_bytes``: the cycle's pins are
        # released once no transfer work is left (``_release_finished_plan``).
        self._plan_pinned = False
        # Ids of the attempts that completed, oldest first (a dict as ordered set).
        self._ended_transfers: dict[str, None] = {}
        # Other devices connected to this serving node (0 = unknown, or not serving).
        self._group_devices = 0
        self._device_rates = DeviceRates()
        # The share-wide counterpart, sampled by ``pending_transfer_totals``.
        self._share_meter = FolderRateMeter()

        self._direction_font: QFont | None = None
        # Read before the header lays out: see has_saved_layout.
        self._saved_layout_on_start = self._has_persisted_state()
        self._model = FileTransferModel(self)
        self.setModel(self._model)

        self._setup_table()
        self._setup_drop()

    @property
    def text_filter(self) -> str:
        """The name filter currently applied (empty when off)."""
        return self._model.text_filter

    def set_text_filter(self, text: str) -> None:
        """Search or filter by name (see ``refresh_view`` for the row source).

        In the browser the query selects a recursive result list; in the pending
        list it filters the rows. Either way the selection is cleared first, so
        a hidden row is never acted on.
        """
        if text.strip().casefold() == self._model.text_filter:
            return
        self._last_selected_row = -1
        self.clearSelection()
        self._model.set_text_filter(text)
        # The source may have changed: rebuild the rows (refresh_view publishes
        # the selection and the refreshed signal once).
        self._cached_items = None
        self.refresh_view()

    def row_operation(self, row: int) -> str:
        """The operation glyph of a visible row (drawn in the Name cell icon)."""
        rows = self._model.rows()
        if not 0 <= row < len(rows):
            return ""
        _name, transfer, folder_data = rows[row]
        is_folder = transfer is None or transfer.filepath.endswith("/")
        return self._model._direction_text(transfer, is_folder, folder_data)

    def retranslate(self) -> None:
        """Re-apply the localized column headers after a language change."""
        self._model.retranslate()
        self._ensure_readable_headers()

    def set_sync_active(self, active: bool) -> None:
        """Enable/disable the Send/Receive context entries (sync running)."""
        self._sync_active = active

    @property
    def sync_active(self) -> bool:
        """True while the engine runs: the run-sensitive actions are disabled.

        Read by the panel too, which re-checks it before editing the ignore
        rules: a rule changed mid-run would leave the plan already computed
        describing rules that no longer exist.
        """
        return self._sync_active

    def set_connected(self, connected: bool) -> None:
        """Grey "Local" rows only while a connection is active.

        Without a connection every row is local, so the grey would read as a
        disabled list rather than as a status; use the default text colour.
        Disconnecting also re-renders the "Synced" rows as unverified (the
        timestamp is kept, so the tooltip can still say when they were checked).
        """
        if connected == self._connected:
            return
        self._connected = connected
        self.refresh_view()

    @property
    def last_verified_at(self) -> float | None:
        """When the current rows were last confirmed by a complete comparison."""
        return self._last_verified_at

    def reset_verification(self) -> None:
        """Forget the verified stamp; the rows it described are gone."""
        self._last_verified_at = None

    def mark_verified(self) -> None:
        """Record that the rows were just compared with the remote.

        Called when a preview or a sync cycle completes. Only the timestamp is
        stored: the rendered text follows the link state (``set_connected``) and
        every status change already refreshes the view.
        """
        self._last_verified_at = time()

    def refresh_fonts(self) -> None:
        """Re-apply the table, header and direction-glyph fonts."""
        from hsync_desktop.fonts import table_font, table_row_height

        self.setFont(table_font())
        self.verticalHeader().setDefaultSectionSize(table_row_height())
        self._direction_font = table_font()
        self._direction_font.setBold(True)
        # Composed Name-cell icons, keyed by type icon, glyph, colour and font.
        self.setIconSize(QSize(_TABLE_ICON_PX + _OP_GLYPH_PX, _TABLE_ICON_PX))
        self.horizontalHeader().setFont(table_font())
        self._ensure_readable_headers()
        self._model.set_direction_font(self._direction_font)

    def _setup_table(self) -> None:
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        # Rows are told apart by the alternating colour; cell borders on every
        # column only add noise (file managers draw none).
        self.setShowGrid(False)
        # Per-pixel horizontal scrolling, not Qt's per-item default: a per-item
        # range is a handful of coarse steps that does not follow a section
        # resize, so a widened last column (Speed, shown last by default) lands
        # past the viewport with no scroll able to reach its resize handle again.
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().setVisible(False)
        self.refresh_fonts()

        # Column sizing and behavior
        header = self.horizontalHeader()
        header.setHighlightSections(False)  # Prevent bold header on row selection
        header.setSectionsMovable(True)  # Allow drag-and-drop column reordering
        # Name is the row identity: keep it leading whatever the user drags.
        header.setFirstSectionMovable(False)
        self._apply_resize_modes()

        # Progress bar delegate and default column width
        self.setItemDelegateForColumn(COL_PROGRESS, ProgressBarDelegate(self))
        header.resizeSection(COL_PROGRESS, 130)

        # Enable context menu on header for column visibility
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._show_header_context_menu)
        # Persist the user's layout: a drag resizes, a header drag reorders, a
        # handle double-click fits one column.
        header.sectionResized.connect(self._on_section_resized)
        header.sectionMoved.connect(self._schedule_header_state_save)
        header.sectionHandleDoubleClicked.connect(self._fit_column_to_contents)

        # Enable context menu on table rows
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_file_context_menu)

        # QTableView has no cell(row, col) convenience signals: adapt the
        # QModelIndex-based ones to the row/column handlers.
        self.clicked.connect(self._on_index_clicked)
        self.doubleClicked.connect(self._on_index_double_clicked)
        # The selection model owns the change signal (``QTableView`` exposes no
        # ``itemSelectionChanged`` in the PySide6 stubs); ``setModel`` already ran
        # in ``__init__``, so the model exists here.
        self.selectionModel().selectionChanged.connect(self._on_selection_changed)

        # Header-click sorting, but keep the natural folders-first order until
        # the user actually sorts: ``setSortingEnabled`` immediately sorts by the
        # current indicator, which is discarded right after.
        self.setSortingEnabled(True)

        # Optional columns start hidden and the widths are seeded from the content
        # on the first populated refresh, unless the user already saved a layout.
        self._restore_header_state()
        self._restore_sort_indicator()
        # A saved layout can predate a translation or a font change: never show a
        # header clipped on both sides.
        self._ensure_readable_headers()
        # From here on, user-driven layout changes are persisted.
        self._restoring_columns = False

    def _apply_default_columns(self) -> None:
        """Default column set of a profile that never saved a layout."""
        header = self.horizontalHeader()
        hidden = {_COLUMN_KEYS[col] for col in self._DEFAULT_HIDDEN}
        for col, key in enumerate(_COLUMN_KEYS):
            if key:
                header.setSectionHidden(col, key in hidden)

    def _apply_resize_modes(self) -> None:
        """Pin the section resize modes: Name ``Fixed``, data columns ``Interactive``.

        Name is ``Fixed`` (not user-draggable) rather than ``Stretch``: Qt crushes
        a stretch section to the global minimum with no scroll range, so
        ``_stretch_name_column`` gives it the leftover width down to a readable
        floor and the horizontal scrollbar reports the shortage. Re-applied after
        ``restoreState``: a saved blob carries resize modes too, and the code, not
        the blob, owns them.
        """
        header = self.horizontalHeader()
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Fixed)
        for col in (
            COL_SIZE,
            COL_TYPE,
            COL_MODIFIED,
            COL_PROGRESS,
            COL_STATUS,
            COL_ETA,
            COL_SPEED,
        ):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        # Keep every column wide enough to stay readable when dragged narrow.
        header.setMinimumSectionSize(_MIN_COLUMN_WIDTH)

    def _restore_header_state(self) -> None:
        """Apply the saved header layout: widths, order, hidden sections.

        Falls back to the defaults when nothing is stored or the blob cannot be
        restored. Name is always shown: it carries the row identity.
        """
        raw = app_settings().value(self._HEADER_STATE_SETTINGS_KEY, QByteArray())
        if isinstance(raw, QByteArray):
            state = raw
        elif isinstance(raw, (bytes, bytearray)):
            state = QByteArray(bytes(raw))
        else:
            state = QByteArray()
        restored = False
        if not state.isEmpty():
            restored = self.horizontalHeader().restoreState(state)
        if not restored:
            self._apply_default_columns()
        # The blob restores resize modes as well: re-assert the code's policy.
        self._apply_resize_modes()
        # A restored layout is the user's choice: never fit the data columns to
        # their content afterwards, or the first refresh would overwrite the
        # saved widths. Content fitting runs only when there is nothing to honour
        # (a first run, or a blob this build could not restore).
        self._columns_sized = restored
        self.horizontalHeader().showSection(COL_NAME)
        self._stretch_name_column()

    def _restore_sort_indicator(self) -> None:
        """Start unsorted even when the restored blob carries a sort indicator.

        ``restoreState`` re-applies the indicator without sorting the model, so it
        has to be cleared: no order is applied until the user clicks a header.
        """
        self.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        # The view reacts to the -1 indicator by sorting on section -1: clear the
        # recorded sort again so the model really keeps the natural order.
        self._model.clear_sort()

    def _save_header_state(self) -> None:
        """Persist the whole header layout in one blob."""
        if self._restoring_columns:
            return
        app_settings().setValue(
            self._HEADER_STATE_SETTINGS_KEY, self.horizontalHeader().saveState()
        )

    def _schedule_header_state_save(self, *_args) -> None:
        """Coalesce the writes of a drag, which resizes on every pixel."""
        if not self._restoring_columns:
            self._state_save_timer.start()

    def _on_section_resized(self, logical: int, old: int, new: int) -> None:
        """Persist the new layout after a user drag and keep Name filling.

        Name is resized by ``_stretch_name_column`` (window and data-column
        changes), which is not a layout the user chose: skipping it (on top of
        the debounce) keeps a plain window resize from creating a saved layout,
        so the first-run Name floor survives the whole session. The data floor
        needs no clamp here: it is the header's minimum section size.
        """
        if self._restoring_columns or logical == COL_NAME:
            return
        self._schedule_header_state_save()
        self._stretch_name_column()

    def _fit_column_to_contents(self, logical: int) -> None:
        """Fit one data column to its content (header handle double-click)."""
        if logical == COL_NAME:
            return
        header = self.horizontalHeader()
        width = max(self.sizeHintForColumn(logical), header.sectionSizeHint(logical)) + 8
        header.resizeSection(logical, max(width, _MIN_COLUMN_WIDTH))

    @staticmethod
    def _has_persisted_state() -> bool:
        """Whether this profile already stored a header layout."""
        raw = app_settings().value(FileTransferTable._HEADER_STATE_SETTINGS_KEY, QByteArray())
        if isinstance(raw, QByteArray):
            return not raw.isEmpty()
        return isinstance(raw, (bytes, bytearray)) and bool(raw)

    def has_saved_layout(self) -> bool:
        """True when this profile already had a persisted header layout.

        Captured at construction: the first layout pass resizes sections (and can
        therefore save) before any user interaction, so reading the key later
        cannot tell a first run from a saved one.
        """
        return self._saved_layout_on_start

    def name_floor(self) -> int:
        """Minimum width the Name column keeps when the window is sized."""
        return _MIN_NAME_WIDTH if self.has_saved_layout() else _MIN_NAME_FIRST_RUN

    def _stretch_name_column(self) -> None:
        """Give the Name column the leftover width, never below its floor.

        Name is ``Fixed``, so nothing else sizes it. When the leftover is under
        the floor the column keeps the floor and the horizontal scrollbar reports
        the shortage, instead of the column being crushed to the global minimum.
        """
        header = self.horizontalHeader()
        viewport = self.viewport().width()
        if viewport <= 0 or header.isSectionHidden(COL_NAME):
            return
        others = sum(
            header.sectionSize(col)
            for col in range(self._model.columnCount())
            if col != COL_NAME and not header.isSectionHidden(col)
        )
        width = max(viewport - others, self.name_floor())
        if header.sectionSize(COL_NAME) != width:
            header.resizeSection(COL_NAME, width)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._stretch_name_column()

    def required_viewport_width(self) -> int:
        """Viewport width the table needs to keep its columns readable.

        Used by the window's one-shot startup fit
        (``hsync_desktop.main_window.window::MainWindow._fit_table_width``) so a
        fresh launch opens wide enough to show the file names without a
        horizontal scrollbar. Built from the visible fixed-width sections plus
        the Name floor — the same floor ``_stretch_name_column`` enforces.
        """
        header = self.horizontalHeader()
        total = 0
        for col in range(self._model.columnCount()):
            if header.isSectionHidden(col) or col == COL_NAME:
                continue
            total += header.sectionSize(col)
        if not header.isSectionHidden(COL_NAME):
            total += max(header.sectionSize(COL_NAME), self.name_floor())
        return total

    def _ensure_readable_headers(self) -> None:
        """Widen any section that cannot show its own header label.

        Header labels are centred, so a section narrower than its text clips the
        label on both sides. Interactive columns start at the style default and
        a persisted layout may predate a translation, so every visible section
        is clamped to its header hint; the user can still narrow it afterwards.
        """
        header = self.horizontalHeader()
        for col in range(self._model.columnCount()):
            if col == COL_NAME or header.isSectionHidden(col):
                continue
            needed = max(header.sectionSizeHint(col) + 8, self._content_floor(col))
            if header.sectionSize(col) < needed:
                header.resizeSection(col, needed)
        self._stretch_name_column()

    def _content_floor(self, col: int) -> int:
        """Width the ordinary content of *col* needs in the current language and font.

        Status and Modified have a known shape (a finite vocabulary, the three
        forms of ``format_mtime``), so a later value or a font change never
        elides them; other columns have no floor beyond their header.
        """
        if col == COL_STATUS:
            texts = [tr(STATUS_TEXT_KEYS[status]) for status in _STATUS_FLOOR_STATUSES]
            texts.extend(tr(key) for key in _FOLDER_STATUS_KEYS.values())
            # Partial device coverage appends " · holders/devices" (``_row_status``).
            texts.append(f"{tr(STATUS_TEXT_KEYS[TransferStatus.SYNCED])} · 9/9")
            # Every synced row reads this while the client is not connected,
            # which includes each launch until the first run.
            texts.append(tr("detail.synced_stale"))
        elif col == COL_MODIFIED:
            now = time()
            # Two-digit day, month and hour: the widest full date of a year.
            widest_date = datetime(datetime.now().year - 1, 12, 28, 22, 58).timestamp()
            texts = [
                format_mtime(now),
                format_mtime(now - SECONDS_PER_DAY),
                format_mtime(widest_date),
            ]
        else:
            return 0
        metrics = self.fontMetrics()
        return max(metrics.horizontalAdvance(text) for text in texts) + _CELL_TEXT_PADDING

    def _size_columns_to_contents(self) -> None:
        """Seed sensible widths from the content, once, before user resizing.

        ``Interactive`` columns have no default width, so the first populated
        refresh fits them to their contents (like the old ``ResizeToContents``
        behaviour); afterwards the user's widths are kept. Only the data columns
        are touched: Name is sized to the leftover width and Progress keeps its
        default width.
        """
        if self._columns_sized or self._model.rowCount() == 0:
            return
        header = self.horizontalHeader()
        was_restoring = self._restoring_columns
        self._restoring_columns = True
        try:
            for col in _FITTED_COLUMNS:
                width = max(self.sizeHintForColumn(col), header.sectionSizeHint(col)) + 8
                width = max(width, _MIN_COLUMN_WIDTH, self._content_floor(col))
                header.resizeSection(col, width)
            self._columns_sized = True
        finally:
            self._restoring_columns = was_restoring
        self._stretch_name_column()

    def _build_header_menu(self) -> QMenu:
        """Build the column menu in the order the columns are shown.

        The header is reorderable and its layout is persisted, so the logical
        indices do not describe what is on screen after a drag; ``logicalIndex``
        maps each visual position back to its column, keeping the menu in step
        with the table.
        """
        menu = QMenu(self)
        header = self.horizontalHeader()

        for visual in range(header.count()):
            col = header.logicalIndex(visual)
            if col == COL_NAME:
                # Name is the row identity: it never hides.
                continue
            key = _COLUMN_KEYS[col]
            if not key:
                continue
            action = QAction(tr(key), menu)
            action.setCheckable(True)
            action.setChecked(not header.isSectionHidden(col))
            # Use default argument to capture col value
            action.toggled.connect(lambda checked, c=col: self._toggle_column(c, checked))
            menu.addAction(action)

        menu.addSeparator()
        reset_action = QAction(tr("file.reset_columns"), menu)
        reset_action.setToolTip(tr("tip.reset_columns"))
        reset_action.triggered.connect(self._reset_columns)
        menu.addAction(reset_action)

        menu.addSeparator()
        hidden_action = QAction(tr("file.show_hidden"), menu)
        hidden_action.setCheckable(True)
        hidden_action.setChecked(self._show_hidden)
        hidden_action.setToolTip(tr("tip.show_hidden"))
        hidden_action.toggled.connect(self.set_show_hidden)
        menu.addAction(hidden_action)

        excluded_action = QAction(tr("file.show_excluded"), menu)
        excluded_action.setCheckable(True)
        excluded_action.setChecked(self._show_excluded)
        excluded_action.setToolTip(tr("tip.show_excluded"))
        excluded_action.toggled.connect(self.set_show_excluded)
        menu.addAction(excluded_action)

        not_applied_action = QAction(tr("file.show_not_applied"), menu)
        not_applied_action.setCheckable(True)
        not_applied_action.setChecked(self._show_not_applied)
        not_applied_action.setToolTip(tr("tip.show_not_applied"))
        not_applied_action.toggled.connect(self.set_show_not_applied)
        menu.addAction(not_applied_action)

        # The file list only shows what the sync works on, so an excluded entry
        # is invisible here: this is the one place to see what the rules keep
        # out, next to the columns it would fill.
        menu.addSeparator()
        exclusions_action = QAction(tr("file.show_exclusions"), menu)
        exclusions_action.setToolTip(tr("tip.show_exclusions"))
        exclusions_action.triggered.connect(self.exclusions_requested.emit)
        menu.addAction(exclusions_action)

        return menu

    def _show_header_context_menu(self, pos) -> None:
        """Show the column menu at *pos* (see ``_build_header_menu``)."""
        menu = self._build_header_menu()
        menu.exec(self.horizontalHeader().mapToGlobal(pos))

    def _toggle_column(self, col: int, visible: bool) -> None:
        """Toggle visibility of a column, keeping its header readable when shown."""
        header = self.horizontalHeader()
        header.setSectionHidden(col, not visible)
        if visible:
            if header.sectionSize(col) < _MIN_COLUMN_WIDTH:
                self._fit_column_to_contents(col)
            # A hidden section keeps whatever width it had when it was hidden, so
            # a stale narrow one would clip its (centred) label on both sides.
            self._ensure_readable_headers()
        self._stretch_name_column()
        self._save_header_state()

    def _reset_columns(self) -> None:
        """Restore the default column layout: order, visibility and widths."""
        app_settings().remove(self._HEADER_STATE_SETTINGS_KEY)
        header = self.horizontalHeader()
        was_restoring = self._restoring_columns
        self._restoring_columns = True
        try:
            self._apply_default_columns()
            for col in range(self._model.columnCount()):
                header.moveSection(header.visualIndex(col), col)
        finally:
            self._restoring_columns = was_restoring
        # Re-fit the widths from the current content, once. The defaults are what
        # a reset asks for, so letting Qt's post-reset layout pass persist them is
        # correct — the next launch then opens on the same default layout (with the
        # compact Name floor, since the profile now has a saved layout). The
        # active sort is deliberately untouched: it is a transient view choice the
        # app never persists, not a column property (see ``_restore_sort_indicator``).
        self._columns_sized = False
        self._size_columns_to_contents()

    def set_show_hidden(self, show: bool) -> None:
        """Show or hide dot-prefixed entries (view only, never sync state)."""
        if show == self._show_hidden:
            return
        self._show_hidden = show
        app_settings().setValue(self._SHOW_HIDDEN_SETTINGS_KEY, show)
        self._cached_items = None
        self.refresh_view()

    @property
    def show_excluded(self) -> bool:
        """True when the view also lists what the ignore rules keep out."""
        return self._show_excluded

    def set_show_excluded(self, show: bool) -> None:
        """Show or hide excluded entries (view only, never sync state)."""
        if show == self._show_excluded:
            return
        self._show_excluded = show
        app_settings().setValue(self._SHOW_EXCLUDED_SETTINGS_KEY, show)
        if not show:
            # Only this view needs the rows: dropping them keeps a stale walk
            # from resurfacing when the option comes back on.
            self._excluded.clear()
        self._cached_items = None
        self.refresh_view()
        self.excluded_view_toggled.emit(show)

    def set_excluded_entries(self, transfers: list[FileTransfer]) -> None:
        """Replace the excluded rows this view lists.

        The panel walks the share and hands the result over: the table never
        reads the disk for these rows, so both surfaces always describe the
        same rules.
        """
        self._excluded = {transfer.filepath: transfer for transfer in transfers}
        self._cached_items = None
        self.refresh_view()

    def show_not_applied(self) -> bool:
        """Whether the direction-blocked ("not applied") rows are shown."""
        return self._show_not_applied

    def set_show_not_applied(self, show: bool) -> None:
        """Show or hide the direction-blocked rows (view only, never sync state)."""
        if show == self._show_not_applied:
            return
        self._show_not_applied = show
        app_settings().setValue(self._SHOW_NOT_APPLIED_SETTINGS_KEY, show)
        if not show:
            self._blocked.clear()
        self._cached_items = None
        self.refresh_view()

    def retain_blocked(self, paths: set[str]) -> None:
        """Forget direction-blocked rows a completed comparison no longer reports.

        A blocked row is a verdict about one comparison: a later one that does
        not report the path means the file moved, was deleted remotely or is now
        transferable, so keeping the row would show a stale "not applied" entry
        forever.
        """
        with QMutexLocker(self._transfers_mutex):
            stale = [path for path in self._blocked if path not in paths]
            for path in stale:
                del self._blocked[path]
        if stale:
            self._cached_items = None
            self._schedule_refresh()

    def reconcile_blocked_with_disk(self, current_files: set[str]) -> set[str]:
        """Drop blocked claims the disk contradicts; return the surviving local ones.

        ``TO_UPLOAD_BLOCKED`` claims the file exists locally and is not sent:
        once it is gone from disk the claim is stale. ``TO_DOWNLOAD_BLOCKED``
        claims it is peer-only: once it exists on disk the claim is stale (the
        next comparison classifies it again). The survivors are the local paths
        the consistency pass must treat as tracked, or it would re-add every
        blocked file as a "new local" row and trigger another comparison.
        """
        with QMutexLocker(self._transfers_mutex):
            stale = [
                path
                for path, transfer in self._blocked.items()
                if (
                    transfer.status is TransferStatus.TO_UPLOAD_BLOCKED
                    and path not in current_files
                )
                or (transfer.status is TransferStatus.TO_DOWNLOAD_BLOCKED and path in current_files)
            ]
            for path in stale:
                del self._blocked[path]
            surviving = {
                path
                for path, transfer in self._blocked.items()
                if transfer.status is TransferStatus.TO_UPLOAD_BLOCKED
            }
        if stale:
            self._cached_items = None
            self._schedule_refresh()
        return surviving

    def _store_blocked(
        self,
        filepath: str,
        status: TransferStatus,
        size: int,
        mtime: float,
        holders: int,
        devices: int,
    ) -> None:
        """Record a direction-blocked verdict in its own diagnostic map."""
        glyph = DIR_DOWN if status is TransferStatus.TO_DOWNLOAD_BLOCKED else DIR_UP
        with QMutexLocker(self._transfers_mutex):
            # A path is either synchronised or blocked, never both.
            self._transfers.pop(filepath, None)
            existing = self._blocked.get(filepath)
            if existing is None:
                existing = FileTransfer(filepath=filepath, direction=glyph, size=size)
                self._blocked[filepath] = existing
            existing.status = status
            existing.direction = glyph
            if size:
                existing.size = size
            if mtime:
                existing.mtime = mtime
            existing.holders = holders
            existing.devices = devices
        self._cached_items = None
        self._schedule_refresh()

    def _on_index_clicked(self, index: QModelIndex) -> None:
        if index.isValid():
            # Captured now: by the time the click timer fires the modifier may
            # already be released, and the toggle decision depends on it.
            self._pending_click_modifiers = QApplication.keyboardModifiers()
            self._on_cell_clicked(index.row(), index.column())

    def _on_index_double_clicked(self, index: QModelIndex) -> None:
        if index.isValid():
            self._on_cell_double_clicked(index.row(), index.column())

    def _on_cell_clicked(self, row: int, _col: int) -> None:
        """Defer single-click action to distinguish from double-click."""
        self._pending_click_row = row
        self._click_timer.start()

    def _on_single_click_confirmed(self) -> None:
        """Handle a confirmed plain click on a row.

        A second plain click on the only selected row deselects it. The toggle
        applies **only** to a plain click: a Ctrl/Shift click extends or toggles
        the selection through Qt, and re-running the arbitrary toggle there would
        undo it (a Ctrl+click on an already selected row would clear everything).
        """
        self._clear_sticky_selection()
        row = self._pending_click_row
        plain_click = not (
            self._pending_click_modifiers
            & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        )
        only_row = row == self._last_selected_row and self.selection_count() <= 1
        if plain_click and only_row:
            self._last_selected_row = -1
            self.clearSelection()
            self.row_deselected.emit()
            return
        # Keep the row as the primary selection: the detail panel and the
        # single-target actions read it while a multi-selection is active.
        self._last_selected_row = row
        if plain_click and self.selection_count() == 0:
            # A plain click normally selected the row already; select it here when
            # the click arrived without one (keyboard focus, programmatic path) so
            # the primary row and the selection model never disagree.
            self.selectRow(row)
        transfer = self._transfer_for_row(row, synthesize=True)
        if transfer:
            self.row_selected.emit(transfer)

    def selection_count(self) -> int:
        """Number of selected rows (0 when the selection is empty)."""
        return len(self.selectionModel().selectedRows())

    def selected_transfers(self) -> list[FileTransfer]:
        """Every selected row as a ``FileTransfer``, in display order.

        Aggregated folders are synthesized exactly like the context menu and the
        window File menu do, so a selection never silently drops a row that has
        children on disk but no ``FileTransfer`` of its own.
        """
        rows = sorted({index.row() for index in self.selectionModel().selectedRows()})
        transfers: list[FileTransfer] = []
        for row in rows:
            transfer = self._transfer_for_row(row, synthesize=True)
            if transfer is not None:
                transfers.append(transfer)
        return transfers

    def _on_selection_changed(self, *_args) -> None:
        """Publish the new selection so the window can enable its actions.

        Suppressed while ``_apply_sticky_selection`` rebuilds a selection after a
        refresh: the model reset momentarily reports an empty selection, and the
        window would disable its File menu for that instant on every periodic
        status refresh during a sync.
        """
        if self._restoring_selection:
            return
        self.selected_rows_changed.emit(self.selected_transfers())

    def _on_cell_double_clicked(self, row: int, _col: int) -> None:
        """Handle double-click: navigate into folder, open a file, reveal a pending one."""
        self._click_timer.stop()
        self._clear_sticky_selection()
        self._last_selected_row = row
        display_name = self._model.display_name(row)
        if display_name is None:
            return
        if self._pending_scope or self._model.text_filter:
            # A pending download may not exist on disk yet, and a search result
            # lives in a subfolder: show where it is instead of opening it.
            transfer = self._get_transfer_at_row(row)
            if transfer is not None:
                self.reveal_requested.emit(transfer.filepath)
            return
        # Check if it's a synthesized folder (exists in current level)
        full_path = f"{self._current_path}/{display_name}" if self._current_path else display_name
        # Check if any transfer has this as a prefix (folder)
        is_folder = any(
            t.filepath == full_path + "/" or t.filepath.startswith(full_path + "/")
            for t in self._transfers.values()
        )
        if is_folder:
            self.navigate_to(full_path)
        else:
            # It's a file - open it
            transfer = self._get_transfer_at_row(row)
            if transfer:
                self._ctx_open(transfer)

    def hideEvent(self, event: QHideEvent) -> None:
        """Flush a layout save still waiting out its debounce."""
        if self._state_save_timer.isActive():
            self._state_save_timer.stop()
            self._save_header_state()
        super().hideEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Enter/Return opens the selected row (reliable folder navigation).

        Double-click keeps working, but a rebuild during a busy sync can swallow
        it; the keyboard path always opens the folder under the cursor.
        """
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            row = self.currentIndex().row()
            if row >= 0:
                self._on_cell_double_clicked(row, COL_NAME)
                event.accept()
                return
        super().keyPressEvent(event)

    def set_base_directory(self, directory: str) -> None:
        """Set the base directory for resolving absolute file paths."""
        self._base_directory = directory
        # Reset navigation when base directory changes
        self._current_path = ""
        self._nav_history = [""]
        self._nav_index = 0

    @property
    def pending_scope_active(self) -> bool:
        """True while the table lists the share-wide pending items."""
        return self._pending_scope

    @property
    def base_directory(self) -> str:
        """The share root the table resolves paths against (``""`` when idle)."""
        return self._base_directory

    # ── Drag & drop import ────────────────────────────────────────────────

    def set_drop_enabled(self, enabled: bool) -> None:
        """Accept or refuse drops (refused while an import is running)."""
        self._drop_enabled = enabled

    def set_temporary_mode(
        self, *, copy_only: bool, drops_allowed: bool, mutations_allowed: bool
    ) -> None:
        """Apply the temporary-share import/mutation policy."""
        self._drop_copy_only = copy_only
        self._temporary_drops_forbidden = not drops_allowed
        self._mutations_enabled = mutations_allowed
        self.set_drop_enabled(not self._temporary_drops_forbidden)

    def _setup_drop(self) -> None:
        """Accept drops from the OS file manager (drop-only, no internal drag).

        The table is not a drag source: only external drops are accepted, and the
        destination is resolved from the row under the cursor (a folder row) or
        the folder currently shown.
        """
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setDropIndicatorShown(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)

    def _folder_rel_at_row(self, row: int) -> str | None:
        """The folder path of ``row`` when it is a folder, else ``None``.

        Folders are not first-class rows: a row is a folder when any tracked
        path sits under it (the same test the double-click navigation uses).
        """
        display_name = self._model.display_name(row)
        if display_name is None:
            return None
        full_path = f"{self._current_path}/{display_name}" if self._current_path else display_name
        for transfer in self._transfers.values():
            if transfer.filepath == full_path + "/" or transfer.filepath.startswith(
                full_path + "/"
            ):
                return full_path
        return None

    def _drop_target_rel(self, pos) -> str:
        """Destination folder (relative to the share root) for a drop at ``pos``."""
        index = self.indexAt(pos)
        hovered = self._folder_rel_at_row(index.row()) if index.isValid() else None
        return target_rel_dir(hovered, self._current_path)

    @staticmethod
    def _drop_sources(event) -> list[str]:
        """Local filesystem paths carried by the drop (empty when none)."""
        mime = event.mimeData()
        if not mime.hasUrls():
            return []
        sources: list[str] = []
        for url in mime.urls():
            local = url.toLocalFile()
            if local:
                sources.append(local)
        return sources

    def _accepts_drop(self, event) -> bool:
        """True when this drop can be imported where it is being released."""
        if not self._drop_enabled or self._temporary_drops_forbidden or not self._base_directory:
            return False
        sources = self._drop_sources(event)
        if not sources:
            return False
        target = self._drop_target_rel(event.position().toPoint())
        accepted, _ = validate_sources(self._base_directory, target, sources)
        return bool(accepted)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._accepts_drop(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._accepts_drop(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        if not self._drop_enabled or self._temporary_drops_forbidden or not self._base_directory:
            event.ignore()
            return
        sources = self._drop_sources(event)
        target = self._drop_target_rel(event.position().toPoint())
        accepted, _ = validate_sources(
            self._base_directory, target, sources, temporary=self._drop_copy_only
        )
        if not accepted:
            event.ignore()
            return
        action = (
            "move"
            if event.proposedAction() == Qt.DropAction.MoveAction and not self._drop_copy_only
            else "copy"
        )
        self.files_dropped.emit(accepted, target, action)
        # The import performs the move itself, so a "move" is reported to the
        # source as a copy: that stops a file manager from deleting a source we
        # already moved away (and a plain copy keeps the original in place).
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    # ── Hierarchical navigation ───────────────────────────────────────────

    @property
    def current_path(self) -> str:
        """Current folder path (relative to base directory)."""
        return self._current_path

    def navigate_to(self, path: str) -> None:
        """Navigate to a folder path (relative to base directory)."""
        path = path.strip("/")
        left_scope = self._pending_scope
        if left_scope:
            # Any navigation leaves the share-wide list (reveal relies on this).
            self._pending_scope = False
            self._current_path = self._scope_return_path
            self._cached_items = None
            self.pending_scope_changed.emit(False)
        if path == self._current_path:
            if left_scope:
                # Leaving the scope is itself a view change: the folder rows it
                # replaced must come back even when the path did not move.
                self.refresh_view()
                self.path_changed.emit(path)
            return
        self._clear_sticky_selection()
        # Add to history (truncate forward history if navigating from middle)
        self._nav_index += 1
        self._nav_history = [*self._nav_history[: self._nav_index], path]
        self._current_path = path
        self.refresh_view()
        self.path_changed.emit(path)

    def navigate_back(self) -> None:
        if self._nav_index > 0:
            self._clear_sticky_selection()
            self._nav_index -= 1
            self._current_path = self._nav_history[self._nav_index]
            self.refresh_view()
            self.path_changed.emit(self._current_path)

    def navigate_forward(self) -> None:
        """Navigate to the next folder in history."""
        if self._nav_index < len(self._nav_history) - 1:
            self._clear_sticky_selection()
            self._nav_index += 1
            self._current_path = self._nav_history[self._nav_index]
            self.refresh_view()
            self.path_changed.emit(self._current_path)

    def navigate_up(self) -> None:
        """Navigate to parent folder."""
        if self._current_path:
            parent = str(Path(self._current_path).parent)
            self.navigate_to("" if parent == "." else parent)

    def restore_view(self, path: str, selected: str | Sequence[str] | None) -> None:
        """Reopen ``path`` and select ``selected`` after a panel reload.

        ``Send now`` / ``Receive now`` reload the local tree before starting the
        one-shot; this puts the user back where they were instead of jumping to
        the root. A string is accepted for the single-row callers and a sequence
        restores a multi-selection. The selection stays applied across the
        asynchronous scan's refreshes until the user navigates or selects
        another row. An empty *path* is the share root, so it navigates too.
        """
        if path != self._current_path:
            self.navigate_to(path)  # clears any previous sticky selection
        if selected is None:
            names: tuple[str, ...] = ()
        elif isinstance(selected, str):
            names = (selected,)
        else:
            names = tuple(selected)
        self._sticky_selection = names or None
        self._sticky_applied_row = -1
        self.refresh_view()

    def _clear_sticky_selection(self) -> None:
        self._sticky_selection = None
        self._sticky_applied_row = -1

    def _apply_sticky_selection(self) -> None:
        """Re-select every restored row present at the current level."""
        if not self._sticky_selection:
            return
        wanted = set(self._sticky_selection)
        # Resolve from the visible rows (model order), not _row_index: the map is
        # rebuilt with the rows, but the display name is the stable key the user
        # restored. A row that disappeared is dropped silently.
        rows = [
            row for row in range(self._model.rowCount()) if self._model.display_name(row) in wanted
        ]
        if not rows:
            return
        selection = self.selectionModel()
        self._restoring_selection = True
        try:
            selection.clearSelection()
            flags = (
                QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
            )
            for row in rows:
                selection.select(self._model.index(row, 0), flags)
        finally:
            self._restoring_selection = False
        self._last_selected_row = rows[0]
        primary = rows[0]
        if primary != self._sticky_applied_row:
            self._sticky_applied_row = primary
            # Same synthesis as _on_single_click_confirmed: the restored row may
            # be an aggregated folder with no FileTransfer of its own.
            transfer = self._transfer_for_row(primary, synthesize=True)
            if transfer:
                self.row_selected.emit(transfer)

    def can_go_back(self) -> bool:
        """Check if back navigation is possible."""
        if self._pending_scope:
            return False
        return self._nav_index > 0

    def can_go_forward(self) -> bool:
        """Check if forward navigation is possible."""
        if self._pending_scope:
            return False
        return self._nav_index < len(self._nav_history) - 1

    def pending_count(self) -> int:
        """Files with pending work in the whole share (as of the last refresh)."""
        return self._pending_count

    def share_has_classified_rows(self) -> bool:
        """Whether any file in the share has been classified (the scope's state)."""
        return any(
            not path.endswith("/") and transfer.status is not TransferStatus.LOCAL
            for path, transfer in self._transfers.items()
        )

    def _search_items(
        self, prefix: str, needle: str
    ) -> list[tuple[str, FileTransfer | None, dict]]:
        """Files under *prefix* whose relative path contains *needle*.

        The search a file manager's box performs: recursive within the current
        folder, matching file and folder names, with the path relative to the
        folder as the row name so ``current_path/display_name`` still resolves.
        """
        base = f"{prefix}/" if prefix else ""
        items: list[tuple[str, FileTransfer | None, dict]] = []
        for path, transfer in self._transfers.items():
            if path.endswith("/") or not path.startswith(base):
                continue
            relative = path[len(base) :]
            if needle in relative.casefold():
                items.append((relative, transfer, {}))
        items.sort(key=lambda item: item[0].casefold())
        return items

    def _pending_items(self) -> list[tuple[str, FileTransfer | None, dict]]:
        """Every file with pending work, as bucket-relative paths.

        One row per file: the flat list groups by itself once the paths are
        sorted, and a folder row would only repeat its children.
        """
        items: list[tuple[str, FileTransfer | None, dict]] = [
            (path, transfer, {})
            for path, transfer in self._transfers.items()
            if not path.endswith("/") and row_is_change(transfer)
        ]
        items.sort(key=lambda item: item[0].casefold())
        return items

    def set_pending_scope(self, enabled: bool) -> None:
        """Show the whole share's pending work instead of the folder browser.

        The global list is a view of the same table (same columns, filters and
        actions): ``_current_path`` is emptied so a row's relative name resolves
        against ``_transfers`` exactly like a folder entry does.
        """
        if enabled == self._pending_scope:
            return
        selection = tuple(
            name
            for name in (
                self._model.display_name(index.row())
                for index in self.selectionModel().selectedRows()
            )
            if name is not None
        )
        self._clear_sticky_selection()
        self.clearSelection()
        if enabled:
            self._scope_return_path = self._current_path
            self._scope_return_selection = selection
            self._pending_scope = True
            self._current_path = ""
        else:
            self._pending_scope = False
            self._current_path = self._scope_return_path
        self._cached_items = None
        self.refresh_view()
        if not enabled:
            # Back in the folder: the rows the user had selected come back too.
            self._sticky_selection = self._scope_return_selection or None
            self._sticky_applied_row = -1
            self.refresh_view()
            self.path_changed.emit(self._current_path)
        self.pending_scope_changed.emit(enabled)

    def _get_items_at_current_level(self) -> list[tuple[str, FileTransfer | None, dict]]:
        """Get items to display at the current navigation level.

        ``nested_dirs`` collects every directory that holds a descendant row: a
        folder row is described by the rows under it, so its own status must not
        be aggregated into its parent (a comparison's stale verdict would outvote
        every synced file). Only a leaf folder — an empty one, which has no
        children to describe it — carries a verdict of its own.
        """
        prefix = f"{self._current_path}/" if self._current_path else ""
        prefix_len = len(prefix)

        items: dict[str, tuple[FileTransfer | None, dict]] = {}
        folder_files: dict[str, list[FileTransfer]] = {}
        nested_dirs: set[str] = set()
        show_hidden = self._show_hidden

        for filepath, transfer in self._transfers.items():
            if prefix and not filepath.startswith(prefix):
                continue
            remainder = filepath[prefix_len:] if prefix else filepath
            remainder_clean = remainder.rstrip("/")
            if not remainder_clean:
                continue
            head, sep, _rest = remainder_clean.partition("/")
            if not show_hidden and head.startswith("."):
                # Dot-prefixed item: hidden by name, together with its subtree.
                continue
            # Every ancestor of this row holds it (the row itself is a parent
            # only when something lives below it). A directory enters the set
            # only together with all of its ancestors, so the walk stops at the
            # first one already recorded: each directory is visited once
            # instead of once per descendant. ``filepath[:prefix_len + end]`` is
            # ``prefix + remainder_clean[:end]`` without building two strings.
            end = remainder_clean.rfind("/")
            while end != -1:
                ancestor = filepath[: prefix_len + end]
                if ancestor in nested_dirs:
                    break
                nested_dirs.add(ancestor)
                end = remainder_clean.rfind("/", 0, end)
            if sep:
                # The folder row exists even when every child is view-hidden;
                # only visible children contribute to its counts and size.
                children = folder_files.setdefault(head, [])
                # ``head`` passed the dot test above, so ``has_dot_segment``
                # reduces to a dot after a separator.
                if show_hidden or "/." not in remainder_clean:
                    children.append(transfer)
            else:
                items[head] = (transfer, {})

        now = time()
        meters: dict[str, FolderRateMeter] = {}
        for folder_name, files in folder_files.items():
            key = f"{prefix}{folder_name}"
            meter = self._folder_meters.get(key) or FolderRateMeter()
            folder_data = self._aggregate_folder(
                files, nested_dirs=nested_dirs, meter=meter, now=now
            )
            if folder_data["work_bytes"] > 0:
                meters[key] = meter
            if folder_name in items:
                existing_transfer, _ = items[folder_name]
                items[folder_name] = (existing_transfer, folder_data)
            else:
                items[folder_name] = (None, folder_data)
        # Only the folders on screen that hold work keep sampling: a folder left
        # and revisited re-anchors its rate instead of spanning the absence.
        self._folder_meters = meters

        # Side rows come last and never touch ``folder_files``: they are not part
        # of what a folder will transfer, so its size, status and counts stay
        # those of the synchronised children.
        self._merge_side_items(items, prefix, source=self._excluded, visible=self._show_excluded)
        self._merge_side_items(items, prefix, source=self._blocked, visible=self._show_not_applied)

        def sort_key(item: tuple[str, tuple[FileTransfer | None, dict]]) -> tuple[int, str]:
            name, (transfer, _folder_data) = item
            is_folder = transfer is None or transfer.filepath.endswith("/")
            return (0 if is_folder else 1, name.lower())

        sorted_items = sorted(items.items(), key=sort_key)
        return [(name, t, fd) for name, (t, fd) in sorted_items]

    def _merge_side_items(
        self,
        items: dict[str, tuple[FileTransfer | None, dict]],
        prefix: str,
        *,
        source: dict[str, FileTransfer],
        visible: bool,
    ) -> None:
        """Add this level's side rows (excluded, or direction-blocked).

        The two side lists have the same shape and the same rule, so they share
        one implementation: a side row is not part of what its parent transfers,
        so it must never move the parent's size, count or status.
        """
        if not visible:
            return
        for path, transfer in source.items():
            if prefix and not path.startswith(prefix):
                continue
            remainder = path[len(prefix) :].rstrip("/")
            if not remainder or "/" in remainder:
                continue
            if not self._show_hidden and remainder.startswith("."):
                continue
            # A path is either synchronised or side-listed, never both, so this
            # cannot overwrite a real row.
            items.setdefault(remainder, (transfer, {}))

    def pending_transfer_totals(self) -> tuple[float, float | None]:
        """Bytes the share still has to move, and their arrival estimate.

        The share-wide counterpart of a folder row: the cycle's work across the
        whole share, not the folder on screen, measured like a folder
        (``FolderWork`` in plan units, the estimate from ``_share_meter``) so
        the "left" figure and its time do not jump at every file boundary.
        """
        work = FolderWork(self._device_rates.current(time()), self._group_devices)
        for transfer in self._transfers.values():
            if not transfer.filepath.endswith("/"):
                work.add(transfer)
        _speed, eta = work.rates(self._share_meter, time())
        return work.remaining, eta

    def _aggregate_folder(
        self,
        files: list[FileTransfer],
        *,
        nested_dirs: Collection[str] = frozenset(),
        meter: FolderRateMeter | None = None,
        now: float | None = None,
    ) -> dict:
        """Aggregate data for a folder from its contained files.

        ``nested_dirs`` names the folders that have rows under them (see
        ``_get_items_at_current_level``): their own status is a verdict about the
        directory, not about the content, and only their children may speak for
        them. A leaf (empty) folder has no children, so its own status is the
        only description it has and stays in the aggregate.

        Progress is measured on the folder's transfer work in plan units
        (``FileTransfer.work_bytes`` / ``work_done``): files outside the work do
        not dilute it, and a child's wire total (compressed, delta, unknown)
        never rescales it. With a ``meter`` the speed and the time left are
        sampled from the folder's own cumulative counters; without one (or
        before the meter has measured) they fall back to the children's rates.
        """
        count = len(files)
        size_bytes = 0
        now = time() if now is None else now
        work = FolderWork(self._device_rates.current(now), self._group_devices)
        max_mtime = 0.0
        status_priority = _PRIORITY_NONE
        uploading = False
        sending = 0
        receiving = 0
        ops = {
            TransferStatus.TO_UPLOAD: 0,
            TransferStatus.TO_DOWNLOAD: 0,
            TransferStatus.TO_DELETE: 0,
            TransferStatus.TO_RENAME: 0,
        }

        # Runs once per child on every refresh: plain comparisons instead of the
        # ``max``/``min`` builtins (same result, ties and int/float included) and
        # one read of ``f.status``.
        priority_of = _STATUS_PRIORITY.get
        add_work = work.add
        for f in files:
            filepath = f.filepath
            is_folder = filepath.endswith("/")
            mtime = f.mtime
            if mtime > max_mtime:  # noqa: PLR1730 - see the loop comment
                max_mtime = mtime
            if is_folder and filepath.rstrip("/") in nested_dirs:
                continue
            if not is_folder:
                size = f.size
                if size > 0:
                    size_bytes += size
                add_work(f)
            status = f.status
            p = priority_of(status, _PRIORITY_NONE)
            if p < status_priority:  # noqa: PLR1730 - see the loop comment
                status_priority = p
            if status is TransferStatus.UPLOADING:
                uploading = True
            if status in ops:
                ops[status] += 1
            if status in IN_FLIGHT_STATUSES:
                # Direction of the activity in progress: the arrow the row carries,
                # or the status when the row was built without one. A row with
                # neither (a queued entry with no direction yet) is not counted.
                direction = f.direction
                if direction not in (DIR_UP, DIR_DOWN):
                    if status is TransferStatus.UPLOADING:
                        direction = DIR_UP
                    elif status is TransferStatus.DOWNLOADING:
                        direction = DIR_DOWN
                if direction == DIR_UP:
                    sending += 1
                elif direction == DIR_DOWN:
                    receiving += 1

        status_key = _folder_status_key(status_priority, sending, receiving)
        # The aggregate inherits the row rule: a folder still uploading a child
        # is never shown as finished.
        progress = clamp_upload_progress(work.progress, uploading=uploading)
        # A folder row is synthetic (no ``FileTransfer`` of its own), so without
        # its own estimate the Time left column stays empty for every folder —
        # the default view — even while its status reads "Receiving"/"Sending".
        speed, eta = work.rates(meter, now)

        return {
            "count": count,
            # The progress scale: the folder's transfer work in plan units.
            "work_bytes": work.total,
            "size_bytes": size_bytes,
            "mtime": max_mtime,
            "progress": progress,
            "status_key": status_key,
            "status_priority": status_priority,
            "speed": speed,
            "eta": eta,
            # In-flight direction counts: the Direction column and the status
            # label name what the folder is doing (send/receive/both).
            "sending": sending,
            "receiving": receiving,
            # Failed children, named beside the activity that outranks them.
            "errors": work.errors,
            # Planned-operation breakdown for the folder tooltip: a folder can
            # mix uploads/downloads/deletes, so the neutral aggregate status
            # alone does not say what will actually happen.
            "ops": {status: n for status, n in ops.items() if n},
        }

    def folder_summary(self, transfer: FileTransfer) -> dict | None:
        """Aggregate the properties of a folder row, or ``None`` for a file.

        The flat transfer map already holds every scanned file, so a folder's
        size, last modification, device coverage and last sync are derived from
        its children with no extra filesystem walk: the properties panel stays
        cheap even on a large tree. The status is aggregated too, so a directory
        whose files are all synced is not reported as "Local".
        """
        if not transfer.filepath.endswith("/"):
            return None
        prefix = transfer.filepath
        with QMutexLocker(self._transfers_mutex):
            children = [
                row
                for filepath, row in self._transfers.items()
                if filepath.startswith(prefix) and not filepath.endswith("/")
            ]
        summary = self._aggregate_folder(children)
        summary["devices"] = max((row.devices for row in children), default=-1)
        summary["holders"] = max((row.holders for row in children), default=-1)
        summary["last_synced_at"] = max((row.last_synced_at for row in children), default=0.0)
        if summary["mtime"] <= 0:
            # No child mtime (an empty folder): fall back to the directory's own.
            try:
                summary["mtime"] = os.stat(
                    os.path.join(self._base_directory, prefix.rstrip("/"))
                ).st_mtime
            except OSError:
                summary["mtime"] = transfer.mtime
        return summary

    def _schedule_refresh(self) -> None:
        """Schedule a debounced refresh of the view."""
        self._refresh_pending = True
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def _do_refresh_view(self) -> None:
        """Execute the pending refresh, unless a click is pending.

        During an active sync the table is rebuilt every few hundred ms.
        Replacing the item under the pointer between the two clicks of a
        double-click defeats folder navigation, so the rebuild waits for the
        click window to close.
        """
        if self._click_timer.isActive():
            self._refresh_pending = True
            self._refresh_timer.start(QApplication.doubleClickInterval())
            return
        if self._refresh_pending:
            self._refresh_pending = False
            self.refresh_view()

    def _release_finished_plan(self) -> None:
        """Unpin the cycle's ``plan_bytes`` once the share has no transfer work left.

        The pins keep a finished file in its folder's progress for as long as
        the cycle runs (a folder bar never drops when a child completes); the
        next cycle's progress must start from its own work only. The release is
        share-wide: between two files of a cycle the next one is still planned
        work, so the share is never idle mid-cycle.
        """
        if not self._plan_pinned:
            return
        with QMutexLocker(self._transfers_mutex):
            if any(t.status in TRANSFER_WORK_STATUSES for t in self._transfers.values()):
                return
            for transfer in self._transfers.values():
                transfer.plan_bytes = 0
                # A device may fetch its copy long after the others are done.
                if transfer.attempts and not transfer.is_run_open:
                    transfer.end_run()
        self._plan_pinned = False
        self._folder_meters.clear()
        self._share_meter = FolderRateMeter()
        self._device_rates = DeviceRates()
        self._cached_items = None

    def refresh_view(self) -> None:
        """Refresh the table to show items at the current navigation level."""
        self._refresh_timer.stop()
        self._refresh_pending = False

        # The share-wide count feeds the panel's "Pending (n)" label even while
        # the browser is showing a folder.
        # ``row_is_change`` inlined: this walks every row of the share on each
        # refresh, and a call per row costs more than the test itself.
        pending = 0
        for path, transfer in self._transfers.items():
            if (
                not path.endswith("/")
                and transfer is not None
                and transfer.status not in RESTING_STATUSES
            ):
                pending += 1
        self._pending_count = pending
        self._release_finished_plan()
        cache_key = (
            _PENDING_SCOPE_CACHE_KEY
            if self._pending_scope
            else f"{self._current_path}\x00{self._model.text_filter}"
        )
        # Use cached items if the scope/search/path hasn't changed and cache is valid
        if self._cached_path != cache_key or self._cached_items is None:
            self._cached_path = cache_key
            if self._pending_scope:
                self._cached_items = self._pending_items()
            elif self._model.text_filter:
                self._cached_items = self._search_items(self._current_path, self._model.text_filter)
            else:
                self._cached_items = self._get_items_at_current_level()

        items = self._cached_items
        if items is None:
            return

        # Constants for the whole refresh: the model renders every row from them.
        default_text_color = self.palette().color(QPalette.ColorRole.Text)
        dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
        status_palette = STATUS_COLORS_DARK if dark else STATUS_COLORS

        # The model reset drops the selection momentarily: the window would then
        # disable its File menu on every refresh and re-enable it a line later.
        # Suppress the intermediate notifications and publish the final state once.
        self._restoring_selection = True
        try:
            self._model.set_rows(
                items,
                connected=self._connected,
                default_text_color=default_text_color,
                status_palette=status_palette,
                direction_font=self._direction_font,
                verified_at=self._last_verified_at,
            )
            # Rebuild the display-key index from the model's final (possibly
            # sorted) row order so it never disagrees with what is on screen.
            self._row_index = {
                name: index for index, (name, _transfer, _folder) in enumerate(self._model.rows())
            }
            self._last_selected_row = -1

            # Fit the columns to their content once, before any user resizing.
            self._size_columns_to_contents()
            self._apply_sticky_selection()
        finally:
            self._restoring_selection = False
        self.selected_rows_changed.emit(self.selected_transfers())
        self.rows_refreshed.emit()

    def _get_transfer_at_row(self, row: int) -> FileTransfer | None:
        """Return the FileTransfer for the given row."""
        display_name = self._model.display_name(row)
        if display_name is None:
            return None
        full_path = f"{self._current_path}/{display_name}" if self._current_path else display_name
        return self._transfers.get(full_path) or self._transfers.get(full_path + "/")

    def _get_excluded_at_row(self, row: int) -> FileTransfer | None:
        """The excluded row's ``FileTransfer`` (it is never in ``_transfers``)."""
        display_name = self._model.display_name(row)
        if display_name is None:
            return None
        full_path = f"{self._current_path}/{display_name}" if self._current_path else display_name
        return self._excluded.get(full_path) or self._excluded.get(full_path + "/")

    def _transfer_for_row(self, row: int, *, synthesize: bool = False) -> FileTransfer | None:
        """Return the row's FileTransfer, synthesizing a virtual entry on demand.

        A row whose display name has no ``FileTransfer`` of its own is an
        aggregated folder (children on disk while the sync is stopped, or while
        browsing before a run). ``synthesize`` gives it a resting ``LOCAL``
        entry — the model renders these rows with the same ``LOCAL`` aggregate
        status — so the selection-driven surfaces (the window File menu and the
        row context menu) can act on the row exactly like on a catalogued one.
        """
        transfer = self._get_transfer_at_row(row)
        if transfer is not None:
            return transfer
        excluded = self._get_excluded_at_row(row)
        if excluded is not None:
            return excluded
        # The flat list holds files only: nothing to synthesize there.
        if self._pending_scope or not synthesize:
            return None
        display_name = self._model.display_name(row)
        if display_name is None:
            return None
        folder_path = (
            f"{self._current_path}/{display_name}/" if self._current_path else f"{display_name}/"
        )
        return FileTransfer(
            filepath=folder_path, direction="—", size=0, status=TransferStatus.LOCAL
        )

    def absolute_dir(self, rel_path: str) -> str:
        """Absolute path of a folder shown by the table (``""`` = the share root).

        The single place that joins the share root with a table-relative folder,
        so the breadcrumb actions and every row action resolve the same path.
        """
        return os.path.normpath(os.path.join(self._base_directory, rel_path))

    def _absolute_path(self, transfer: FileTransfer) -> str:
        """Build the absolute path of a transfer's file."""
        return self.absolute_dir(transfer.filepath)

    def copy_path(self, transfer: FileTransfer, *, relative: bool = False) -> str:
        """Copy the entry's path to the clipboard and return the copied text.

        ``relative`` copies the path inside the shared folder (the table's base
        directory); the default copies the absolute one. Both go through
        ``os.path.normpath`` because the wire keys use ``/`` separators and a
        folder key ends with ``/``: without it the host would get mixed
        separators and a trailing one.

        Used by the context menu and by the window's File menu
        (``main_window/actions.py::ActionsMixin._menu_file_copy_path``).
        """
        return self.copy_paths([transfer], relative=relative)

    def copy_paths(self, transfers: Sequence[FileTransfer], *, relative: bool = False) -> str:
        """Copy several paths to the clipboard, one per line, and return them.

        Same normalization as :meth:`copy_path`. A multi-selection copies every
        selected entry, so pasting it into a shell or a dialog yields the whole
        list instead of silently only the first row.
        """
        lines = [
            os.path.normpath(transfer.filepath if relative else self._absolute_path(transfer))
            for transfer in transfers
        ]
        text = "\n".join(lines)
        QGuiApplication.clipboard().setText(text)
        return text

    # ── Safety gating for file actions ───────────────────────────────────

    def _entry_is_busy(self, transfer: FileTransfer) -> bool:
        """True when the engine owns ``transfer``'s path, or any below a folder.

        Resting rows (``LOCAL``/``SYNCED``/``ERROR``/``COMPLETED``) are safe to
        mutate; planned (``TO_*``), queued (``QUEUED``) and in-flight
        (``DOWNLOADING``/``UPLOADING``/``TRANSFERRING``) ones must wait for the
        engine.
        A folder row's transfer carries an aggregate status that can look
        resting while a descendant is transferring, so a folder is checked
        against every entry below it.
        """
        if transfer.status in _BUSY_STATUSES:
            return True
        # Child keys all start with the folder key (``dir/f`` vs ``folder2/f``
        # cannot collide), so a prefix scan over the flat map is the whole test.
        return transfer.filepath.endswith("/") and self._subtree_is_busy(transfer.filepath)

    def _subtree_is_busy(self, folder_key: str) -> bool:
        """True when any row under the folder is busy (prefix scan)."""
        return any(
            path.startswith(folder_key) and path != folder_key
            for path, transfer in self._transfers.items()
            if transfer.status in _BUSY_STATUSES
        )

    def _entry_materialized(self, transfer: FileTransfer) -> bool:
        """True when the entry is expected to exist on disk right now.

        Incoming rows have no local file until the transfer commits and a
        DELETED row is already gone, so Copy to cannot work on them.
        """
        return transfer.status not in _UNMATERIALIZED_STATUSES

    def _copy_enabled(self, transfer: FileTransfer) -> bool:
        """True when Copy to can produce a real snapshot of the entry.

        The source must exist on disk (see ``_entry_materialized``) and a
        folder must not be busy below it: the copy would sweep the engine's
        ``.part`` staging files and export an incomplete tree. A busy *file*
        row stays copyable — the local file it reads is the snapshot asked for.
        """
        if not self._entry_materialized(transfer):
            return False
        return not (transfer.filepath.endswith("/") and self._entry_is_busy(transfer))

    def _rename_collides_with_engine(self, new_rel: str) -> bool:
        """True when renaming onto *new_rel* would race the engine.

        The selected row may be resting while the destination is not: a
        planned/in-flight transfer on that name would be clobbered by the
        ``os.rename`` (a folder with busy children would orphan them).
        """
        dest = self._transfers.get(new_rel) or self._transfers.get(new_rel + "/")
        if dest is not None and self._entry_is_busy(dest):
            return True
        return self._subtree_is_busy(new_rel + "/")

    # ── File context menu ─────────────────────────────────────────────────

    def _show_file_context_menu(self, pos) -> None:
        """Show right-click context menu for a file row."""
        menu = self._build_file_context_menu(pos)
        if menu is not None:
            menu.exec(self.viewport().mapToGlobal(pos))

    def _ignore_action_state(self, targets: Sequence[FileTransfer]) -> tuple[str, bool, str]:
        """Label, enabled state and refusal tooltip of the ignore-rule entry.

        One entry serves both directions — "exclude" for a synchronised row,
        "include again" for an excluded one — because a row is one or the other.
        The refusal reasons are spelled out rather than left to a mute grey item:
        the rules a user cannot change from here (a Settings extra pattern, an
        engine-owned file) must say where they *can* be changed.
        """
        if any(transfer.status is TransferStatus.EXCLUDED for transfer in targets):
            label = "ctx.include"
            reason = targets[0].exclusion
            if reason is not None and reason.kind == "internal":
                return label, False, "tip.ctx_ignore_internal"
            if reason is not None and reason.kind == "extra":
                return label, False, "tip.ctx_ignore_extra"
            if self._sync_active:
                return label, False, "tip.ctx_ignore_sync_active"
            if self._name_unwritable(targets):
                return label, False, "tip.ctx_ignore_name"
            return label, True, "tip.ctx_include"
        label = "ctx.exclude"
        if self._sync_active:
            return label, False, "tip.ctx_ignore_sync_active"
        if any(self._entry_is_busy(transfer) for transfer in targets):
            return label, False, "tip.ctx_ignore_busy"
        if self._name_unwritable(targets):
            return label, False, "tip.ctx_ignore_name"
        return label, True, "tip.ctx_exclude"

    @staticmethod
    def _name_unwritable(targets: Sequence[FileTransfer]) -> bool:
        """True when a selected name cannot be written as one ignore rule."""
        return any(
            "\n" in transfer.filepath or "\r" in transfer.filepath or "\\" in transfer.filepath
            for transfer in targets
        )

    def _build_file_context_menu(self, pos) -> QMenu | None:
        """Build the row context menu (``None`` when the click misses a row).

        Split from the ``exec`` so the entry order can be asserted in tests.
        """
        index = self.indexAt(pos)
        if not index.isValid():
            return None
        row = index.row()
        primary = self._transfer_for_row(row, synthesize=True)
        if primary is None:
            return None

        # Right-clicking inside the selection acts on all of it; right-clicking a
        # row outside the selection acts on that row alone (standard desktop
        # behaviour: the click replaces the selection).
        selected_rows = {item.row() for item in self.selectionModel().selectedRows()}
        targets = self.selected_transfers() if row in selected_rows else []
        if not targets:
            targets = [primary]
        single = len(targets) == 1
        is_dir = primary.filepath.endswith("/")
        any_busy = any(self._entry_is_busy(transfer) for transfer in targets)
        # An excluded row is not part of the sync: asking the engine to send,
        # receive, rename or trash it would be an action the rules refuse.
        any_excluded = any(transfer.status is TransferStatus.EXCLUDED for transfer in targets)
        # A scoped run covers one folder: a selection of files in the current
        # folder qualifies, two different subfolders do not.
        same_scope = len({selection_subdir(transfer.filepath) for transfer in targets}) == 1

        menu = QMenu(self)
        # A refused entry explains itself through its tooltip; QMenu hides them
        # unless asked, and a greyed row with no reason is what made "Move to
        # trash" look randomly unavailable.
        menu.setToolTipsVisible(True)

        def add(text, handler, *, enabled=True, tip=None):
            action = menu.addAction(text, handler)
            action.setEnabled(enabled)
            if tip:
                action.setToolTip(tip)
            return action

        add(tr("ctx.open"), lambda: self._ctx_open(primary), enabled=single)
        add(tr("ctx.open_containing"), lambda: self._ctx_open_containing(primary), enabled=single)
        if not is_dir:
            add(tr("ctx.open_with"), lambda: self.open_with(primary), enabled=single)
        menu.addSeparator()
        # A refusal is explained instead of leaving a mute grey row.
        if any_excluded:
            send_receive_tip = tr("tip.excluded_action")
        elif not same_scope:
            send_receive_tip = tr("tip.send_receive_same_folder")
        else:
            send_receive_tip = None
        send_receive_enabled = not self._sync_active and same_scope and not any_excluded
        add(
            tr("action.send_now"),
            lambda: self.send_selection_requested.emit(primary.filepath),
            enabled=send_receive_enabled,
            tip=send_receive_tip,
        )
        add(
            tr("action.receive_now"),
            lambda: self.receive_selection_requested.emit(primary.filepath),
            enabled=send_receive_enabled,
            tip=send_receive_tip,
        )
        menu.addSeparator()
        # A policy change, not a file operation: it edits the folder's ignore
        # rules, which is why it sits with the run controls rather than among the
        # actions that move bytes.
        label_key, ignore_enabled, ignore_tip = self._ignore_action_state(targets)
        add(
            tr(label_key),
            lambda: self.ignore_rule_toggle_requested.emit(list(targets)),
            enabled=ignore_enabled,
            tip=tr(ignore_tip) if ignore_tip else None,
        )
        menu.addSeparator()
        # ``_copy_enabled`` already refuses only the cases a snapshot cannot be
        # taken from (missing entry, folder with busy children); a busy single
        # file stays copyable, so this must not add an "any busy" veto.
        add(
            tr("ctx.copy_to"),
            lambda: self._copy_to_many(targets),
            enabled=not any_excluded and all(self._copy_enabled(t) for t in targets),
        )
        add(tr("ctx.copy_path"), lambda: self.copy_paths(targets))
        add(tr("ctx.copy_path_relative"), lambda: self.copy_paths(targets, relative=True))
        add(
            tr("ctx.rename"),
            lambda: self._ctx_rename(primary),
            enabled=single and not any_busy and not any_excluded and self._mutations_enabled,
        )
        menu.addSeparator()
        trash_enabled, trash_reason = self.trash_availability(targets)
        add(
            tr("ctx.trash"),
            lambda: self._trash_many(targets),
            enabled=trash_enabled,
            tip=tr(trash_reason) if trash_reason else None,
        )
        menu.addSeparator()
        add(tr("ctx.properties"), lambda: self._ctx_properties(primary), enabled=single)
        return menu

    def _ctx_open(self, transfer: FileTransfer) -> None:
        """Open the entry: navigate into a folder, open a file with the default app."""
        if transfer.filepath.endswith("/"):
            # A folder is opened by navigating into it inside the file panel
            # (same as a double-click), not by launching the OS file manager.
            self.navigate_to(transfer.filepath)
            return
        open_local_path(self, self._absolute_path(transfer))

    def _ctx_open_containing(self, transfer: FileTransfer) -> None:
        """Reveal the entry in the OS file manager (its containing folder)."""
        abs_path = self._absolute_path(transfer)
        containing = os.path.dirname(abs_path.rstrip("/"))
        open_local_path(self, containing)

    def open_with(self, transfer: FileTransfer) -> None:
        """Open the system 'Open With' dialog for the file."""
        abs_path = self._absolute_path(transfer)
        system = platform.system()
        try:
            if system == "Linux":
                self._open_with_linux(abs_path)
            elif system == "Darwin":
                script = f'set theFile to POSIX file "{abs_path}"\nset theApp to choose application with prompt "Open With" as alias\ntell application (POSIX path of (theApp as text))\n  open theFile\nend tell'
                subprocess.Popen(
                    ["osascript", "-e", script],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            elif system == "Windows":
                subprocess.Popen(
                    ["rundll32.exe", "shell32.dll,OpenAs_RunDLL", abs_path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    **no_console_kwargs(),
                )
            else:
                open_local_path(self, abs_path)
        except Exception as exc:
            QMessageBox.warning(
                self, tr("ctx.error_title"), tr("ctx.error_open_with").format(error=str(exc))
            )

    @staticmethod
    def _open_with_linux(abs_path: str) -> None:
        """Open the 'Open With' app chooser via XDG Desktop Portal."""
        from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusUnixFileDescriptor

        fd = os.open(abs_path, os.O_RDONLY)
        try:
            descriptor = QDBusUnixFileDescriptor(fd)
        finally:
            os.close(fd)

        msg = QDBusMessage.createMethodCall(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.OpenURI",
            "OpenFile",
        )
        msg.setArguments(["", descriptor, {"ask": True}])
        bus = QDBusConnection.sessionBus()
        reply = bus.call(msg)
        if reply.type() == QDBusMessage.MessageType.ErrorMessage:
            raise RuntimeError(reply.errorMessage())

    def _copy_to_many(self, transfers: Sequence[FileTransfer]) -> None:
        """Copy every entry to one user-chosen directory.

        Guarded like the context menu (``_copy_enabled``): the window File menu
        also lands here, whose enabled state can lag a transfer that only just
        started, so the snapshot is never taken off a missing or incomplete
        entry. One directory picker and one confirmation cover the whole batch;
        a failed item never stops the others, and the summary reports the count.
        """
        allowed = [transfer for transfer in transfers if self._copy_enabled(transfer)]
        if not allowed:
            return
        first_abs = self._absolute_path(allowed[0])
        dest_dir = QFileDialog.getExistingDirectory(
            self, tr("ctx.copy_dialog_title"), os.path.dirname(first_abs)
        )
        if not dest_dir:
            return
        if not self._copy_confirmation(allowed, dest_dir):
            return
        plan, clashes = self._build_copy_plan(allowed, dest_dir)
        if clashes and not self._overwrite_confirmation(clashes, dest_dir):
            return
        copied, failures = self._execute_copy_plan(plan, dest_dir)
        self._report_copy_result(allowed, copied, failures)

    def _copy_confirmation(self, allowed: Sequence[FileTransfer], dest_dir: str) -> bool:
        if len(allowed) == 1:
            message = tr("ctx.confirm_copy").format(
                name=allowed[0].filepath.rstrip("/"), dest=dest_dir
            )
        else:
            message = tr("ctx.confirm_copy_many", len(allowed)).format(dest=dest_dir)
        return _confirm_dialog(self, tr("ctx.confirm_copy_title"), message)

    def _overwrite_confirmation(self, clashes: list[str], dest_dir: str) -> bool:
        if len(clashes) == 1:
            message = tr("ctx.confirm_overwrite").format(name=clashes[0], dest=dest_dir)
        else:
            message = tr("ctx.confirm_overwrite_many", len(clashes)).format(dest=dest_dir)
        return _confirm_dialog(self, tr("ctx.confirm_overwrite_title"), message)

    def _build_copy_plan(
        self, allowed: Sequence[FileTransfer], dest_dir: str
    ) -> tuple[list[tuple[FileTransfer, str, str, bool]], list[str]]:
        """Resolve every destination first, so the overwrite question is asked once."""
        plan: list[tuple[FileTransfer, str, str, bool]] = []
        clashes: list[str] = []
        for transfer in allowed:
            abs_path = self._absolute_path(transfer)
            item_name = os.path.basename(abs_path.rstrip("/"))
            dest_path = os.path.join(dest_dir, item_name)
            exists = os.path.exists(dest_path)
            if exists:
                clashes.append(item_name)
            plan.append((transfer, abs_path, dest_path, exists))
        return plan, clashes

    @staticmethod
    def _execute_copy_plan(
        plan: list[tuple[FileTransfer, str, str, bool]], dest_dir: str
    ) -> tuple[int, list[str]]:
        """Copy each planned item; a failure never stops the others."""
        copied = 0
        failures: list[str] = []
        for _transfer, abs_path, dest_path, exists in plan:
            try:
                if exists:
                    if os.path.isdir(dest_path) and not os.path.islink(dest_path):
                        shutil.rmtree(dest_path)
                    else:
                        os.remove(dest_path)
                if os.path.isdir(abs_path):
                    shutil.copytree(abs_path, dest_path)
                else:
                    shutil.copy2(abs_path, dest_dir)
            except Exception as exc:
                failures.append(str(exc))
            else:
                copied += 1
        return copied, failures

    def _report_copy_result(
        self, allowed: Sequence[FileTransfer], copied: int, failures: list[str]
    ) -> None:
        if failures:
            if len(allowed) == 1:
                message = tr("ctx.error_copy").format(error=failures[0])
            else:
                message = tr("ctx.copy_many_failed", len(failures))
            QMessageBox.warning(self, tr("ctx.error_title"), message)
        elif copied > 1:
            QMessageBox.information(
                self, tr("ctx.copy_dialog_title"), tr("ctx.copy_many_done", copied)
            )

    def _ctx_rename(self, transfer: FileTransfer) -> None:
        if not self._mutations_enabled:
            return
        """Show a rename dialog and rename the file on disk.

        No-op while the engine owns the path (see ``_entry_is_busy``): the
        context menu greys the action and the window File menu shares the
        guard, so a rename can never race a transfer on the same path.
        """
        if self._entry_is_busy(transfer):
            return
        old_name = transfer.filename
        dot_idx = old_name.rfind(".")
        new_name = ask_name(
            self,
            title=tr("ctx.rename_title"),
            label=tr("ctx.rename_label"),
            accept_text_key="ctx.rename_btn",
            initial=old_name,
            # Select the stem, not the extension, so typing keeps the suffix.
            selection=(0, dot_idx) if dot_idx > 0 else None,
        )
        if not new_name or new_name == old_name:
            return
        self._apply_rename(transfer, new_name)

    def _apply_rename(self, transfer: FileTransfer, new_name: str) -> None:
        """Rename *transfer* to *new_name* on disk and re-key the row.

        Split from ``_ctx_rename`` so the path validation and the destination
        collision guard are testable without driving the dialog.
        """
        abs_path = self._absolute_path(transfer)
        # Reject names that contain path separators or traversal components
        # (slash, backslash, "..", null byte), preventing arbitrary filesystem
        # escape from the sync directory.
        if (
            os.path.sep in new_name
            or (os.path.altsep is not None and os.path.altsep in new_name)
            or ".." in new_name
            or "\x00" in new_name
        ):
            QMessageBox.warning(
                self,
                "Invalid Name",
                "The file name cannot contain path separators or traversal sequences.",
            )
            return
        # rstrip trailing slash from abs_path before dirname: for directories
        # dirname would otherwise drop the slash and join the wrong path.
        abs_path_rstripped = abs_path.rstrip("/")
        new_abs = os.path.join(os.path.dirname(abs_path_rstripped), new_name)
        # Handle directories: filepath ends with "/"
        is_dir = transfer.filepath.endswith("/")
        parent = transfer.path
        new_rel = (
            (f"{parent}/{new_name}/" if parent else f"{new_name}/")
            if is_dir
            else (f"{parent}/{new_name}" if parent else new_name)
        )
        if self._rename_collides_with_engine(new_rel):
            QMessageBox.warning(self, tr("ctx.rename_title"), tr("ctx.rename_busy_dest"))
            return
        try:
            os.rename(abs_path, new_abs)
        except Exception as exc:
            QMessageBox.warning(
                self, tr("ctx.error_title"), tr("ctx.error_rename").format(error=str(exc))
            )
            return
        # The rename is on disk. Re-keying the row and refreshing the view must
        # never turn a successful rename into a failure dialog: during an active
        # sync the engine can already have removed or re-keyed the row, so the
        # pop runs defensively under the same lock the engine-driven rename path
        # (``rename_file``) uses.
        old_rel = transfer.filepath
        with QMutexLocker(self._transfers_mutex):
            self._transfers.pop(old_rel, None)
            transfer.filepath = new_rel
            self._transfers[new_rel] = transfer
        self._cached_items = None  # Invalidate cache
        self.refresh_view()

    def _trash_blocked_reason(self) -> str | None:
        """Why no entry in this folder can be trashed at all, as a message key.

        A temporary share forbids every mutation and a device that keeps
        deletions removes nothing: both refuse the whole operation, unlike a busy
        entry, which is only skipped.
        """
        if not self._mutations_enabled:
            return "ctx.trash_temporary"
        if get_deletion_policy() == "keep":
            return "ctx.trash_inert"
        return None

    def trash_availability(self, transfers: Sequence[FileTransfer]) -> tuple[bool, str | None]:
        """Whether this selection can go to the app's trash, and why not.

        The single rule behind the row menu, the File menu (with its ``Delete``
        shortcut) and :meth:`_trash_many`, so the three can never disagree about
        the same selection: an excluded row is not part of the sync, a busy one
        belongs to the engine, and :meth:`_trash_blocked_reason` covers the
        folder-wide refusals. Returns ``(enabled, reason_key)``; the callers show
        the key as the action's tooltip.
        """
        if not transfers:
            return False, None
        blocked = self._trash_blocked_reason()
        if blocked is not None:
            return False, blocked
        if any(transfer.status is TransferStatus.EXCLUDED for transfer in transfers):
            return False, "tip.excluded_action"
        if any(self._entry_is_busy(transfer) for transfer in transfers):
            return False, "ctx.trash_busy"
        return True, None

    def _trash_many(self, transfers: Sequence[FileTransfer]) -> None:
        """Move every entry into the app's trash behind ONE confirmation.

        The bytes go to the device-local store the sync engine uses for its own
        deletions (ADR-0056), through one ``hsync trash add`` for the whole
        selection: the removal stays a normal deletion — recorded with origin
        ``user``, restorable from **Sync → Trash…** — and the client does the
        moving, so there is no platform helper here (no ``gio``, no AppleScript,
        no Win32 call) and spaces, quotes or non-ASCII names cannot be mangled.

        No-op for the entries the engine owns: trashing a file with a transfer
        in flight resurrects it at the next commit, and deleting a folder with
        transfers inside would orphan the in-flight rows. The busy ones are
        skipped, and the confirmation states how many entries are actually moved
        so the user is never asked to confirm more than will happen.

        Refused outright when the folder cannot be trashed at all
        (`_trash_blocked_reason`: a temporary share, or a device that keeps
        deletions — there the removal would leave only the other devices holding
        the file, and the next cycle would bring it back).

        The confirmation states the outcome before it happens — the entry goes
        now, the other devices follow at the next sync, the bytes stay restorable
        from **Sync → Trash…** — and a batch parked with no run active emits
        :attr:`trash_queued` so the window can report when it will apply.

        The call is a subprocess and runs off the UI thread (``AsyncCall``): a
        selection of hundreds of files must not freeze the window while the
        client parks them. One call is in flight at a time.
        """
        if self._trash_batch:
            return
        blocked = self._trash_blocked_reason()
        if blocked is not None:
            QMessageBox.warning(self, tr("ctx.error_title"), tr(blocked))
            return
        allowed = [transfer for transfer in transfers if not self._entry_is_busy(transfer)]
        if not allowed:
            return
        if len(allowed) == 1:
            message = tr("ctx.confirm_trash").format(name=allowed[0].filepath.rstrip("/"))
        else:
            message = tr("ctx.confirm_trash_many", len(allowed))
        if not _confirm_dialog(self, tr("ctx.confirm_trash_title"), message):
            return

        binary = find_hsync_binary()
        folder = str(self._base_directory or "")
        if not binary or not folder:
            QMessageBox.warning(
                self,
                tr("ctx.error_title"),
                tr("ctx.trash_many_failed", len(allowed)),
            )
            return

        self._trash_batch = {
            self._absolute_path(transfer): transfer.filepath for transfer in allowed
        }
        paths = list(self._trash_batch)
        if self._trash_call is None:
            self._trash_call = AsyncCall(self)
            self._trash_call.done.connect(self._on_trash_added)
        self._trash_call.start(lambda: trash_add(binary, folder, paths))

    @Slot(object)
    def _on_trash_added(self, result: object) -> None:
        """Drop the rows the client parked and report the refusals."""
        batch, self._trash_batch = self._trash_batch, {}
        if not isinstance(result, TrashAddResult) or not result.ok:
            message = result.message if isinstance(result, TrashAddResult) else ""
            if not message:
                message = tr("ctx.trash_many_failed", len(batch))
            QMessageBox.warning(self, tr("ctx.error_title"), message)
            return
        trashed = [batch[path] for path in result.added if path in batch]
        if trashed:
            self._remove_files(trashed)
            if not self._sync_active:
                self.trash_queued.emit(len(trashed))
        if not result.failed:
            return
        if len(batch) == 1:
            message = tr("ctx.error_trash").format(
                error=result.failed[0][1] or next(iter(batch.values()), "")
            )
        else:
            message = tr("ctx.trash_many_failed", len(result.failed))
        QMessageBox.warning(self, tr("ctx.error_title"), message)

    def _ctx_properties(self, transfer: FileTransfer) -> None:
        """Open the properties panel."""
        self.properties_requested.emit(transfer)

    def add_transfer(self, transfer: FileTransfer) -> None:
        """Add or update a transfer in the table."""
        self._cancel_pending_delete(transfer.filepath)
        with QMutexLocker(self._transfers_mutex):
            self._transfers[transfer.filepath] = transfer
        self._cached_items = None  # Invalidate cache
        self.refresh_view()

    def clear_transfers(self) -> None:
        """Clear all transfers from the table."""
        self._cancel_all_pending_deletes()
        with QMutexLocker(self._transfers_mutex):
            self._transfers.clear()
            # A reload reclassifies every path: the previous run's blocked rows
            # must not linger (a path is either synchronised or blocked).
            self._blocked.clear()
        # A reload walks the folder again for the excluded rows (the rules or
        # the content may have changed), so the previous walk must not linger.
        self._excluded.clear()
        self._cached_items = None  # Invalidate cache
        self._row_index.clear()
        self._clear_sticky_selection()
        self._current_path = ""
        self._nav_history = [""]
        self._nav_index = 0
        self._model.set_rows(
            [],
            connected=self._connected,
            default_text_color=self.palette().color(QPalette.ColorRole.Text),
            status_palette=STATUS_COLORS,
            direction_font=self._direction_font,
        )

    def status_snapshot(self) -> dict[str, FileTransfer]:
        """Copies of the rows that carry a classification, keyed by path.

        A local rescan rebuilds the tree from scratch and its rows are plain
        ``LOCAL`` placeholders (``TransferStatus.LOCAL`` means "exists here,
        status unknown"), so the classifications already known would be lost —
        and they come back only with the next comparison. The caller keeps this
        snapshot across the rebuild and hands it to ``add_transfers_batch``; a
        ``LOCAL`` row carries nothing worth keeping.
        """
        with QMutexLocker(self._transfers_mutex):
            return {
                path: replace(transfer)
                for path, transfer in self._transfers.items()
                if transfer.status is not TransferStatus.LOCAL
            }

    def restore_planned(self, snapshot: dict[str, FileTransfer], matcher: IgnoreMatcher) -> None:
        """Put back the rows of *snapshot* whose file is not on disk yet.

        A rescan re-adds only what it finds on disk, so a pending download would
        leave the list until its first byte. *matcher* drops the paths the
        ignore rules now exclude: no engine event would ever settle them.
        """
        self.add_transfers_batch(
            [
                transfer
                for path, transfer in snapshot.items()
                if transfer.status in _ABSENT_PLANNED_STATUSES
                and is_synced_entry(
                    matcher, os.path.join(self._base_directory, path), is_dir=path.endswith("/")
                )
            ]
        )

    def add_transfers_batch(
        self,
        transfers: list[FileTransfer],
        *,
        known: dict[str, FileTransfer] | None = None,
    ) -> None:
        """Add multiple transfers efficiently.

        ``known`` carries the classifications a previous table generation held
        for these paths (see ``status_snapshot``): a scanned row is a
        placeholder, so it must never downgrade a row the engine already
        classified — including one classified *while* the scan runs. The
        scanned row still wins on what the filesystem says (size, mtime).
        """
        if not transfers:
            return
        for transfer in transfers:
            self._cancel_pending_delete(transfer.filepath)
        with QMutexLocker(self._transfers_mutex):
            for transfer in transfers:
                previous = self._classified_row(transfer.filepath, known)
                self._transfers[transfer.filepath] = (
                    replace(previous, size=transfer.size, mtime=transfer.mtime)
                    if previous is not None
                    else transfer
                )
        self._cached_items = None  # Invalidate cache
        self._schedule_refresh()

    def _classified_row(
        self, filepath: str, known: dict[str, FileTransfer] | None
    ) -> FileTransfer | None:
        """The last classified row for ``filepath``, from this table or ``known``.

        Called with the transfer lock held. A live row wins: it is the more
        recent report (an event that landed while the scan was running).
        """
        for candidate in (self._transfers.get(filepath), (known or {}).get(filepath)):
            if candidate is not None and candidate.status is not TransferStatus.LOCAL:
                return candidate
        return None

    def update_file_status(
        self,
        filepath: str,
        status: str,
        size: int = 0,
        mtime: float = 0.0,
        *,
        holders: int = -1,
        devices: int = -1,
        synced_at: int = 0,
        preview: bool = False,
    ) -> None:
        """Update or add a file with the given status.

        ``holders``/``devices`` carry the device coverage a serving pass reports
        (-1 when the pass has no per-device view). ``synced_at`` is the engine's
        record of when this device agreed on the path (epoch seconds, 0 = none):
        the row's "last synced" is that value, never a clock read here, so it
        survives a restart and cannot claim a sync the engine does not hold. A
        status that must not downgrade an in-flight row is ignored: ``preview`` names a dry-run status
        (it must never hide the live progress of a transfer a reconnect-triggered
        preview would otherwise override), and any *planned* status
        (``_PLANNED_STATUSES``) is a comparison claim about a transfer that has
        not necessarily finished. Only a terminal event ends a transferring row —
        except when that row has gone stale (no progress for
        ``IN_FLIGHT_STALE_SECONDS``): then its engine event was lost, so any
        status answer, preview included, is allowed to resolve the frozen row.
        """
        transfer_status, direction = _VERDICTS.get(status, (TransferStatus.LOCAL, DIR_NONE))

        # A direction-blocked verdict is diagnostic (never planned): it lives in
        # its own map, shown only behind the "show not applied" view option, and
        # never reaches the aggregation, the plan or a transfer action.
        if transfer_status in (
            TransferStatus.TO_DOWNLOAD_BLOCKED,
            TransferStatus.TO_UPLOAD_BLOCKED,
        ):
            self._store_blocked(filepath, transfer_status, size, mtime, holders, devices)
            return

        # A live fact, or a plan to fetch the path, means it came back after the
        # deletion; any other comparison verdict may predate it.
        if not preview or transfer_status is TransferStatus.TO_DOWNLOAD:
            self._cancel_pending_delete(filepath)

        with QMutexLocker(self._transfers_mutex):
            # A path is either synchronised or blocked, never both: a real
            # verdict supersedes a stale diagnostic row for the same path.
            self._blocked.pop(filepath, None)
            if filepath in self._transfers:
                t = self._transfers[filepath]
                in_flight = t.status in (
                    TransferStatus.DOWNLOADING,
                    TransferStatus.UPLOADING,
                )
                now = time()
                stale = (
                    in_flight
                    and t.last_progress_at > 0
                    and now - t.last_progress_at >= IN_FLIGHT_STALE_SECONDS
                )
                if in_flight and not stale and (preview or transfer_status in _PLANNED_STATUSES):
                    t.note_coverage(holders, devices)
                    return
                if preview and t.attempts and size in (0, t.size):
                    t.note_coverage(holders, devices)
                # Some devices are served and others are not: a verdict on the same
                # content does not restart their shared progress.
                partly_served = preview and t.unstarted > 0 and size in (0, t.size)
                t.status = transfer_status
                t.direction = direction
                if size:
                    t.size = size
                if mtime:
                    t.mtime = mtime
                t.holders = holders
                t.devices = devices
            else:
                t = FileTransfer(
                    filepath=filepath,
                    direction=direction,
                    size=size,
                    status=transfer_status,
                    mtime=mtime,
                    holders=holders,
                    devices=devices,
                )
                self._transfers[filepath] = t
                partly_served = False
            if not (
                partly_served
                and transfer_status in (TransferStatus.TO_UPLOAD, TransferStatus.SYNCED)
            ):
                t.end_run()
                if transfer_status in (TransferStatus.TO_DOWNLOAD, TransferStatus.TO_UPLOAD):
                    # A (re)planned transfer starts from nothing: the counters of an
                    # earlier transfer of this path must not read as moved work.
                    t.reset_run()
                    t.plan_bytes = 0
                    t.pin_plan()
                    self._plan_pinned = True
            if transfer_status is TransferStatus.SYNCED:
                # The engine's record of this path's last agreement; 0 means it
                # holds none, which the detail pane renders as "—".
                t.last_synced_at = float(synced_at)
        self._cached_items = None  # Invalidate cache
        # Preview/status events arrive one per file; together with the O(rows)
        # rebuild this was quadratic (one full refresh per file). Coalesce them
        # through the same debounce the batch/progress paths already use.
        self._schedule_refresh()

    def mark_deleted(self, filepath: str) -> None:
        """Defer the deleted marker so a rename does not flash it.

        A rename can reach the UI as a ``deleted`` event followed by the
        correlated ``rename`` a moment later; holding the marker briefly lets
        :meth:`rename_file` cancel it, so a renamed row never shows "deleted"
        before reappearing under its new name. A genuine delete shows the marker
        after the grace and is then removed.
        """
        self._cancel_pending_delete(filepath)
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda p=filepath: self._commit_deleted(p))
        self._pending_deletes[filepath] = timer
        timer.start(_DELETE_DISPLAY_GRACE_MS)

    def _cancel_pending_delete(self, filepath: str) -> None:
        """Drop a scheduled deleted marker for *filepath* (a rename or return)."""
        timer = self._pending_deletes.pop(filepath, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def _cancel_all_pending_deletes(self) -> None:
        for timer in self._pending_deletes.values():
            timer.stop()
            timer.deleteLater()
        self._pending_deletes.clear()

    def _commit_deleted(self, filepath: str) -> None:
        """Show the deleted marker for a pending deletion, then remove the row."""
        self._pending_deletes.pop(filepath, None)
        with QMutexLocker(self._transfers_mutex):
            transfer = self._transfers.get(filepath)
            if transfer is None:
                return
            transfer.status = TransferStatus.DELETED
            transfer.direction = DIR_DELETE
        # A mass deletion marks thousands of rows in one burst; a full rebuild
        # per row would be quadratic, so coalesce through the same debounce the
        # per-file status path uses.
        self._cached_items = None
        self._schedule_refresh()
        # Show the marker for a moment, then remove the row. The timer is
        # parented to the table so it is destroyed with the widget instead of
        # firing into a deleted C++ object (window closed or test teardown
        # before the delay elapses).
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._remove_file(filepath))
        timer.start(_DELETED_MARKER_MS)

    def _remove_file(self, filepath: str) -> None:
        """Remove one file whose deleted marker expired (deferred rebuild).

        A path that came back while the marker was shown keeps its row.
        """
        with QMutexLocker(self._transfers_mutex):
            transfer = self._transfers.get(filepath)
            if transfer is not None and transfer.status is not TransferStatus.DELETED:
                return
        self._remove_files([filepath], deferred=True)

    def _remove_files(self, filepaths: Sequence[str], *, deferred: bool = False) -> None:
        """Remove several files from the table with a single rebuild.

        A multi-selection trash/copy removes N rows at once and drops them
        immediately; with *deferred* the rebuild goes through the debounce
        instead. The deleted-marker path removes one row per expiring marker, so a
        mass deletion would otherwise rebuild the whole table once per row.
        """
        for filepath in filepaths:
            self._cancel_pending_delete(filepath)
        removed = False
        with QMutexLocker(self._transfers_mutex):
            for filepath in filepaths:
                if self._transfers.pop(filepath, None) is not None:
                    removed = True
        if not removed:
            return
        self._cached_items = None  # Invalidate cache
        if deferred:
            self._schedule_refresh()
        else:
            self.refresh_view()

    def rename_file(
        self,
        old_path: str,
        new_path: str,
        mtime: float = 0.0,
    ) -> None:
        """Handle a file rename."""
        # A pending deleted marker on either side belongs to the same move: do not
        # flash "deleted" before the row reappears under its new name.
        self._cancel_pending_delete(old_path)
        self._cancel_pending_delete(new_path)
        old_size = 0
        old_mtime = 0.0
        with QMutexLocker(self._transfers_mutex):
            if old_path in self._transfers:
                old_size = self._transfers[old_path].size
                old_mtime = self._transfers[old_path].mtime
                del self._transfers[old_path]
            if new_path in self._transfers:
                t = self._transfers[new_path]
                t.end_run()
                t.status = TransferStatus.SYNCED
                t.direction = DIR_RENAME
                if old_size:
                    t.size = old_size
                if mtime:
                    t.mtime = mtime
                elif old_mtime:
                    # Preserve the previous mtime when the filesystem read
                    # failed (a rename does not change it).
                    t.mtime = old_mtime
            else:
                t = FileTransfer(
                    filepath=new_path,
                    direction=DIR_RENAME,
                    size=old_size,
                    status=TransferStatus.SYNCED,
                    mtime=mtime or old_mtime,
                )
                self._transfers[new_path] = t
        self._cached_items = None  # Invalidate cache
        self.refresh_view()

    def remove_transfers(self, filepaths: Iterable[str]) -> None:
        """Remove many rows under one lock with a single debounced rebuild.

        The consistency pass detects local deletions in a loop; removing them
        one by one would rebuild the whole table per row.
        """
        changed = False
        with QMutexLocker(self._transfers_mutex):
            for filepath in filepaths:
                if filepath in self._transfers:
                    del self._transfers[filepath]
                    changed = True
        if changed:
            self._cached_items = None  # Invalidate cache
            self._schedule_refresh()

    def note_transfer_completed(self, transfer_id: str) -> None:
        """Remember a completed attempt, so its trailing samples are ignored."""
        if not transfer_id:
            return
        self._ended_transfers[transfer_id] = None
        if len(self._ended_transfers) > _ENDED_TRANSFERS_MAX:
            del self._ended_transfers[next(iter(self._ended_transfers))]

    def set_group_devices(self, count: int) -> None:
        """How many other devices fetch from this one (0 when it is not serving)."""
        self._group_devices = max(0, count)

    def coverage_after(self, filepath: str, *, sent: bool) -> tuple[int, int]:
        """Device coverage (holders, devices) of a file whose transfer just settled.

        Holds until the next comparison: every device got a file this one sent,
        and only the sender has one it received.
        """
        transfer = self._transfers.get(filepath)
        devices = self._group_devices or (transfer.devices if transfer is not None else 0)
        if devices <= 0:
            return -1, -1
        return (devices if sent else 1), devices

    def has_failed_attempt(self, filepath: str) -> bool:
        """Whether a device still lacks *filepath* because its transfer failed."""
        transfer = self._transfers.get(filepath)
        return transfer is not None and transfer.has_failed_attempt

    def _content_version(self, filepath: str) -> tuple[int, int] | None:
        """(mtime, size) of the file on disk, ``None`` when it cannot be read."""
        if not self._base_directory:
            return None
        try:
            stat = os.stat(os.path.join(self._base_directory, filepath))
        except OSError:
            return None
        return stat.st_mtime_ns, stat.st_size

    def complete_attempt(self, filepath: str, transfer_id: str) -> bool:
        """End one device's copy; return whether the whole row is settled.

        A serving device sends a file once per device, so the first completion is
        not the row's: the row stays in flight while another device is fetching,
        and goes back to planned while one has yet to start. An untagged
        completion cannot be told apart and settles the row.
        """
        self.note_transfer_completed(transfer_id)
        now = time()
        with QMutexLocker(self._transfers_mutex):
            t = self._transfers.get(filepath)
            if t is None or not transfer_id:
                return True
            if not t.attempts:
                if t.status is not TransferStatus.TO_UPLOAD:
                    return True
                t.reset_run()
                t.unstarted = t.devices_to_reach(self._group_devices)
            if t.direction != DIR_UP:
                return True
            others_moving = t.finish_attempt(transfer_id, AttemptState.DONE, now)
            self._note_device_advance(t, transfer_id, now)
            if others_moving:
                if t.handed_over:
                    self._upload_commit_timer.start()
            elif t.has_failed_attempt:
                t.status = TransferStatus.ERROR
            elif t.unstarted:
                t.status = TransferStatus.TO_UPLOAD
            else:
                return True
        self._cached_items = None  # Invalidate cache
        self._schedule_refresh()
        return False

    def _note_device_advance(self, transfer: FileTransfer, transfer_id: str, now: float) -> None:
        """Feed the receiving device's rate with what an attempt just delivered."""
        device, advance = transfer.take_advance(transfer_id)
        if device:
            self._device_rates.note(device, advance, now)

    def postpone_attempt(self, filepath: str, transfer_id: str) -> None:
        """End an outgoing attempt whose file changed under it, without an error.

        The device fetches the new version on its own, so the row goes on with the
        others or waits as planned work.
        """
        self.note_transfer_completed(transfer_id)
        with QMutexLocker(self._transfers_mutex):
            t = self._transfers.get(filepath)
            if t is None or t.status is not TransferStatus.UPLOADING:
                return
            t.postpone_attempt(transfer_id, self._content_version(filepath))
        self._cached_items = None  # Invalidate cache
        self._schedule_refresh()

    def is_in_flight(self, filepath: str) -> bool:
        """Whether the row of *filepath* is a transfer under way."""
        transfer = self._transfers.get(filepath)
        return transfer is not None and transfer.status in IN_FLIGHT_STATUSES

    def _is_trailing_sample(self, transfer: FileTransfer, transfer_id: str) -> bool:
        """Whether a sample for a settled row belongs to the attempt that ended.

        An untagged sample cannot be told from a trailing one. A deleted path
        ended without a completion, so its own last attempt is trailing too.
        """
        if transfer.status not in _SETTLED_STATUSES:
            return False
        return not transfer_id or (
            transfer.status is TransferStatus.DELETED and transfer_id == transfer.transfer_id
        )

    def update_transfer_progress(
        self,
        filepath: str,
        bytes_transferred: int,
        total_bytes: int,
        op: str = "",
        transfer_id: str = "",
        device: str = "",
    ) -> None:
        """Update — or create — the row of an in-flight transfer.

        A download writes a file that does not exist locally yet, so no scan
        row exists for it: without creating the row here every progress event
        of a received file would be dropped and the file would only appear
        once completed.

        Args:
            filepath: The file path to update
            bytes_transferred: Number of bytes transferred so far
            total_bytes: Bytes the transfer moves in total (compressed size for
                a compressed upload, payload size for a delta download)
            op: ``download``/``upload`` from the client; empty when unknown
            transfer_id: The attempt the sample belongs to; empty when unknown
            device: The device at the other end; empty when unknown
        """
        if transfer_id in self._ended_transfers:
            return
        direction = DIR_UP if op == "upload" else DIR_DOWN
        with QMutexLocker(self._transfers_mutex):
            t = self._transfers.get(filepath)
            if t is None:
                t = FileTransfer(filepath=filepath, direction=direction)
                self._transfers[filepath] = t
            elif self._is_trailing_sample(t, transfer_id):
                return
            if op:
                t.direction = direction
            elif t.direction not in (DIR_DOWN, DIR_UP):
                # Older clients send no ``op``: fall back to the row's arrow.
                t.direction = direction
            if t.status not in (TransferStatus.DOWNLOADING, TransferStatus.UPLOADING):
                if not t.resume_run():
                    expected = (
                        t.devices_to_reach(self._group_devices) if t.direction == DIR_UP else 0
                    )
                    t.start_transfer(t.direction)
                    t.unstarted = expected
                returned = True
            else:
                returned = bool(transfer_id) and transfer_id != t.transfer_id
            if transfer_id:
                t.transfer_id = transfer_id
            # Never overwrite a known on-disk size: a compressed upload reports the
            # smaller wire size as its total.
            if total_bytes > 0 and t.size <= 0:
                t.size = total_bytes
            # A transfer the plan did not announce (a peer's pull) joins its
            # folder's work here, once.
            t.pin_plan()
            self._plan_pinned = True
            # A negative total is explicitly unknown: the sender cannot map its wire
            # bytes onto the file size, so the row shows no percentage instead of
            # inventing a figure that will never reach 100.
            new_upload = t.direction == DIR_UP and transfer_id not in (t.attempts or {})
            t.note_progress(
                bytes_transferred,
                transfer_id=transfer_id,
                total=total_bytes,
                device=device,
                version=self._content_version(filepath) if new_upload else None,
            )
            if t.direction == DIR_UP:
                self._note_device_advance(t, transfer_id, time())
            if op == "upload" and t.status is TransferStatus.UPLOADING and t.handed_over:
                self._upload_commit_timer.start()
        if returned:
            # A new attempt proves the path is back after a pending deletion; a
            # further sample of the one the deletion interrupted does not.
            self._cancel_pending_delete(filepath)
        self._cached_items = None  # Invalidate cache
        self._schedule_refresh()

    def _flag_awaited_commits(self) -> None:
        """Mark the uploads that handed over every byte and await the peer's commit.

        Only the terminal event closes them: a slow receiver is still verifying
        or writing. A lost event is left to ``stale_in_flight_paths``.
        """
        now = time()
        changed = False
        pending = False
        with QMutexLocker(self._transfers_mutex):
            for transfer in self._transfers.values():
                if transfer.status is not TransferStatus.UPLOADING or transfer.awaiting_commit:
                    continue
                if transfer.upload_completion_pending(now):
                    transfer.awaiting_commit = True
                    changed = True
                else:
                    pending = True
        if changed:
            self._cached_items = None  # Invalidate cache
            self.refresh_view()
        if not pending:
            self._upload_commit_timer.stop()

    def stale_in_flight_paths(self, *, now: float, timeout: float) -> list[str]:
        """Paths of in-flight rows the engine has stopped reporting on.

        A row is stale when it is still ``DOWNLOADING``/``UPLOADING`` but its
        last progress sample is older than *timeout*: the engine may have lost
        the terminal event (or be wedged). The caller asks for a status refresh
        so the row is resolved by the engine's own answer.
        """
        with QMutexLocker(self._transfers_mutex):
            stalled: list[str] = []
            for path, transfer in self._transfers.items():
                if transfer.status not in (
                    TransferStatus.DOWNLOADING,
                    TransferStatus.UPLOADING,
                ):
                    continue
                if transfer.last_progress_at <= 0:
                    continue
                if now - transfer.last_progress_at >= timeout:
                    stalled.append(path)
            return sorted(stalled)

    def mark_failed(self, filepath: str, transfer_id: str = "") -> None:
        """Flag a row whose transfer gave up, so no stale progress bar remains.

        While other devices are still fetching the file the row stays in flight
        and names the error beside its status.
        """
        with QMutexLocker(self._transfers_mutex):
            t = self._transfers.get(filepath)
            if t is None:
                t = FileTransfer(filepath=filepath, direction="—")
                self._transfers[filepath] = t
            others_moving = (
                bool(transfer_id)
                and t.status is TransferStatus.UPLOADING
                and t.finish_attempt(transfer_id, AttemptState.FAILED, time())
            )
            if not others_moving:
                t.status = TransferStatus.ERROR
        self._cached_items = None  # Invalidate cache
        self.refresh_view()

    def mark_deferred(self, filepath: str) -> None:
        """Flag a row whose attempt ended in a scheduled retry, not a failure.

        The row leaves the in-flight set so its progress bar stops where it was,
        but it keeps the waiting status: the path is neither synced nor failed,
        and the next attempt flips it again.
        """
        with QMutexLocker(self._transfers_mutex):
            t = self._transfers.get(filepath)
            if t is None:
                t = FileTransfer(filepath=filepath, direction="—")
                self._transfers[filepath] = t
            t.status = TransferStatus.DEFERRED
        self._cached_items = None  # Invalidate cache
        self.refresh_view()

    def clear_transient_progress(self, base_path: str = "") -> None:
        """Drop in-flight markers left behind when the engine stops.

        A transfer interrupted by Stop or a crash never reports an outcome, so
        its row would keep showing a progress bar. Rows whose file reached the
        disk fall back to LOCAL; the others are removed — there is nothing to
        show once the partial file is gone.
        """
        with QMutexLocker(self._transfers_mutex):
            stale = [
                key
                for key, t in self._transfers.items()
                if t.status in (TransferStatus.DOWNLOADING, TransferStatus.UPLOADING)
            ]
            for key in stale:
                exists = False
                if base_path:
                    try:
                        exists = os.path.exists(os.path.join(base_path, key))
                    except (OSError, ValueError):
                        exists = False
                if not exists:
                    del self._transfers[key]
                    continue
                self._transfers[key].stop_transfer()
        if stale:
            self._cached_items = None  # Invalidate cache
            self.refresh_view()
