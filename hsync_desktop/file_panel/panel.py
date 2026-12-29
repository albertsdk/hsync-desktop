# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Top-level file transfer panel: navigation bar, transfer table and detail panel."""

from __future__ import annotations

import contextlib
import html
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from time import time
from typing import Any

from hsync_common.ignore import IgnoreMatcher, literal_pattern
from PySide6.QtCore import QObject, QSignalBlocker, QSize, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import (
    QFont,
    QGuiApplication,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.config import CONSISTENCY_CHECK_INTERVAL_MS
from hsync_desktop.file_panel.detail_panel import FileDetailPanel
from hsync_desktop.file_panel.dialogs import _confirm_dialog
from hsync_desktop.file_panel.exclusions import rule_label, scan_exclusions
from hsync_desktop.file_panel.exclusions_dialog import ExclusionsDialog
from hsync_desktop.file_panel.filter import ignore_file_stamp, is_synced_entry
from hsync_desktop.file_panel.import_ops import (
    CopyProgress,
    ImportItem,
    ImportPhase,
    destination_for,
    unique_name,
    validate_sources,
)
from hsync_desktop.file_panel.models import (
    IN_FLIGHT_STALE_SECONDS,
    FileTransfer,
    TransferStatus,
)
from hsync_desktop.file_panel.overlay import LoadingOverlay
from hsync_desktop.file_panel.transfer_table import _BUSY_STATUSES, FileTransferTable
from hsync_desktop.file_panel.utils import scandir_child_prefix, to_posix_separators
from hsync_desktop.file_panel.workers import DirectoryScanWorker, ImportWorker
from hsync_desktop.i18n import tr
from hsync_desktop.icons import icon as get_icon
from hsync_desktop.settings.ignore_rules import RuleEdit, extra_ignore_patterns, update_rules
from hsync_desktop.ui.loader import load_ui_widget
from hsync_desktop.widgets.accessibility import label_icon_button, label_line_edit
from hsync_desktop.widgets.open_path import open_local_path
from hsync_desktop.widgets.style import set_style_property

# Explorer's breadcrumb separates segments with ">", while GNOME Files and
# macOS textual paths use "/". The separator never leads the breadcrumb: the
# root icon is the first segment, so a leading "/" would read as an absolute
# path.
_BREADCRUMB_SEPARATORS = {"win32": " > ", "default": " / "}
_NAV_ICON_PX = 20
_NAV_FILTER_ICON_PX = 16
_SEARCH_FIELD_MIN_PX = 220
_SEARCH_FIELD_MAX_PX = 300
_SEARCH_DEBOUNCE_MS = 120
# Line length of the "no folder yet" explanation: a short paragraph, not a
# line across the whole window.
_SETUP_PROMPT_TEXT_PX = 440
# Click target around the glyph, at the WCAG 2.2 target-size minimum.
_NAV_ICON_BOX_PX = 24

# How many rule lines a confirmation lists before collapsing the rest into a
# count: a selection of fifty files must not turn the dialog into a wall.
_IGNORE_CONFIRM_MAX_LINES = 10

# A stalled row is re-checked this often until it resolves: the first refresh can
# itself fail (the link is down), and a row must never stay in flight forever.
_STALL_REASK_SECONDS = 300.0

# How long stopping a worker thread waits for it to leave its event loop before
# the thread is parked (and released on its own ``finished``) instead of being
# destroyed while still running (which aborts the application).
_THREAD_STOP_WAIT_MS = 5000


def _platform() -> str:
    """The current platform string (a seam for tests)."""
    return sys.platform


def _breadcrumb_separator() -> str:
    """The breadcrumb separator matching the host file manager."""
    return _BREADCRUMB_SEPARATORS.get(_platform(), _BREADCRUMB_SEPARATORS["default"])


class FilePanel(QWidget):
    """Complete file transfer panel with table and collapsible detail panel."""

    # Emits the scanned local size in bytes (-1 = unknown, 0 = empty share).
    # Arbitrary-size Python int: shares exceed the 2 GiB ceiling of a 32-bit
    # ``Signal(int)``, so the signal carries an object instead.
    share_size_changed = Signal(object)
    # Emits when the consistency scan added paths that were not tracked (a
    # missed live event, e.g. a remote rename): the window refreshes statuses.
    scan_found_new_files = Signal()
    # Emits (message, kind) once a drag & drop import finishes: the window shows
    # it as a toast. ``kind`` is a banner severity ("success" or "warning").
    import_finished = Signal(str, str)
    # Emits when the "no folder yet" welcome asks for the guided setup.
    setup_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scan_thread: QThread | None = None
        self._scan_worker: DirectoryScanWorker | None = None
        # Classifications the engine already reported for the folder being
        # reloaded, kept across the scan that rebuilds the tree (see
        # ``FileTransferTable.status_snapshot``).
        self._status_snapshot: dict[str, FileTransfer] | None = None
        # In-flight rows already reported as stalled, so the periodic
        # consistency pass asks for one status refresh per stall.
        self._stall_reported: set[str] = set()
        self._stall_asked_at: float = 0.0
        self._import_thread: QThread | None = None
        self._import_worker: ImportWorker | None = None
        self._importing: bool = False
        # The running batch is a "Copy to" rather than an import.
        self._copying_out = False
        # Temporary share: force copy, reject symlinks/special entries. Never
        # persisted; the window sets it for the life of the session.
        self._temporary_drop: bool = False
        self._temporary_drops_forbidden: bool = False
        self._temporary_staging_dir: str | None = None
        # Last progress of the running import: the overlay is re-rendered from
        # it when a scan ending mid-import must not hide the import indicator.
        self._import_progress: CopyProgress | None = None
        # True while a scan owns the overlay (the silent size refresh does not).
        self._overlay_scan_active: bool = False
        # Worker threads a stop could not join in time, parked until they end
        # (see ``_join_thread``/``_detach_thread``).
        self._detached_threads: list[QThread] = []
        # True while the window runs a comparison: the filtered-empty state then
        # says "comparing" instead of "not compared yet".
        self._comparing: bool = False
        self._current_directory: str = ""
        self._matcher: IgnoreMatcher | None = None
        self._ignore_stamp: tuple[int, int] | None = None
        # Extra ignore patterns the matcher was built with: the Settings field
        # can change while the panel is open (see ``_refresh_matcher``).
        self._extras_stamp: tuple[str, ...] = ()
        self._consistency_timer = QTimer(self)
        self._consistency_timer.timeout.connect(self._check_directory_consistency)
        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        load_ui_widget("file_panel", self)
        self._splitter: QSplitter = self.findChild(QSplitter, "splitter")  # type: ignore[assignment]
        ui_table: QTableWidget = self.findChild(QTableWidget, "transferTable")  # type: ignore[assignment]
        self._table = FileTransferTable()
        table_idx = self._splitter.indexOf(ui_table)

        self._table_container = QWidget()
        table_layout = QVBoxLayout(self._table_container)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)

        nav_bar = QWidget()
        nav_layout = QHBoxLayout(nav_bar)
        nav_layout.setContentsMargins(4, 4, 4, 4)
        nav_layout.setSpacing(4)

        self._btn_back = QToolButton()
        self._btn_back.setIcon(get_icon("go-previous"))
        self._btn_back.setIconSize(QSize(_NAV_ICON_PX, _NAV_ICON_PX))
        self._btn_back.setEnabled(False)
        self._btn_back.setAutoRaise(True)

        self._btn_forward = QToolButton()
        self._btn_forward.setIcon(get_icon("go-next"))
        self._btn_forward.setIconSize(QSize(_NAV_ICON_PX, _NAV_ICON_PX))
        self._btn_forward.setEnabled(False)
        self._btn_forward.setAutoRaise(True)

        self._btn_up = QToolButton()
        self._btn_up.setIcon(get_icon("go-up"))
        self._btn_up.setIconSize(QSize(_NAV_ICON_PX, _NAV_ICON_PX))
        self._btn_up.setEnabled(False)
        self._btn_up.setAutoRaise(True)

        nav_layout.addWidget(self._btn_back)
        nav_layout.addWidget(self._btn_forward)
        nav_layout.addWidget(self._btn_up)

        self._breadcrumb_icon = QLabel(nav_bar)
        self._refresh_breadcrumb_icon()
        self._breadcrumb_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._breadcrumb_icon.setCursor(Qt.CursorShape.ArrowCursor)
        self._breadcrumb_icon.setToolTip(tr("nav.root"))
        self._breadcrumb_icon.mousePressEvent = lambda _: self._navigate_to_root()  # type: ignore[method-assign]
        # The path bar is the only surface left when the folder holds nothing:
        # its menu opens the folder in the OS file manager, which the row menu
        # cannot offer without a row.
        self._breadcrumb_icon.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._breadcrumb_icon.customContextMenuRequested.connect(
            lambda pos: self._show_breadcrumb_menu(pos, root=True)
        )
        nav_layout.addWidget(self._breadcrumb_icon)

        self._breadcrumb_label = QLabel()
        self._breadcrumb_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        self._breadcrumb_label.setOpenExternalLinks(False)
        self._breadcrumb_label.linkActivated.connect(self._on_breadcrumb_clicked)
        self._breadcrumb_label.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._breadcrumb_label.customContextMenuRequested.connect(
            lambda pos: self._show_breadcrumb_menu(pos, root=False)
        )
        nav_layout.addWidget(self._breadcrumb_label, 1)

        # The share-wide pending list: same table, same actions, one row per
        # pending file with its relative path.
        self._btn_pending = QToolButton(nav_bar)
        self._btn_pending.setObjectName("btnPending")
        self._btn_pending.setCheckable(True)
        self._btn_pending.setAutoRaise(True)
        # A funnel icon beside the label signals that pressing it filters the
        # list to the share-wide pending scope (it is not a run control).
        self._btn_pending.setIcon(get_icon("view-filter"))
        self._btn_pending.setIconSize(QSize(_NAV_FILTER_ICON_PX, _NAV_FILTER_ICON_PX))
        self._btn_pending.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._btn_pending.setToolTip(tr("tip.pending_toggle"))
        self._btn_pending.setText(tr("file.pending_toggle"))
        nav_layout.addWidget(self._btn_pending)

        # Collapsible name filter: the magnifier reveals it, Ctrl+F opens it,
        # Esc clears and closes it. Closing clears the query, so the view never
        # hides rows behind a filter the user cannot see.
        self._search = QLineEdit(nav_bar)
        self._search.setObjectName("fileFilterField")
        self._search.setClearButtonEnabled(True)
        self._search.setMinimumWidth(_SEARCH_FIELD_MIN_PX)
        self._search.setMaximumWidth(_SEARCH_FIELD_MAX_PX)
        self._search.hide()
        self._search.textChanged.connect(self._on_search_text)
        self._search.installEventFilter(self)

        self._btn_search = QToolButton(nav_bar)
        self._btn_search.setObjectName("btnSearch")
        self._btn_search.setCheckable(True)
        self._btn_search.setIcon(get_icon("system-search"))
        self._btn_search.setIconSize(QSize(_NAV_FILTER_ICON_PX, _NAV_FILTER_ICON_PX))
        self._btn_search.setAutoRaise(True)
        nav_layout.addWidget(self._search)
        nav_layout.addWidget(self._btn_search)

        self._label_nav_controls()

        self._released_threads: list[QThread] = []
        table_layout.addWidget(nav_bar)
        table_layout.addWidget(self._table)

        ui_table.setParent(None)
        self._splitter.insertWidget(table_idx, self._table_container)

        self._loading_overlay = LoadingOverlay(self._table_container)
        # Shown when the list has no row to offer: an empty table without a
        # reason reads as a broken view. It answers "why" for an empty folder, a
        # filter that hides everything and a pending scope with nothing in it.
        self._empty_state_label = QLabel(tr("file.empty_folder"), self._table_container)
        self._empty_state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_state_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        # The theme's muted text rule: a palette copied here kept the tone of
        # the theme active at startup after a live theme switch.
        self._empty_state_label.setObjectName("mutedHint")
        self._empty_state_label.hide()
        self._build_setup_prompt()
        self._table_container.installEventFilter(self)

        detail_frame: QFrame = self.findChild(QFrame, "detailPanel")  # type: ignore[assignment]
        self._detail = FileDetailPanel(detail_frame)

        self._splitter.setSizes([800, 0])
        self._splitter.setCollapsible(0, False)
        self._splitter.setCollapsible(1, True)

    def _connect_signals(self) -> None:
        self._table.row_deselected.connect(self._hide_detail_panel)
        self._table.row_selected.connect(self._on_row_selected)
        self._table.properties_requested.connect(self._on_properties_requested)
        self._detail._btn_close.clicked.connect(self._on_detail_close)
        self._btn_back.clicked.connect(self._table.navigate_back)
        self._btn_forward.clicked.connect(self._table.navigate_forward)
        self._btn_up.clicked.connect(self._table.navigate_up)
        self._table.path_changed.connect(self._update_nav_buttons)
        self._table.files_dropped.connect(self._on_files_dropped)
        self._table.copy_requested.connect(self._on_copy_requested)
        self._loading_overlay.cancel_requested.connect(self._cancel_import)
        self._btn_search.toggled.connect(self._on_search_toggled)
        self._btn_pending.toggled.connect(self._table.set_pending_scope)
        self._table.pending_scope_changed.connect(self._on_pending_scope_changed)
        self._table.reveal_requested.connect(self._on_reveal_requested)
        self._table.exclusions_requested.connect(self._show_exclusions_dialog)
        self._table.ignore_rule_toggle_requested.connect(self._on_ignore_rule_toggle)
        self._table.excluded_view_toggled.connect(self._refresh_excluded_rows)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(_SEARCH_DEBOUNCE_MS)
        self._search_timer.timeout.connect(self._apply_text_filter)
        # Ctrl+F (Cmd+F on macOS) opens the filter from anywhere in the window.
        self._search_shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self)
        self._search_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._search_shortcut.activated.connect(self._focus_search)
        self._table.rows_refreshed.connect(self._sync_filter_state)
        self._update_breadcrumb()
        self._sync_filter_state()

    @Slot()
    def _on_detail_close(self) -> None:
        self._hide_detail_panel()

    @Slot(object)
    def _on_row_selected(self, transfer: FileTransfer | None) -> None:
        if transfer and self._splitter.sizes()[1] > 0:
            self._detail.show_transfer(transfer, folder=self._table.folder_summary(transfer))

    @Slot(object)
    def _on_properties_requested(self, transfer: FileTransfer | None) -> None:
        if transfer:
            self._detail.show_transfer(transfer, folder=self._table.folder_summary(transfer))
            sizes = self._splitter.sizes()
            if sizes[1] == 0:
                self._splitter.setSizes([600, 250])

    @Slot()
    def _hide_detail_panel(self) -> None:
        self._detail.clear()
        self._splitter.setSizes([800, 0])
        self._table.clearSelection()
        self._table._last_selected_row = -1

    @Slot(str)
    def _update_nav_buttons(self, _path: str) -> None:
        self._btn_back.setEnabled(self._table.can_go_back())
        self._btn_forward.setEnabled(self._table.can_go_forward())
        self._btn_up.setEnabled(bool(self._table.current_path))
        self._update_breadcrumb()
        self._sync_filter_state()

    def _navigate_to_root(self) -> None:
        """Open the share root, unless the visible list already shows it."""
        if self._table.current_path:
            self._table.navigate_to("")

    def _refresh_breadcrumb_icon(self) -> None:
        """Re-render the root icon at the navigation icon size."""
        self._breadcrumb_icon.setPixmap(get_icon("folder-open").pixmap(_NAV_ICON_PX, _NAV_ICON_PX))
        self._breadcrumb_icon.setFixedSize(_NAV_ICON_BOX_PX, _NAV_ICON_BOX_PX)

    def _update_breadcrumb(self) -> None:
        self._refresh_breadcrumb_icon()
        # Owned here, not at build time: leaving the share-wide pending list
        # (which swaps the tooltip) must restore the path bar's own hint.
        self._breadcrumb_label.setToolTip(tr("tip.breadcrumb"))
        current_folder = self._table.current_path
        if not current_folder:
            self._breadcrumb_label.setText("")
            self._breadcrumb_label.setCursor(Qt.CursorShape.ArrowCursor)
            self._breadcrumb_icon.setCursor(Qt.CursorShape.ArrowCursor)
            return
        # The root icon is an ancestor from a subfolder, so it navigates.
        self._breadcrumb_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        text_color = (
            self._breadcrumb_label.palette()
            .color(self._breadcrumb_label.palette().ColorRole.WindowText)
            .name()
        )
        parts = []
        for rel_path, segment in self._breadcrumb_segments():
            safe_seg = html.escape(segment, quote=True)
            safe_path = html.escape(rel_path, quote=True)
            # Every folder is a link, the current one included: a parent
            # navigates up, the current folder refreshes its listing instead
            # of performing a dead navigation (see ``_on_breadcrumb_clicked``).
            parts.append(
                f'<a href="nav:{safe_path}" '
                f'style="color:{text_color}; text-decoration:underline;">{safe_seg}</a>'
            )
        breadcrumb = _breadcrumb_separator().join(parts)
        self._breadcrumb_label.setText(breadcrumb)
        # QLabel shows the hand over every link; keep the widget cursor neutral.
        self._breadcrumb_label.setCursor(Qt.CursorShape.ArrowCursor)

    def _on_breadcrumb_clicked(self, link: str) -> None:
        if not link.startswith("nav:"):
            return
        folder_path = link[4:]
        if folder_path == self._table.current_path:
            # The list already shows this folder; navigating would do nothing.
            # Re-scan it so the click refreshes on-disk changes instead.
            self._check_directory_consistency()
            return
        self._table.navigate_to(folder_path)

    # ── Path bar ──────────────────────────────────────────────────────────

    def _breadcrumb_segments(self) -> list[tuple[str, str]]:
        """``(relative path, label)`` for every segment of the folder shown.

        One source for both the rendered HTML and the hit test: a second
        interpretation of the path would let a right-click open a folder the
        user is not pointing at.
        """
        segments: list[tuple[str, str]] = []
        path_so_far = ""
        for segment in self._table.current_path.split("/"):
            if not segment:
                continue
            path_so_far = f"{path_so_far}/{segment}" if path_so_far else segment
            segments.append((path_so_far, segment))
        return segments

    def _breadcrumb_index_at(self, x: int) -> int | None:
        """Index of the segment covering ``x`` (label coordinates), if any.

        ``QLabel`` renders its links internally and exposes no hit test, so the
        segment is found by measuring the same plain text it renders. The label is
        left-aligned, frameless and unelided: all three are required for the
        measurement to match the pixels.
        """
        metrics = self._breadcrumb_label.fontMetrics()
        separator = _breadcrumb_separator()
        offset = 0
        for index, (_rel, label) in enumerate(self._breadcrumb_segments()):
            if index:
                offset += metrics.horizontalAdvance(separator)
            width = metrics.horizontalAdvance(label)
            if offset <= x < offset + width:
                return index
            offset += width
        return None

    def _breadcrumb_target(self, pos, *, root: bool) -> str:
        """Folder the path-bar menu acts on: the segment under the cursor.

        A right-click on a segment must mean *that* folder (Explorer, Nautilus
        and Finder all behave this way); the space between segments and after the
        last one falls back to the folder being browsed. The share root is the
        target from the root icon and while the share-wide pending list replaces
        the path bar, which is exactly what that label says.
        """
        if root or self._table.pending_scope_active:
            return ""
        index = self._breadcrumb_index_at(pos.x())
        segments = self._breadcrumb_segments()
        if index is None:
            return self._table.current_path
        return segments[index][0]

    def _build_breadcrumb_menu(self, target_rel: str) -> QMenu:
        """Build the path-bar menu for ``target_rel`` (``""`` = the share root).

        Split from the ``exec`` so the entries and their enabled state can be
        asserted in tests, exactly like the row menu.
        """
        menu = QMenu(self)
        opened = menu.addAction(
            tr("ctx.open_folder"), lambda: self._open_folder_in_file_manager(target_rel)
        )
        opened.setEnabled(bool(self._table.base_directory))
        containing = menu.addAction(
            tr("ctx.open_containing"), lambda: self._open_parent_folder(target_rel)
        )
        # The share root has no folder above it inside the sync.
        containing.setEnabled(bool(target_rel))
        menu.addSeparator()
        copied = menu.addAction(tr("ctx.copy_path"), lambda: self._copy_folder_path(target_rel))
        copied.setEnabled(bool(self._table.base_directory))
        return menu

    def _show_breadcrumb_menu(self, pos, *, root: bool) -> None:
        """Open the path-bar menu at ``pos``, acting on the segment clicked."""
        target = self._breadcrumb_target(pos, root=root)
        menu = self._build_breadcrumb_menu(target)
        widget = self._breadcrumb_icon if root else self._breadcrumb_label
        menu.exec(widget.mapToGlobal(pos))

    def open_current_folder(self) -> None:
        """Open the folder the list shows in the OS file manager.

        Public entry point for the File menu: with no rows to select (an empty
        folder) the selection-driven actions have nothing to act on, and this is
        the folder the user is looking at.
        """
        self._open_folder_in_file_manager(self._table.current_path)

    def _open_folder_in_file_manager(self, rel_path: str) -> None:
        """Hand a folder of the share over to the OS file manager."""
        self._hand_over_to_file_manager(self._table.absolute_dir(rel_path))

    def _open_parent_folder(self, rel_path: str) -> None:
        """Hand the parent of ``rel_path`` over to the OS file manager."""
        self._hand_over_to_file_manager(self._table.absolute_dir(os.path.dirname(rel_path)))

    def _hand_over_to_file_manager(self, path: str) -> None:
        if not self._table.base_directory:
            return
        open_local_path(self, path)

    def _copy_folder_path(self, rel_path: str) -> None:
        """Copy the absolute path of a folder of the share to the clipboard."""
        if not self._table.base_directory:
            return
        QGuiApplication.clipboard().setText(self._table.absolute_dir(rel_path))

    # ── Public API ────────────────────────────────────────────────────────

    def add_transfer(self, filepath: str, direction: str, size: int = 0) -> None:
        transfer = FileTransfer(
            filepath=filepath, direction=direction, size=size, status=TransferStatus.QUEUED
        )
        self._table.add_transfer(transfer)

    def clear(self) -> None:
        """Drop the shown rows and every verdict that described them.

        The verified stamp belongs to the rows on screen: an emptied panel
        cannot claim a comparison, so it goes with them.
        """
        self._consistency_timer.stop()
        self._release_threads_for_teardown()
        self._table.clear_transfers()
        self._table.reset_verification()
        self._detail.clear()
        self._status_snapshot = None
        # The table resets its navigation to the root without emitting
        # ``path_changed``, so the breadcrumb would keep the old folder.
        self._update_nav_buttons(self._table.current_path)

    def release_threads(self) -> None:
        """Let the scan/import threads finish on their own across a reset.

        A quit or a stuck stop can reach the window while a worker is still
        unwinding; destroying it at that point aborts the process (Qt fatal), so
        the panel lets the running threads end and cleans them up later.
        """
        self._release_threads_for_teardown()

    def _release_threads_for_teardown(self) -> None:
        self._stop_scan()
        self._stop_import()
        for attribute, worker_attribute in (
            ("_scan_thread", "_scan_worker"),
            ("_import_thread", "_import_worker"),
        ):
            thread = getattr(self, attribute, None)
            if thread is not None and thread.isRunning():
                self._released_threads.append(thread)
                setattr(self, attribute, None)
                setattr(self, worker_attribute, None)

    def join_released_threads(self) -> None:
        """Forget released workers that have since finished (they delete themselves)."""
        self._released_threads = [thread for thread in self._released_threads if thread.isRunning()]

    def set_connected(self, connected: bool) -> None:
        """Forward the connection state so "Local" rows use the default colour."""
        self._table.set_connected(connected)

    @property
    def current_path(self) -> str:
        """Current folder shown by the table (relative to the sync root)."""
        return self._table.current_path

    def load_local_files(
        self,
        directory: str,
        *,
        restore_view: tuple[str, str | Sequence[str] | None] | None = None,
        keep_planned: bool = False,
    ) -> None:
        """Rebuild the tree of *directory* from disk.

        ``keep_planned`` keeps the transfers of files not on disk yet. It is for
        a reload within a run: a new run starts from its own plan, and nothing
        would settle a row left by the previous one.
        """
        # Keep the classifications the engine already reported: the scan below
        # rebuilds the tree with plain LOCAL placeholders. They belong to the
        # folder being shown, so a reload of a different folder starts clean.
        snapshot = self._table.status_snapshot() if directory == self._current_directory else {}
        self._stop_scan()
        self._consistency_timer.stop()
        self.clear()
        self._status_snapshot = snapshot
        # A new scan invalidates the previous size until the first batch arrives.
        self.share_size_changed.emit(-1)
        if not directory or not os.path.isdir(directory):
            self._current_directory = ""
            self._matcher = None
            self._ignore_stamp = None
            self._extras_stamp = ()
            return
        self._current_directory = directory
        # The extras come from the same field the launched command line turns
        # into ``--ignore-pattern``: the panel must exclude exactly what the
        # engine does, or it lists files that will never be transferred.
        pattern_set = tuple(extra_ignore_patterns())
        matcher = IgnoreMatcher(directory, pattern_set)
        self._matcher = matcher
        self._extras_stamp = pattern_set
        self._ignore_stamp = ignore_file_stamp(directory)
        self._table.set_base_directory(directory)
        self._detail.set_base_directory(directory)
        if keep_planned:
            self._table.restore_planned(snapshot, matcher)
        if restore_view is not None:
            # Keep the folder/row the user acted on after the reload clears them.
            self._table.restore_view(*restore_view)
        self._start_scan(directory, matcher, emit_rows=True)

    def _start_scan(self, directory: str, matcher: IgnoreMatcher, *, emit_rows: bool) -> None:
        """Run a scan worker in its own thread (table rows and/or the size).

        Only a row-emitting scan takes over the busy overlay: the silent size
        refresh must not flash it over a table the user is reading.
        """
        self._overlay_scan_active = emit_rows
        self._sync_loading_overlay()
        self._scan_thread = QThread()
        self._scan_worker = DirectoryScanWorker(directory, matcher, emit_rows=emit_rows)
        self._scan_worker.moveToThread(self._scan_thread)
        self._scan_thread.started.connect(self._scan_worker.run)
        if emit_rows:
            self._scan_worker.files_found.connect(
                self._on_files_found, Qt.ConnectionType.QueuedConnection
            )
            self._scan_worker.progress.connect(
                self._on_scan_progress, Qt.ConnectionType.QueuedConnection
            )
        self._scan_worker.size_progress.connect(
            self._on_scan_size, Qt.ConnectionType.QueuedConnection
        )
        self._scan_worker.finished.connect(
            self._on_scan_finished, Qt.ConnectionType.QueuedConnection
        )
        self._scan_thread.start()

    def refresh_share_size(self) -> None:
        """Recompute the local size without reloading the file table.

        The size a run reports describes the folder as of the *start* of its
        cycle (the client emits ``folder_size`` before transferring) and nothing
        rescanned the folder when the run ended, so the status bar kept the
        pre-sync value until the next run. Skipped while a full scan is already
        computing the same number.
        """
        if not self._current_directory or self._matcher is None:
            return
        if self._scan_worker is not None:
            return
        self._start_scan(self._current_directory, self._matcher, emit_rows=False)

    def _stop_scan(self) -> None:
        """Cancel and join a running scan without ever destroying it alive."""
        self._overlay_scan_active = False
        worker = self._scan_worker
        if worker is not None:
            for signal_name in ("files_found", "progress", "size_progress", "finished"):
                with contextlib.suppress(RuntimeError):
                    getattr(worker, signal_name).disconnect()
            worker.cancel()
            worker.deleteLater()
        self._join_thread(self._scan_thread)
        self._scan_thread = None
        self._scan_worker = None
        self._sync_loading_overlay()

    def shutdown_imports(self) -> bool:
        """Cancel and join any running import; True when no worker is still alive.

        Used before a temporary session deletes its staging/folder: deleting
        under a live worker would race a rename into the watched tree.
        """
        thread = getattr(self, "_import_thread", None)
        if thread is None:
            return True
        self._cancel_import()
        self._join_thread(thread)
        return not thread.isRunning()

    def _join_thread(self, thread: QThread | None) -> None:
        """Stop and join a worker thread, parking it if it cannot finish in time.

        Destroying a ``QThread`` that is still running aborts the application
        (``QThread: Destroyed while thread is still running``), so a thread that
        ignores ``quit`` within the wait budget is parked in
        ``_detached_threads`` and released when its ``finished`` fires, instead
        of being torn down.
        """
        if thread is None:
            return
        if thread.isRunning():
            thread.quit()
            if not thread.wait(_THREAD_STOP_WAIT_MS):
                self._detach_thread(thread)
            else:
                # Joined cleanly: the loop has exited, safe to release it.
                thread.deleteLater()
        elif thread.isFinished():
            thread.deleteLater()

    def _detach_thread(self, thread: QThread) -> None:
        """Park a thread until it ends; never delete a live ``QThread``."""
        self._detached_threads.append(thread)
        thread.finished.connect(self._on_detached_thread_finished)

    @Slot()
    def _on_detached_thread_finished(self) -> None:
        """Release a parked thread once its event loop has really exited."""
        thread = self.sender()
        if isinstance(thread, QThread) and thread in self._detached_threads:
            self._detached_threads.remove(thread)
            thread.deleteLater()

    @Slot(list)
    def _on_files_found(self, files: list[tuple[str, int, float]]) -> None:
        if self._scan_worker is None:
            return
        transfers = [
            FileTransfer(
                filepath=filepath,
                direction="—",
                size=size,
                bytes_transferred=0,
                status=TransferStatus.LOCAL,
                mtime=mtime,
            )
            for filepath, size, mtime in files
        ]
        self._table.add_transfers_batch(transfers, known=self._status_snapshot)

    @Slot(object)
    def _on_scan_size(self, total_bytes: int) -> None:
        """Forward the accumulated local size from the scan worker."""
        self.share_size_changed.emit(total_bytes)

    @Slot()
    def _on_scan_finished(self) -> None:
        self._overlay_scan_active = False
        self._join_thread(self._scan_thread)
        self._scan_thread = None
        self._scan_worker = None
        # The rebuild is over: every path it was going to re-add has been seen.
        self._status_snapshot = None
        self._sync_loading_overlay()
        self._table.refresh_view()
        if self._current_directory:
            self._consistency_timer.start(CONSISTENCY_CHECK_INTERVAL_MS)
            # The excluded rows were cleared by the reload: the view fills them
            # again in the same pass that produced the new tree.
            if self._table.show_excluded:
                self._refresh_excluded_rows()

    @Slot(int, int)
    def _on_scan_progress(self, current: int, total: int) -> None:
        self._loading_overlay.set_progress(current, total)

    # ── Drag & drop import ────────────────────────────────────────────────

    @Slot(list, str, str)
    def _on_files_dropped(self, sources: list[str], target_rel: str, action: str) -> None:
        """Import files dropped onto the file list into the share."""
        if self._importing:
            return
        if not self._current_directory or not os.path.isdir(self._current_directory):
            self.import_finished.emit(tr("dnd.error_no_folder"), "warning")
            return
        accepted, _rejected = validate_sources(
            self._current_directory, target_rel, sources, temporary=self._temporary_drop
        )
        if not accepted:
            self.import_finished.emit(tr("dnd.error_invalid"), "warning")
            return
        move = action == "move" and not self._temporary_drop
        if move and not self._confirm_move(accepted, target_rel):
            return
        items = self._resolve_conflicts(accepted, target_rel, move)
        if not items:
            return
        self._start_import(items)

    def set_temporary_drop(
        self,
        enabled: bool,
        *,
        allow_drops: bool = True,
        allow_mutations: bool = True,
        staging_dir: str | None = None,
    ) -> None:
        """Apply the temporary-share import policy.

        ``enabled`` forces copy-only drops and rejects links/special entries.
        Receiving roles also pass ``allow_drops=False`` (and mutations off): their
        local changes would never reach the creator, so the UI must not offer
        them. ``staging_dir`` enables private staging + publish-by-rename.
        """
        self._temporary_drop = enabled
        self._temporary_drops_forbidden = not allow_drops
        self._temporary_staging_dir = staging_dir if enabled else None
        self._table.set_temporary_mode(
            copy_only=enabled,
            drops_allowed=allow_drops,
            mutations_allowed=allow_mutations,
        )

    def _confirm_move(self, sources: list[str], target_rel: str) -> bool:
        """Confirm a destructive move before the originals are removed."""
        dest_label = target_rel or os.path.basename(self._current_directory.rstrip(os.sep))
        return _confirm_dialog(
            self,
            tr("dnd.confirm_move_title"),
            tr("dnd.confirm_move", len(sources)).format(dest=dest_label),
        )

    def _resolve_conflicts(
        self, sources: list[str], target_rel: str, move: bool
    ) -> list[ImportItem]:
        """Build the import plan, asking once per conflict.

        The prompt offers Replace / Keep both / Skip and, when more than one file
        already exists, an Apply-to-all checkbox that reuses the choice.
        """
        destinations = [destination_for(self._current_directory, target_rel, s) for s in sources]
        allow_apply_all = sum(1 for d in destinations if os.path.exists(d)) > 1
        plan: list[ImportItem] = []
        claimed: set[str] = set()
        bulk: str | None = None
        for src, target in zip(sources, destinations, strict=True):
            # Two dropped items of one name never share a destination.
            dest = unique_name(target, claimed) if target in claimed else target
            claimed.add(dest)
            if not os.path.exists(dest):
                plan.append(ImportItem(src, dest, move))
                continue
            choice = bulk
            if choice is None:
                choice, apply_all = self._ask_conflict(os.path.basename(src), allow_apply_all)
                if apply_all:
                    bulk = choice
            if choice == "replace":
                plan.append(ImportItem(src, dest, move, replace=True))
            elif choice == "keepboth":
                free = unique_name(dest, claimed)
                claimed.add(free)
                plan.append(ImportItem(src, free, move))
            # "skip": keep the existing file and drop the incoming one.
        return plan

    def _ask_conflict(self, name: str, allow_apply_all: bool) -> tuple[str, bool]:
        """Ask what to do with a name that already exists; (choice, apply_all)."""
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle(tr("dnd.conflict_title"))
        msg.setText(tr("dnd.conflict_body").format(name=name))
        replace = msg.addButton(tr("dnd.conflict_replace"), QMessageBox.ButtonRole.DestructiveRole)
        keep = msg.addButton(tr("dnd.conflict_keep_both"), QMessageBox.ButtonRole.AcceptRole)
        msg.addButton(tr("dnd.conflict_skip"), QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(keep)
        if allow_apply_all:
            msg.setCheckBox(QCheckBox(tr("dnd.conflict_apply_all")))
        msg.exec()
        clicked = msg.clickedButton()
        check = msg.checkBox()
        apply_all = check.isChecked() if check is not None else False
        if clicked is replace:
            return "replace", apply_all
        if clicked is keep:
            return "keepboth", apply_all
        return "skip", apply_all

    @Slot(list)
    def _on_copy_requested(self, items: list[ImportItem]) -> None:
        """Run the table's "Copy to" plan on the import worker."""
        if self._importing:
            QMessageBox.warning(self, tr("ctx.error_title"), tr("ctx.copy_busy"))
            return
        self._start_import(items, copy_to=True)

    def _start_import(self, items: list[ImportItem], *, copy_to: bool = False) -> None:
        """Run the copy/move plan in its own thread (drops paused meanwhile).

        ``copy_to`` items leave the share: they are staged next to their
        destination and reported as a copy.
        """
        self._copying_out = copy_to
        self._importing = True
        self._table.set_drop_enabled(False)
        # Seeded before the thread starts, so the busy indicator appears with the
        # drop itself instead of waiting for the first worker report.
        self._import_progress = CopyProgress(
            phase=ImportPhase.SCAN,
            items_done=0,
            items_total=len(items),
            files_done=0,
            bytes_done=0,
        )
        self._loading_overlay.reset_cancel()
        self._sync_loading_overlay()
        self._import_thread = QThread()
        staging_dir = None if copy_to else self._temporary_staging_dir
        self._import_worker = ImportWorker(items, staging_dir=staging_dir)
        self._import_worker.moveToThread(self._import_thread)
        self._import_thread.started.connect(self._import_worker.run)
        self._import_worker.progress.connect(
            self._on_import_progress, Qt.ConnectionType.QueuedConnection
        )
        self._import_worker.finished.connect(
            self._on_import_finished, Qt.ConnectionType.QueuedConnection
        )
        self._import_thread.start()

    @Slot(object)
    def _on_import_progress(self, progress: CopyProgress) -> None:
        """Mirror the worker's advance in the busy overlay."""
        self._import_progress = progress
        self._sync_loading_overlay()

    def _cancel_import(self) -> None:
        """Ask the running import to stop at its next file boundary."""
        worker = self._import_worker
        if worker is not None:
            worker.cancel()

    @Slot(int, int, list, bool)
    def _on_import_finished(
        self, imported: int, failed: int, errors: list, cancelled: bool
    ) -> None:
        total = self._import_progress.items_total if self._import_progress else imported
        self._importing = False
        self._import_progress = None
        self._table.set_drop_enabled(not self._temporary_drops_forbidden)
        self._join_thread(self._import_thread)
        self._import_thread = None
        self._import_worker = None
        self._sync_loading_overlay()
        if self._current_directory:
            # Reload the local tree (the dropped files are on disk now) while
            # keeping the user in the folder they were browsing.
            self.load_local_files(
                self._current_directory,
                restore_view=(self._table.current_path, None),
                keep_planned=True,
            )
        if self._copying_out:
            self._report_copy(total, imported, failed, errors, cancelled)
        elif cancelled:
            self.import_finished.emit(
                tr("dnd.import_cancelled", total).format(done=imported), "warning"
            )
        elif failed and imported:
            self.import_finished.emit(
                tr("dnd.import_partial", imported).format(failed=failed), "warning"
            )
        elif failed:
            detail = errors[0] if errors else ""
            self.import_finished.emit(tr("dnd.import_failed").format(error=detail), "warning")
        else:
            self.import_finished.emit(tr("dnd.imported", imported), "success")

    def _report_copy(
        self, total: int, copied: int, failed: int, errors: list, cancelled: bool
    ) -> None:
        if cancelled:
            message = tr("ctx.copy_cancelled").format(done=copied, total=total)
            self.import_finished.emit(message, "warning")
        elif failed:
            if total == 1:
                message = tr("ctx.error_copy").format(error=errors[0])
            else:
                message = tr("ctx.copy_many_failed", failed)
            QMessageBox.warning(self, tr("ctx.error_title"), message)
        elif copied > 1:
            QMessageBox.information(
                self, tr("ctx.copy_dialog_title"), tr("ctx.copy_many_done", copied)
            )

    def _stop_import(self) -> None:
        """Cancel and join a running import (panel teardown)."""
        worker = self._import_worker
        if worker is not None:
            worker.cancel()
            with contextlib.suppress(RuntimeError):
                worker.finished.disconnect()
            worker.deleteLater()
        self._join_thread(self._import_thread)
        self._import_thread = None
        self._import_worker = None
        self._importing = False
        self._import_progress = None
        self._table.set_drop_enabled(not self._temporary_drops_forbidden)
        self._sync_loading_overlay()

    def stop_background_work(self) -> None:
        """Cancel and join every background worker before the panel closes.

        Main-window shutdown calls this so a scan or import still in flight can
        never outlive the panel: destroying a live ``QThread`` aborts the app.
        """
        self._consistency_timer.stop()
        self._stop_scan()
        self._stop_import()

    def _sync_loading_overlay(self) -> None:
        """Show the busy overlay for the work in flight, or hide it.

        The overlay is shared by the folder scan and the drag & drop import, so
        its state is derived from both: a scan ending while an import runs must
        not hide the import's indicator (and the reverse). The import wins, being
        the one the user is waiting on.
        """
        if self._importing and self._import_progress is not None:
            self._loading_overlay.setGeometry(self._table_container.rect())
            self._loading_overlay.show_import(self._import_progress)
            return
        if self._overlay_scan_active:
            self._loading_overlay.setGeometry(self._table_container.rect())
            self._loading_overlay.show_loading()
            return
        self._loading_overlay.hide_loading()

    def eventFilter(self, watched: QObject, event) -> bool:
        from PySide6.QtCore import QEvent

        if (
            watched == self._search
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
        ):
            # Esc clears and closes the filter; the list must not keep hiding
            # rows behind a field that is no longer on screen.
            self._btn_search.setChecked(False)
            self._table.setFocus(Qt.FocusReason.OtherFocusReason)
            return True
        if watched == self._table_container and event.type() == QEvent.Type.Resize:
            if self._loading_overlay.isVisible():
                self._loading_overlay.setGeometry(self._table_container.rect())
            if self._empty_state_label.isVisible():
                # Centre the message over the rows, not over the navigation bar.
                self._empty_state_label.setGeometry(self._table.geometry())
            if self._setup_prompt.isVisible():
                self._setup_prompt.setGeometry(self._table.geometry())
        return super().eventFilter(watched, event)

    def _refresh_matcher(self) -> IgnoreMatcher:
        """Return the bucket matcher, reloading it when its inputs changed."""
        directory = self._current_directory
        if self._matcher is None:
            pattern_set = tuple(extra_ignore_patterns())
            self._matcher = IgnoreMatcher(directory, pattern_set)
            self._extras_stamp = pattern_set
            self._ignore_stamp = ignore_file_stamp(directory)
            return self._matcher
        stamp = ignore_file_stamp(directory)
        pattern_set = tuple(extra_ignore_patterns())
        if stamp != self._ignore_stamp or pattern_set != self._extras_stamp:
            self._ignore_stamp = stamp
            self._extras_stamp = pattern_set
            # One rebuild covers both inputs: set_extra_patterns re-reads the
            # ignore file too.
            self._matcher.set_extra_patterns(pattern_set)
        return self._matcher

    @Slot(bool)
    def _refresh_excluded_rows(self, _show: bool = True) -> None:
        """Fill the table's "excluded items" view from the current rules.

        The walk runs on the UI thread, like the periodic consistency pass: it
        is the same metadata-only pass, entered only when the view asks for it
        or when a reload happens with the option on. The verdicts come from the
        engine's matcher, so a row here is exactly one the client will not
        transfer.
        """
        if not self._current_directory or self._matcher is None or not self._table.show_excluded:
            self._table.set_excluded_entries([])
            return
        report = scan_exclusions(self._current_directory, self._refresh_matcher())
        transfers = [
            FileTransfer(
                filepath=entry.path,
                direction="—",
                size=entry.size,
                status=TransferStatus.EXCLUDED,
                exclusion=entry.reason,
                mtime=entry.mtime,
            )
            for group in report.groups
            for entry in group.entries
        ]
        self._table.set_excluded_entries(transfers)

    @Slot(list)
    def _on_ignore_rule_toggle(self, targets: list[FileTransfer]) -> None:
        """Exclude the selection from the sync, or include a row again.

        The write goes to the folder's ``.hsyncignore`` — the same file the
        *Ignore rules…* editor edits, which the running client watches — so the
        confirmation shows the exact lines first, and the tree is reloaded
        afterwards: the row moves between the synchronised set and the excluded
        one instead of waiting for the periodic consistency pass.
        """
        if not targets or not self._current_directory:
            return
        # The menu already refuses while the engine runs; this is the defence in
        # depth for any other caller.
        if self._table.sync_active:
            return
        include = all(transfer.status is TransferStatus.EXCLUDED for transfer in targets)
        try:
            edits = [
                RuleEdit(
                    literal_pattern(transfer.filepath, is_dir=transfer.filepath.endswith("/")),
                    negate=include,
                )
                for transfer in targets
            ]
        except ValueError as exc:
            # A name that cannot be written as one rule (a line break, a
            # backslash): explain rather than write something that would match
            # another entry.
            QMessageBox.warning(self, tr("ctx.ignore_title"), str(exc))
            return
        if not self._confirm_ignore_edit(edits, include=include, targets=targets):
            return
        try:
            written = update_rules(self._current_directory, edits)
        except (OSError, UnicodeDecodeError) as exc:
            QMessageBox.warning(
                self, tr("ctx.ignore_title"), tr("ctx.ignore_error").format(error=exc)
            )
            return
        self._refresh_matcher()
        if not written:
            return
        view = (self._table.current_path, [transfer.filepath for transfer in targets])
        self.load_local_files(self._current_directory, restore_view=view, keep_planned=True)

    def _confirm_ignore_edit(
        self, edits: list[RuleEdit], *, include: bool, targets: list[FileTransfer]
    ) -> bool:
        """Ask before editing the user's rule file, showing every line to add."""
        shown = [edit.line for edit in edits[:_IGNORE_CONFIRM_MAX_LINES]]
        message = [tr("ctx.confirm_include" if include else "ctx.confirm_exclude"), ""]
        message += shown
        if len(edits) > len(shown):
            message.append(tr("ctx.confirm_more").format(count=len(edits) - len(shown)))
        if include:
            # Re-including a built-in default means the file starts being
            # synchronised: a policy change must not happen unannounced.
            reason = next((t.exclusion for t in targets if t.exclusion), None)
            if reason is not None and reason.kind == "default":
                message += ["", tr("ctx.confirm_include_builtin").format(rule=rule_label(reason))]
        return _confirm_dialog(
            self,
            tr("ctx.confirm_include_title" if include else "ctx.confirm_exclude_title"),
            "\n".join(message),
        )

    @Slot()
    def _show_exclusions_dialog(self) -> None:
        """Report what the ignore rules keep out of the share (read-only).

        The rules are the engine's: the dialog walks with the panel's matcher,
        which is built from the same ``.hsyncignore`` and extra patterns the
        client is launched with.
        """
        if not self._current_directory:
            return
        dialog = ExclusionsDialog(
            self._current_directory,
            self._refresh_matcher(),
            self,
            # A rule edited mid-run would leave the computed plan describing
            # rules that no longer exist, so the same lock the row action gets
            # applies here: the report stays readable, its editor does not open.
            edit_blocked_tip=tr("tip.disabled_during_sync") if self._table.sync_active else None,
        )
        # An edit from the report changes the rules for the list behind it too.
        dialog.rules_changed.connect(self._refresh_excluded_rows)
        dialog.exec()

    @Slot()
    def _check_directory_consistency(self) -> None:
        """Reconcile the table with the on-disk state on a timer tick."""
        base = self._current_directory
        if not base or not os.path.isdir(base):
            self._consistency_timer.stop()
            return
        current_files = self._scan_current_files(base)
        if current_files is None:
            # The share root itself is unreadable: abort rather than diff an
            # empty set, which would drop every row.
            return
        # Direction-blocked rows are tracked too: without them the scan would
        # re-add a download-only local file as a new "Local" row and trigger a
        # comparison on every tick. A claim the disk contradicts is dropped here.
        blocked_local = self._table.reconcile_blocked_with_disk(current_files)
        table_files = set(self._table._transfers) | blocked_local
        new_files = current_files - table_files
        if new_files:
            # Batch the additions: one rebuild instead of one per new path.
            self._table.add_transfers_batch(self._scanned_transfers(base, new_files))
        self._remove_vanished_rows(table_files - current_files)
        if new_files:
            # A path appeared on disk that the event flow never reported (e.g. a
            # rename destination whose live event was lost). Let the window
            # refresh the statuses so it stops reading as a stale "Local".
            self.scan_found_new_files.emit()
        self._request_status_for_stalled_rows()

    def _scan_current_files(self, base: str) -> set[str] | None:
        """Return the relative paths currently on disk under *base*.

        Returns ``None`` when the share root itself is unreadable (a nested
        unreadable directory only skips its subtree, like ``os.walk``).
        """
        prefix = scandir_child_prefix(base)
        matcher = self._refresh_matcher()
        current_files: set[str] = set()
        # Iterative scandir: no Path object per entry and no Path.relative_to
        # per file. ``entry.path`` is already absolute and the relative key is a
        # plain prefix slice, normalized to POSIX like the scan worker's keys.
        stack = [base]
        while stack:
            root = stack.pop()
            has_dir = False
            visible: list[os.DirEntry[str]] = []
            recurse: list[str] = []
            try:
                with os.scandir(root) as it:
                    for entry in it:
                        try:
                            # Mirror os.walk's dir/file split (symlinks follow
                            # for classification), but only real directories
                            # are recursed, exactly like os.walk(followlinks=False).
                            is_dir = entry.is_dir()
                            is_dir_real = entry.is_dir(follow_symlinks=False)
                        except OSError:
                            continue
                        if not is_synced_entry(matcher, entry.path, is_dir=is_dir):
                            continue
                        if is_dir:
                            has_dir = True
                            if is_dir_real:
                                recurse.append(entry.path)
                        else:
                            visible.append(entry)
            except OSError:
                if root == base:
                    return None
                # A nested directory vanished or is unreadable: skip that
                # subtree only, like os.walk(onerror=None).
                continue
            if not visible and not has_dir and root != base:
                current_files.add(to_posix_separators(root[len(prefix) :]) + "/")
            for entry in visible:
                current_files.add(to_posix_separators(entry.path[len(prefix) :]))
            stack.extend(recurse)
        return current_files

    @staticmethod
    def _scanned_transfers(base: str, new_files: set[str]) -> list[FileTransfer]:
        """Build resting LOCAL rows for paths found on disk but not yet shown."""
        transfers: list[FileTransfer] = []
        for rel_path in new_files:
            full_path = Path(base) / rel_path
            is_dir_entry = rel_path.endswith("/")
            try:
                stat = full_path.stat()
                size = 0 if is_dir_entry else stat.st_size
                mtime = stat.st_mtime
            except OSError:
                size = 0
                mtime = 0.0
            transfers.append(
                FileTransfer(
                    filepath=rel_path,
                    direction="—",
                    size=size,
                    bytes_transferred=0,
                    status=TransferStatus.LOCAL,
                    mtime=mtime,
                )
            )
        return transfers

    def _remove_vanished_rows(self, deleted_files: set[str]) -> list[str]:
        """Drop rows whose path is gone from disk; return the removed paths.

        A resting LOCAL row is a stale scan entry and is removed at once; a
        SYNCED/ERROR row was a real file deleted locally after a previous sync,
        so it mirrors the remote-deletion UX (red "Deleted" for 3 s) even when
        the structured delete event was missed. Rows the engine still owns
        (``_BUSY_STATUSES``: planned transfers are not on disk yet, in-flight rows
        are mid-write, a marker row is already gone) are left alone: a plan is not
        a disk fact, and marking thousands of pending downloads deleted both
        misreports the plan and floods the table with rebuilds.
        """
        removed: list[str] = []
        remove_now: list[str] = []
        for rel_path in deleted_files:
            existing = self._table._transfers.get(rel_path)
            if existing is None:
                continue
            if existing.status in _BUSY_STATUSES:
                continue
            removed.append(rel_path)
            if existing.status == TransferStatus.LOCAL:
                remove_now.append(rel_path)
            else:
                self._table.mark_deleted(rel_path)
        if remove_now:
            # Batch the removals into a single rebuild too.
            self._table.remove_transfers(remove_now)
        return removed

    def _request_status_for_stalled_rows(self) -> None:
        """Ask for a status refresh when an in-flight row stopped reporting.

        The engine owns in-flight rows, so this is the safety net for a lost
        terminal event (or a wedged transfer): the refresh makes the engine
        re-state the file's status, which resolves the row. Asked once per stall
        and then again every ``_STALL_REASK_SECONDS`` while it lasts — the
        refresh itself can fail (a link that is down), and the row must still not
        stay in flight forever. A fresh sample (or a resolved row) clears the
        record, so the next stall starts over.
        """
        stalled = set(
            self._table.stale_in_flight_paths(now=time(), timeout=IN_FLIGHT_STALE_SECONDS)
        )
        if not stalled:
            self._stall_reported.clear()
            self._stall_asked_at = 0.0
            return
        now = time()
        if stalled == self._stall_reported and now - self._stall_asked_at < _STALL_REASK_SECONDS:
            return
        self._stall_reported = stalled
        self._stall_asked_at = now
        self.scan_found_new_files.emit()

    def update_file_status(self, *args: Any, **kwargs: Any) -> None:
        """Forward to ``FileTransferTable.update_file_status`` (same arguments)."""
        self._table.update_file_status(*args, **kwargs)

    def retain_blocked(self, paths: set[str]) -> None:
        """Forget the direction-blocked rows a comparison no longer reports."""
        self._table.retain_blocked(paths)

    def mark_deleted(self, filepath: str) -> None:
        self._table.mark_deleted(filepath)

    def rename_file(
        self,
        old_path: str,
        new_path: str,
        mtime: float = 0.0,
    ) -> None:
        self._table.rename_file(old_path, new_path, mtime)

    def update_transfer_progress(self, *args: Any, **kwargs: Any) -> None:
        """Forward to ``FileTransferTable.update_transfer_progress`` (same arguments)."""
        self._table.update_transfer_progress(*args, **kwargs)

    def mark_failed(self, filepath: str, transfer_id: str = "") -> None:
        """Flag a row whose transfer gave up after retries."""
        self._table.mark_failed(filepath, transfer_id)

    def mark_deferred(self, filepath: str) -> None:
        """Flag a row whose attempt ended in a scheduled retry."""
        self._table.mark_deferred(filepath)

    def clear_transient_progress(self, base_path: str = "") -> None:
        """Drop in-flight markers left behind when the engine stops."""
        self._table.clear_transient_progress(base_path)

    @property
    def table(self) -> FileTransferTable:
        return self._table

    @property
    def is_comparing(self) -> bool:
        """Whether the window reported a running comparison."""
        return self._comparing

    def set_comparing(self, comparing: bool) -> None:
        """Tell the empty state that a comparison is running (or ended)."""
        if comparing == self._comparing:
            return
        self._comparing = comparing
        self._sync_filter_state()

    def _pending_button_text(self, count: int) -> str:
        """The scope toggle's label; the count is the share's pending total."""
        label = tr("file.pending_toggle")
        return f"{label} ({count})" if count else label

    @Slot(bool)
    def _on_pending_scope_changed(self, active: bool) -> None:
        """The global list has no folder to navigate: swap the chrome for it."""
        # A navigation from inside the list leaves the scope: keep the button in
        # step without bouncing the toggle back into the table.
        if self._btn_pending.isChecked() != active:
            with QSignalBlocker(self._btn_pending):
                self._btn_pending.setChecked(active)
        self._btn_back.setEnabled(self._table.can_go_back())
        self._btn_forward.setEnabled(self._table.can_go_forward())
        self._btn_up.setEnabled(bool(self._table.current_path) and not active)
        self._breadcrumb_icon.setVisible(not active)
        if active:
            self._breadcrumb_label.setText(tr("file.pending_breadcrumb"))
            self._breadcrumb_label.setToolTip(tr("tip.pending_toggle"))
        else:
            self._update_breadcrumb()
        self._sync_filter_state()

    @Slot(str)
    def _on_reveal_requested(self, filepath: str) -> None:
        """Leave the list or the search, open the item's folder and select it."""
        folder, _separator, name = filepath.rpartition("/")
        self._btn_pending.setChecked(False)
        if self._search.text():
            # A search result points inside a subfolder: clearing the query is
            # what makes the revealed folder show its contents again.
            self._clear_search()
        self._table.restore_view(folder, name or None)

    def _clear_search(self) -> None:
        """Clear the filter and apply it now, without waiting for the debounce."""
        with QSignalBlocker(self._search):
            self._search.clear()
        self._sync_clear_button()
        self._search_timer.stop()
        self._apply_text_filter()

    def _search_tooltip(self) -> str:
        """Tooltip with the real platform chord (⌘F on macOS, not "Ctrl+F")."""
        chord = QKeySequence(QKeySequence.StandardKey.Find).toString(
            QKeySequence.SequenceFormat.NativeText
        )
        return tr("tip.file_filter").replace("{shortcut}", chord)

    def _focus_search(self) -> None:
        """Open the filter from the keyboard and select what is there."""
        if not self._btn_search.isEnabled():
            return
        self._btn_search.setChecked(True)
        self._search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._search.selectAll()

    @Slot(bool)
    def _on_search_toggled(self, checked: bool) -> None:
        self._search.setVisible(checked)
        if checked:
            self._search.setFocus(Qt.FocusReason.OtherFocusReason)
            self._search.selectAll()
            return
        # Closing the field must not leave an invisible filter behind: clear it
        # and apply the empty filter at once (the debounce would leave the old
        # query active for a moment).
        self._clear_search()

    @Slot()
    def _apply_text_filter(self) -> None:
        self._table.set_text_filter(self._search.text())

    def _sync_clear_button(self) -> None:
        """Keep Qt's clear button visible only while the query is not empty.

        ``QLineEdit`` leaves its built-in clear button visible once the text
        becomes empty (Backspace or ``clear()``), so re-evaluate it here.
        """
        want = bool(self._search.text())
        if want != self._search.isClearButtonEnabled():
            self._search.setClearButtonEnabled(want)
            # Qt builds a new, unnamed clear button each time it is enabled.
            label_line_edit(self._search, tr("file.filter_placeholder"))

    @Slot(str)
    def _on_search_text(self, _text: str) -> None:
        self._sync_clear_button()
        self._search_timer.start()

    @Slot()
    def _sync_filter_state(self) -> None:
        """Re-render the pending count and the empty state it can create."""
        scope = self._btn_pending.isChecked()
        self._btn_pending.setText(self._pending_button_text(self._table.pending_count()))
        query = self._search.text().strip()
        # A running scan owns the answer: its result is what fills the list, and
        # the busy overlay sits on top anyway.
        empty = (
            self._table.model().rowCount() == 0
            and bool(self._table.base_directory)
            and not self._overlay_scan_active
        )
        if empty:
            # A query that matches nothing is the most specific answer; then a
            # running check outranks everything (its result may change the
            # answer), and "nothing pending" is only true once the engine
            # classified what it is showing. Without a query or a scope the plain
            # answer is that the folder holds nothing.
            if query:
                text = tr("file.filter_no_match").replace("{query}", query)
            elif scope and self._comparing:
                text = tr("file.filter_comparing")
            elif scope and not self._table.share_has_classified_rows():
                text = tr("file.filter_not_compared")
            elif scope:
                text = tr("file.pending_empty")
            else:
                text = tr("file.empty_folder")
            self._empty_state_label.setText(text)
        self._empty_state_label.setVisible(empty)
        if empty:
            self._empty_state_label.setGeometry(self._table.geometry())
            self._empty_state_label.raise_()

    def _label_nav_controls(self) -> None:
        """Name the icon-only navigation controls for tooltips and screen readers."""
        label_icon_button(self._btn_back, tr("nav.back"))
        label_icon_button(self._btn_forward, tr("nav.forward"))
        label_icon_button(self._btn_up, tr("nav.up"))
        label_icon_button(self._btn_search, self._search_tooltip())
        label_line_edit(self._search, tr("file.filter_placeholder"))

    def retranslate_view_filter(self) -> None:
        """Re-apply the navigation, pending and search wording after a language change."""
        self._retranslate_setup_prompt()
        self._btn_pending.setToolTip(tr("tip.pending_toggle"))
        if self._btn_pending.isChecked():
            self._breadcrumb_label.setText(tr("file.pending_breadcrumb"))
        self._label_nav_controls()
        self._sync_filter_state()

    def retranslate_columns(self) -> None:
        """Re-apply the localized table column headers (on language change)."""
        self._table.retranslate()

    def refresh_fonts(self) -> None:
        """Re-apply the table fonts after a global font-size change."""
        self._table.refresh_fonts()
        self._detail.refresh_fonts()
        self._apply_setup_prompt_font()

    # ── "No folder yet" welcome ─────────────────────────────────────────────

    def _build_setup_prompt(self) -> None:
        """The welcome over the empty list while no folder is configured.

        Dismissing the first-run wizard ("Do this later") left an empty table
        and a disabled Start, with the way back only in the menus: the list
        area says what is missing and offers the guided setup instead.
        """
        self._setup_prompt = QWidget(self._table_container)
        self._setup_prompt.setObjectName("setupPrompt")
        layout = QVBoxLayout(self._setup_prompt)
        layout.setSpacing(10)
        layout.addStretch(1)
        self._setup_title = QLabel(self._setup_prompt)
        self._setup_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._setup_title.setWordWrap(True)
        self._setup_body = QLabel(self._setup_prompt)
        self._setup_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._setup_body.setWordWrap(True)
        self._setup_body.setObjectName("mutedHint")
        # A fixed line length; the height follows it (``_fit_setup_body``).
        self._setup_body.setFixedWidth(_SETUP_PROMPT_TEXT_PX)
        self._setup_button = QPushButton(self._setup_prompt)
        self._setup_button.setObjectName("setupPromptButton")
        set_style_property(self._setup_button, "primary", True)
        self._setup_button.clicked.connect(self.setup_requested)
        layout.addWidget(self._setup_title)
        layout.addWidget(self._setup_body, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(6)
        layout.addWidget(self._setup_button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        self._retranslate_setup_prompt()
        self._apply_setup_prompt_font()
        self._setup_prompt.hide()

    def _retranslate_setup_prompt(self) -> None:
        self._setup_title.setText(tr("file.setup_title"))
        self._setup_body.setText(tr("file.setup_body"))
        self._setup_button.setText(tr("file.setup_button"))
        self._fit_setup_body()

    def _fit_setup_body(self) -> None:
        """Give the paragraph the height its wrapped lines need.

        A word-wrapped label placed with an alignment gets no height-for-width
        from the layout: it kept one line's height and clipped the rest.
        """
        self._setup_body.setMinimumHeight(self._setup_body.heightForWidth(_SETUP_PROMPT_TEXT_PX))

    def _apply_setup_prompt_font(self) -> None:
        """A heading a step above the body text, following the font size setting."""
        title_font = QFont(self.font())
        title_font.setPointSizeF(self.font().pointSizeF() * 1.25)
        title_font.setBold(True)
        self._setup_title.setFont(title_font)
        self._fit_setup_body()

    def set_setup_prompt_visible(self, visible: bool) -> None:
        """Show the welcome while no folder is configured (the window decides).

        Without a folder there is nothing to filter or search: those buttons are
        disabled rather than offering a view that can only be empty.
        """
        self._setup_prompt.setVisible(visible)
        if visible:
            self._btn_pending.setChecked(False)
            self._btn_search.setChecked(False)
        self._btn_pending.setEnabled(not visible)
        self._btn_search.setEnabled(not visible)
        if visible:
            self._setup_prompt.setGeometry(self._table.geometry())
            self._setup_prompt.raise_()

    def mark_verified(self) -> None:
        """Record that the rows were compared with the remote just now."""
        self._table.mark_verified()

    @property
    def last_verified_at(self) -> float | None:
        """When the shown rows were last compared, ``None`` if never."""
        return self._table.last_verified_at

    def has_verified_snapshot(self) -> bool:
        """Whether the panel currently shows a verified snapshot."""
        return self._table.last_verified_at is not None

    def refresh_icons_for_theme(self) -> None:
        self._btn_back.setIcon(get_icon("go-previous"))
        self._btn_forward.setIcon(get_icon("go-next"))
        self._btn_up.setIcon(get_icon("go-up"))
        self._detail._btn_close.setIcon(get_icon("window-close"))
        # Link colours are baked into the rich text: rebuild them for the theme.
        self._update_breadcrumb()
        self._detail.refresh_link_color()
        self._table.refresh_view()
