# mypy: disable-error-code="attr-defined, has-type, assignment, call-overload, arg-type, operator, index, union-attr, return-value"
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""ActionsMixin: action bar, sync controls and preview."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from hsync_common.format import mbps_to_bps
from PySide6.QtCore import QSettings, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QMessageBox,
)

from hsync_desktop.bandwidth_dialog import BandwidthDialog
from hsync_desktop.config import (
    DEFAULT_P2P_ENABLED,
)
from hsync_desktop.engine import (
    TrashListResult,
    build_manual_command,
    empty_trash,
    find_hsync_binary,
    list_trash,
    restore_all_from_trash,
    restore_from_trash,
)
from hsync_desktop.file_panel.transfer_table import selection_subdir
from hsync_desktop.foreground import app_in_foreground
from hsync_desktop.i18n import tr
from hsync_desktop.preview_summary_dialog import PreviewStats, PreviewSummaryDialog
from hsync_desktop.settings import (
    SETTINGS_APP,
    SETTINGS_ORG,
    build_selection_args,
    get_bandwidth_limits,
    get_deletion_policy,
    get_sync_direction,
    has_seen_plan_confirmation,
    is_auto_apply_enabled,
    is_simulation_mode,
    mark_plan_confirmation_seen,
    trash_retention_days,
)
from hsync_desktop.sync_stamp import SyncStamp
from hsync_desktop.trash_dialog import TrashDialog
from hsync_desktop.widgets.dialogs import dialog_parent

if TYPE_CHECKING:
    from hsync_desktop.engine.async_probe import AsyncCall, AsyncProbe


class ActionsMixin:
    # Release update check (ADR-0048): the probe is created on first use, and
    # ``manual`` records whether the in-flight result answers a Help-menu click
    # or the opt-in startup check (the two render differently).
    _update_probe: AsyncProbe | None
    _update_manual: bool
    # True from a launch into the tray (``--minimized``) until the window is
    # first revealed: the opt-in check must not pop a dialog over a background
    # start, so it waits for the operator to actually open the window.
    _startup_update_check_pending: bool

    # The trash count shown on the "Sync → Trash…" item, refreshed off the UI
    # thread when the Sync menu opens (created on first use; None until then).
    _trash_call: AsyncCall | None

    # Scoped Send/Receive target ``(subdir, direction)``; None when idle. Declared
    # here so the composed ``MainWindow`` shares the optional type.
    _pending_selection_sync: tuple[str, str] | None
    # Folder/row captured before the scoped op reloads the file panel.
    _selection_sync_view: tuple[str, str | None] | None
    # p2p role state (unknown until the election event). Declared here so the
    # composed ``MainWindow`` shares the optional type.
    _role_known: bool
    _is_master: bool | None
    _connected: bool
    # Comparison window and its outcome (see MainWindow.__init__).
    _comparison_in_flight: bool
    _comparison_errored: bool
    # The engine reported a connection failure (see EventsMixin._link_down).
    _link_down: bool
    _sync_stamp: SyncStamp
    _peers_total: int

    @Slot(object)
    def _on_file_selection_changed(self, _selection=None) -> None:
        """Recompute the File menu from the table's current selection.

        Driven by the selection as a whole, not by one row: with a
        multi-selection every action either applies to all entries or is
        disabled. Rename/trash are disabled while the engine still owns any
        selected path (planned or in-flight transfer) and Copy to for entries
        not materialized on disk; the table's ``_ctx_*`` guards remain the
        backstop while the menu is open.
        """
        self._refresh_file_actions()

    def _refresh_file_actions(self) -> None:
        """Enable each File action for the current yes/no/partial selection."""
        table = self._file_panel._table
        # Not selection-driven: the folder being browsed is what it opens, which
        # is the only reachable target in a folder with no rows.
        self._act_file_open_folder.setEnabled(bool(table.base_directory))
        transfers = table.selected_transfers()
        if not transfers:
            self._set_file_menu_enabled(False)
            return
        self._set_file_menu_enabled(True)
        single = len(transfers) == 1
        any_busy = any(table._entry_is_busy(transfer) for transfer in transfers)
        all_copyable = all(table._copy_enabled(transfer) for transfer in transfers)
        # One scoped run covers one folder, so Send/Receive are offered only when
        # the whole selection resolves to the same ``--subdir``.
        same_scope = len({selection_subdir(transfer.filepath) for transfer in transfers}) == 1
        is_dir = transfers[0].filepath.endswith("/")

        self._act_file_open.setEnabled(single)
        self._act_file_open_containing.setEnabled(single)
        self._act_file_open_with.setEnabled(single and not is_dir)
        self._act_file_copy_to.setEnabled(all_copyable)
        self._act_file_copy_path.setEnabled(True)
        self._act_file_copy_path_relative.setEnabled(True)
        self._act_file_rename.setEnabled(single and not any_busy)
        # One rule with the row menu (``FileTransferTable.trash_availability``):
        # the shortcut must refuse exactly what the context menu refuses, and the
        # reason travels as the action's tooltip (the File menu shows it).
        trash_enabled, trash_reason = table.trash_availability(transfers)
        self._act_file_trash.setEnabled(trash_enabled)
        self._act_file_trash.setToolTip(tr(trash_reason) if trash_reason else "")
        self._act_file_properties.setEnabled(single)
        selection_sync = not self._engine.is_running and same_scope
        self._act_file_send.setEnabled(selection_sync)
        self._act_file_receive.setEnabled(selection_sync)
        # Keep the temporary-share control lock after a selection change.
        apply_temporary_lock = getattr(self, "_apply_temporary_lock", None)
        if callable(apply_temporary_lock):
            apply_temporary_lock()

    # ── File menu action wrappers ─────────────────────────────────────────
    def _get_selected_transfers(self) -> list:
        """Every transfer selected in the file panel (empty when none)."""
        return self._file_panel._table.selected_transfers()

    def _get_selected_transfer(self):
        """Return the currently selected transfer from the file panel, or None.

        The table synthesizes a resting ``LOCAL`` entry for rows with no
        ``FileTransfer`` of their own (aggregated folders), so the File menu
        acts on a selection exactly like the row context menu does.
        """
        table = self._file_panel._table
        row = table._last_selected_row
        if row < 0 or row >= table.model().rowCount():
            return None
        return table._transfer_for_row(row, synthesize=True)

    def _menu_file_open(self) -> None:
        t = self._get_selected_transfer()
        if t:
            self._file_panel._table._ctx_open(t)

    def _menu_file_open_with(self) -> None:
        t = self._get_selected_transfer()
        if t and not t.filepath.endswith("/"):
            self._file_panel._table._ctx_open_with(t)

    def _menu_file_copy_to(self) -> None:
        transfers = self._get_selected_transfers()
        if transfers:
            self._file_panel._table._copy_to_many(transfers)

    def _menu_file_open_containing(self) -> None:
        """Reveal the selected entry in the OS file manager."""
        t = self._get_selected_transfer()
        if t:
            self._file_panel._table._ctx_open_containing(t)

    def _menu_file_open_folder(self) -> None:
        """Open the folder being browsed in the OS file manager."""
        self._file_panel.open_current_folder()

    def _menu_file_copy_path(self) -> None:
        """Copy the selected paths (host-native form), one per line."""
        transfers = self._get_selected_transfers()
        if transfers:
            self._file_panel._table.copy_paths(transfers)

    def _menu_file_copy_path_relative(self) -> None:
        """Copy the selected paths inside the shared folder, one per line."""
        transfers = self._get_selected_transfers()
        if transfers:
            self._file_panel._table.copy_paths(transfers, relative=True)

    def _menu_file_rename(self) -> None:
        t = self._get_selected_transfer()
        if t:
            self._file_panel._table._ctx_rename(t)

    def _menu_file_trash(self) -> None:
        transfers = self._get_selected_transfers()
        if transfers:
            self._file_panel._table._trash_many(transfers)

    @Slot(int)
    def _on_trash_queued(self, count: int) -> None:
        """Report entries parked with no run active: the next sync applies them.

        The rows disappear as soon as the client parks them, so without this the
        window would say nothing about when the removal reaches the other
        devices (``FileTransferTable.trash_queued``).
        """
        text = (
            tr("ctx.trash_queued")
            if count == 1
            else tr("ctx.trash_queued_many").format(count=count)
        )
        self._append_desktop_log("INFO", text)

    def _menu_file_properties(self) -> None:
        t = self._get_selected_transfer()
        if t:
            self._file_panel._table._ctx_properties(t)

    def _menu_file_send(self) -> None:
        transfers = self._get_selected_transfers()
        if transfers:
            self._sync_selection(transfers[0].filepath, "upload-only")

    def _menu_file_receive(self) -> None:
        transfers = self._get_selected_transfers()
        if transfers:
            self._sync_selection(transfers[0].filepath, "download-only")

    @staticmethod
    def _selection_subdir(filepath: str) -> str:
        """Bucket-relative subdirectory a selection sync is scoped to.

        Delegates to the shared definition so the table (which decides whether a
        multi-selection is homogeneous) and the run builder cannot disagree.
        """
        return selection_subdir(filepath)

    @staticmethod
    def _selection_display_name(filepath: str, current_path: str) -> str | None:
        """Row name of the acted-on entry at the folder currently shown.

        The list shows one path segment per row, so a nested target maps to the
        first segment below ``current_path``; this keeps the highlight on the
        row the user acted on after the panel reloads.
        """
        target = filepath.strip("/")
        base = current_path.strip("/")
        if base:
            if target == base:
                return None
            if target.startswith(base + "/"):
                target = target[len(base) + 1 :]
        return target.split("/", 1)[0] if target else None

    def _reflect_engine_started(self) -> None:
        """Reflect a started engine in the buttons and tray."""
        self._btn_start.setEnabled(False)
        self._btn_stop.setEnabled(True)
        if self._tray:
            self._tray.set_running(True)
        self._apply_button_styles()

    def _enter_running_ui(self) -> None:
        """Reflect a started engine in the buttons, tray and menus."""
        self._on_status("connecting")
        self._reflect_engine_started()
        # ``_update_menu_state`` derives the comparison action from
        # ``_can_preview_changes`` (single rule for button, menu action and tray):
        # never enable it here.
        self._update_menu_state()

    def _prepare_engine_run(
        self,
        local_path: str,
        *,
        restore_view: tuple[str, str | None] | None = None,
        persist_path: bool = True,
    ) -> None:
        """Common pre-start bookkeeping shared by every engine (re)start.

        ``persist_path=False`` keeps a temporary-share folder out of the saved
        profile: when the share ends its folder is deleted, so a persisted path
        would point the next launch at a missing directory (and would leak the
        ephemeral share name into the recent folder).
        """
        if persist_path:
            QSettings(SETTINGS_ORG, SETTINGS_APP).setValue("path/local", local_path)
        # A new run clears stale run-scoped toasts but keeps persistent
        # error/warning toasts the user has not dismissed yet.
        self._clear_run_toast(across_runs=True)
        self._file_panel.load_local_files(local_path, restore_view=restore_view)
        self._user_stopped = False
        self._ever_connected = False  # reset per engine process
        self._link_lost_notified = False  # a new run has no lost link to report
        # No window from the previous run may announce a loss for this one.
        self._link_loss_timer.stop()
        self._link_loss_pending = False
        # A new run starts with no transport failure carried over.
        self._conn_reason_code = ""
        self._conn_reason_override = ""
        self._link_down = False
        # The problems describe the run that reported them: a new one starts clean.
        self._problems.clear_all()
        self._p2p_enabled = bool(
            QSettings(SETTINGS_ORG, SETTINGS_APP).value("p2p/enabled", False, bool)
        )
        self._initial_reconcile_done = False
        self._pending_initial_reconcile = False
        self._dry_run_preview_reported = False
        self._last_scan_preview_at = 0.0
        # A fresh process starts with no comparison behind it and no presence yet.
        self._comparison_in_flight = False
        self._comparison_kind: str | None = None
        self._comparison_seq = 0
        self._plan_dialog_open = False
        self._plan_in_flight = False
        self._plan_id: str | None = None
        self._comparison_errored = False
        self._pending_verdicts: dict[str, tuple[str, int, int, int, int]] = {}
        # Paths a terminal event settled while the current comparison ran: its
        # stale plan must not downgrade them (see ``_flush_verdicts``).
        self._settled_during_comparison: set[str] = set()
        # No plan is pending application in a fresh process.
        self._preview_run_to_stop = False
        self._deferred_link_status: str | None = None
        self._deferred_peers: tuple[int, int] | None = None
        # No plan is being prepared: only _start_preview_run enters that state.
        self._preparing_plan = False
        # A new dry-run decides again whether anyone is watching it.
        self._dry_run_unattended = False
        self._sync_stamp = SyncStamp()
        self._peers_total = 0
        self._peers_connected = 0
        # A fresh process runs a fresh p2p election: back to the neutral role.
        self._role_known = False
        self._is_master = None
        self._connected = False
        self._share_total_bytes = -1
        self._retranslate_role()
        self._render_share_size()
        if self._notifier:
            self._notifier.user_stopped = False
        self._mark_new_run()

    def _sync_selection(self, filepath: str, direction: str) -> None:
        """Confirm and run a one-shot Send (upload-only) / Receive (download-only)
        of a selected subtree.

        Only available while stopped (the actions are disabled otherwise). A
        dry-run preview scoped to the selection runs first, so the preview
        summary dialog shows the actions that would be taken; the real one-shot
        starts only on accept. Send is a non-destructive push; Receive is a pull
        and keeps the deletion-risk confirmation.
        """
        if self._engine.is_running:
            self._append_desktop_log("WARNING", tr("sync.selection_busy"))
            self._show_info_banner(tr("sync.selection_busy"), auto_hide_ms=5000, kind="info")
            return
        local_path = self._local_path
        if not local_path:
            self._append_desktop_log("WARNING", "Please select a local directory first.")
            return

        # Same pre-flight prompts as a normal start.
        if direction == "download-only" and not self._check_deletion_risk():
            return
        if not self._check_keyless_p2p():
            return
        if not self._check_disk_space():
            return
        # Same trust pre-flight as a normal start; the fingerprint probe runs off
        # the UI thread, so the scoped run begins from its callback.
        self._ensure_trust(lambda: self._begin_selection_run(filepath, direction))

    def _begin_selection_run(self, filepath: str, direction: str) -> None:
        """Arm and preview the confirmed scoped Send/Receive."""
        local_path = self._local_path
        if not local_path:
            return
        subdir = self._selection_subdir(filepath)
        label = tr("action.send_now") if direction == "upload-only" else tr("action.receive_now")
        self._append_desktop_log("INFO", f"--- {label}: {subdir or '.'} ---")
        view_path = self._file_panel.current_path
        self._selection_sync_view = (
            view_path,
            self._selection_display_name(filepath, view_path),
        )
        self._prepare_engine_run(local_path, restore_view=self._selection_sync_view)
        self._begin_selection_sync(subdir, direction)

        # Preview first (one-shot dry-run scoped to the selection); the real run
        # starts from _show_preview_summary() once the dialog is accepted.
        self._awaiting_preview_for_sync = True
        self._is_dry_run_preview = False
        args = build_selection_args(local_path, subdir, direction, dry_run=True)
        if not self._start_engine(args):
            self._awaiting_preview_for_sync = False
            self._finish_selection_sync("cancelled")
            return
        self._enter_running_ui()

    # ── Scoped Send/Receive outcome helpers ──────────────────────────────

    def _is_window_foreground(self) -> bool:
        """True when the app owns the focused window (the main window or a dialog).

        One definition shared with the notification policy
        (``hsync_desktop.foreground.app_in_foreground``): a modal dialog holds
        the focus while it is open, and treating that as "backgrounded" would
        push an OS notification for a message the app is already showing.
        """
        return app_in_foreground(self)

    def _selection_phase_text(self) -> str:
        """Progress-banner text at the start of a scoped operation."""
        p2p_enabled = bool(
            QSettings(SETTINGS_ORG, SETTINGS_APP).value("p2p/enabled", DEFAULT_P2P_ENABLED, bool)
        )
        return tr("sync.sel_search") if p2p_enabled else tr("sync.sel_server")

    def _begin_selection_sync(self, subdir: str, direction: str) -> None:
        """Arm the scoped-op state and show a persistent progress banner."""
        self._selection_sync_active = True
        self._selection_sync_phase = "preview"
        self._pending_selection_sync = (subdir, direction)
        self._show_info_banner(self._selection_phase_text(), auto_hide_ms=0, kind="progress")

    def _finish_selection_sync(
        self, outcome: str, *, applied: int = 0, send_report: tuple[int, int] | None = None
    ) -> bool:
        """Finalize a scoped Send/Receive and surface its outcome (idempotent).

        ``applied`` is the action count the engine reported for the run (transfers,
        renames and deletes), never a count of UI events: a rename moves no bytes
        and would otherwise read as "nothing to do". Returns True when it actually
        finalized, so a later engine event (``process_finished``) does not
        re-surface the same result.
        """
        if not self._selection_sync_active:
            return False
        args = self._pending_selection_sync
        direction = args[1] if args else ""
        count = applied
        self._selection_sync_active = False
        self._selection_sync_phase = ""
        self._pending_selection_sync = None
        self._selection_sync_view = None
        self._reset_ui_stopped()  # hides the banner, resets buttons/menus
        self._surface_selection_outcome(
            outcome, direction=direction, count=count, send_report=send_report
        )
        return True

    def _surface_selection_outcome(
        self,
        outcome: str,
        *,
        direction: str,
        count: int,
        send_report: tuple[int, int] | None = None,
    ) -> None:
        """Show the scoped-op result (dialog in the foreground, else a notification)."""
        if outcome == "no_devices":
            self._important_selection_outcome(
                tr("sync.sel_no_devices_title"), tr("sync.sel_no_devices_msg")
            )
        elif outcome == "server_unreachable":
            self._important_selection_outcome(
                tr("sync.sel_server_unreachable_title"), tr("sync.sel_server_unreachable_msg")
            )
        elif outcome == "failed":
            self._important_selection_outcome(
                tr("sync.sel_failed_title"), tr("sync.sel_failed_msg")
            )
        elif outcome == "already_synced":
            self._report_result(tr("sync.sel_already_synced"), success=False)
        elif outcome == "done":
            key = "sync.sel_sent_fmt" if direction == "upload-only" else "sync.sel_received_fmt"
            message = tr(key).replace("{count}", str(count))
            accepted, ignored = send_report if send_report is not None else (0, 0)
            # The report describes an upload; a receive has no such split.
            if direction == "upload-only" and ignored > 0:
                # "Sent" alone would claim delivery to devices that ignore
                # incoming files (they are upload-only themselves): name the
                # split so the sender knows who really got the file.
                message = (
                    tr("sync.sel_sent_report_fmt")
                    .replace("{count}", str(count))
                    .replace("{accepted}", str(accepted))
                    .replace("{ignored}", str(ignored))
                )
            self._report_result(message)
        # "cancelled" / "stopped": nothing to show.

    def _important_selection_outcome(self, title: str, message: str) -> None:
        """A modal dialog when the window is focused, otherwise a notification."""
        if self._is_window_foreground():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle(title)
            box.setText(title)
            box.setInformativeText(message)
            box.exec()
        elif self._notifier:
            self._notifier.warning(title, message, category="sync")
        else:
            self._show_info_banner(message, kind="error", title=title)

    def _report_result(self, message: str, *, success: bool = True) -> None:
        """Non-critical run result: a toast now, plus an OS notification when the
        window is out of focus (the manager suppresses it in the foreground, so
        exactly one surface shows)."""
        if success:
            self._show_info_banner(message, kind="success", title=tr("notif.success"))
        else:
            self._show_info_banner(message, kind="info")
        if self._notifier:
            self._notifier.info(tr("app.name"), message, category="sync")

    def _start_selection_run(self, subdir: str, direction: str) -> None:
        """Start the real one-shot Send/Receive after the preview is confirmed."""
        local_path = self._local_path
        if not local_path:
            self._finish_selection_sync("failed")
            return
        self._selection_sync_phase = "run"
        self._prepare_engine_run(local_path, restore_view=self._selection_sync_view)
        args = build_selection_args(local_path, subdir, direction)
        if not self._start_engine(args):
            self._finish_selection_sync("failed")
            return
        self._enter_running_ui()

    def _open_documentation(self) -> None:
        """Open the documentation index in the default browser."""
        from hsync_desktop.docs_links import DOCS_INDEX, open_docs_link

        open_docs_link(DOCS_INDEX)

    def _open_github(self) -> None:
        """Open the project page on GitHub in the default browser."""
        from hsync_desktop.docs_links import GITHUB_REPO, open_docs_link

        open_docs_link(GITHUB_REPO)

    def _show_about(self) -> None:
        """Show the About window: information, credits and license."""
        from hsync_desktop.about_dialog import AboutDialog

        AboutDialog(self).exec()

    def _show_engine_command(self) -> None:
        """Show the last engine invocation and a portable command template.

        The actual record is the in-memory snapshot captured by the engine at
        launch. The portable template is built from the current settings; an
        invalid subfolder filter already showed its warning, so the dialog is
        not opened on top of it.
        """
        from hsync_desktop.engine_command_dialog import EngineCommandDialog

        manual = None
        if self._local_path and os.path.isdir(self._local_path):
            try:
                args = self._build_run_args(self._local_path, force_dry_run=False)
            except ValueError:
                args = None
            else:
                if args is None:
                    return
                manual = build_manual_command(args, QSettings(SETTINGS_ORG, SETTINGS_APP))
        EngineCommandDialog(self._engine.last_launch, manual, self).exec()

    def _open_share_folder(self) -> None:
        """Open the synced folder in the desktop's file manager.

        The tray's everyday shortcut: a window minimised to the tray still lets
        the user reach the files without restoring the app. The folder is the
        live configuration, so it is re-read here rather than cached: an empty or
        vanished path leaves the entry disabled (see ``_update_menu_state``) and
        is a no-op if it is reached anyway.
        """
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        folder = self._local_path
        if not folder or not os.path.isdir(folder):
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    # ── Release update check (ADR-0048) ──────────────────────────────────

    def schedule_startup_update_check(self, *, deferred: bool) -> None:
        """Run the opt-in check now, or on the first reveal of a tray launch.

        A launch from the OS autostart entry (``--minimized``) stays in the tray,
        where a dialog would pop up over a background start: the check is then
        deferred to the moment the window is actually shown
        (``MainWindow.showEvent``), so it is not skipped for the whole session.
        """
        if deferred:
            self._startup_update_check_pending = True
            return
        self.maybe_check_updates_on_startup()

    def maybe_check_updates_on_startup(self) -> None:
        """Run the opt-in update check once per interval, off the UI thread.

        Called once the window is up. Between two requests it reports the
        release the last check already found, so enabling the option right after
        a manual check still answers. It stays silent unless a newer release
        exists and the operator has not dismissed it, so an offline machine, or
        one already up to date, sees nothing at all.
        """
        from hsync_desktop import updates

        # ``should_check`` is False both when opted out and when not due, and the
        # cached reminder must not outlive the opt-out: ask the preference first.
        if not updates.is_enabled():
            return
        if updates.should_check():
            self._start_update_check(manual=False)
            return
        self._offer_cached_update()

    def _offer_cached_update(self) -> None:
        """Report the release the last check found, without a request.

        The interval caps the *requests*, not the reminder: a launch inside it
        must still tell the operator about the release already discovered,
        otherwise enabling the option appears to do nothing for a day.
        """
        from hsync_desktop import __version__, updates

        cached = updates.cached_latest_version()
        if not cached or updates.is_dismissed(cached):
            return
        if updates.is_newer(__version__, cached):
            self._offer_update(cached, manual=False)

    def _check_for_updates(self) -> None:
        """Help → Check for Updates: probe the newest release off the UI thread."""
        self._start_update_check(manual=True)

    def _start_update_check(self, manual: bool) -> None:
        """Start the release probe; the outcome is rendered by ``_on_update_checked``.

        The HTTP call runs on ``AsyncProbe`` so the window never blocks on the
        network. The QSettings write happens on the UI thread, in
        ``_on_update_checked``: the worker only performs the request.
        """
        from hsync_desktop.engine.async_probe import AsyncProbe, ProbeOutcome
        from hsync_desktop.updates import fetch_latest_version

        if self._update_probe is None:
            self._update_probe = AsyncProbe(self)
            self._update_probe.done.connect(self._on_update_checked)
        self._update_manual = manual

        def job() -> ProbeOutcome:
            latest = fetch_latest_version()
            return ProbeOutcome(
                ok=bool(latest),
                value=latest or "",
                reason="" if latest else "unreachable",
            )

        self._update_probe.start(job)

    @Slot(object)
    def _on_update_checked(self, outcome: object) -> None:
        """Record the probe result and render it for the operator."""
        from hsync_desktop import __version__, updates

        value = str(getattr(outcome, "value", "") or "")
        manual = self._update_manual
        self._update_manual = False
        updates.record_check(value or None, automatic=not manual)
        if not value:
            if manual:
                QMessageBox.warning(
                    self,
                    tr("updates.check_failed_title"),
                    tr("updates.check_failed_msg"),
                )
            return
        if updates.is_newer(__version__, value):
            if not manual and updates.is_dismissed(value):
                return
            self._offer_update(value, manual=manual)
            return
        if manual:
            self._show_up_to_date(__version__)

    def _offer_update(self, latest: str, *, manual: bool) -> None:
        """Offer the newer release: open its download page, never run an artifact.

        The app deliberately does not download or execute the update
        (ADR-0048): Snap refreshes itself, the Windows installer upgrades in
        place and ``.deb``/``.rpm`` belong to the system package manager, so the
        dialog only routes the operator to the upgrade path they already use —
        the artifact for **this** installation when it can be named
        (``release_assets.package_url``), otherwise the release's tag page, which
        lists every asset (the releases index shows only the first ten).
        """
        from hsync_desktop import __version__, release_assets, updates
        from hsync_desktop.docs_links import open_docs_link

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("updates.dialog_title"))
        box.setText(
            tr("updates.available_msg")
            .replace("{latest}", latest)
            .replace("{current}", __version__)
        )
        download = box.addButton(tr("updates.download"), QMessageBox.ButtonRole.AcceptRole)
        later = box.addButton(tr("updates.later"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(later)
        if manual:
            # A manual check is where the operator can turn the automatic one on.
            opt_in = QCheckBox(tr("updates.check_at_startup"), box)
            opt_in.setChecked(updates.is_enabled())
            box.setCheckBox(opt_in)
            box.exec()
            updates.set_enabled(opt_in.isChecked())
        else:
            # The startup check only reminds once per release.
            dismiss = QCheckBox(tr("updates.dont_remind"), box)
            box.setCheckBox(dismiss)
            box.exec()
            if dismiss.isChecked():
                updates.set_dismissed_version(latest)
        if box.clickedButton() is download:
            open_docs_link(release_assets.package_url(latest))

    def _show_up_to_date(self, current: str) -> None:
        """Report that the running build is the newest release."""
        from hsync_desktop import updates

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("updates.dialog_title"))
        box.setText(tr("updates.up_to_date_msg").replace("{current}", current))
        box.addButton(QMessageBox.StandardButton.Ok)
        opt_in = QCheckBox(tr("updates.check_at_startup"), box)
        opt_in.setChecked(updates.is_enabled())
        box.setCheckBox(opt_in)
        box.exec()
        updates.set_enabled(opt_in.isChecked())

    # ── Signal wiring ────────────────────────────────────────────────────

    def _preview_nothing_to_do(
        self, selection: bool, preview_intent: bool, simulation: bool
    ) -> None:
        """Report an empty plan (a peer may not have answered) and end the run."""
        # Skip the dialog entirely. "Nothing to do" is only true when a peer
        # answered: a lone device has nothing to compare yet, and saying
        # "everything is in sync" would claim an answer that never came.
        message = (
            tr("compare.no_devices")
            if not selection and self._sync_state[0] == "no_devices"
            else tr("preview.no_actions")
        )
        self._append_desktop_log("INFO", message)
        if selection:
            # Scoped op with nothing to transfer: report it instead of silence.
            self._finish_selection_sync("already_synced")
            return
        if preview_intent and not simulation:
            # The preview has answered: end the run instead of sending the SYNC
            # that only a Start intent asks for.
            self._stop_preview_run()
            self._report_result(message, success=False)
            return
        if self._is_dry_run_preview and not simulation:
            # Send SYNC to switch from dry-run to real sync. The dry-run phase
            # stays armed: the client may be serving as master when the command
            # is written (its stdin is only read by the slave role), so the next
            # preview it runs in this phase must send it again. The phase ends
            # when the link comes up (_on_status).
            self._engine.sync()
            self._awaiting_preview_for_sync = True
            if not self._dry_run_preview_reported:
                self._dry_run_preview_reported = True
                # Surface the result without needing the log panel.
                self._report_result(message, success=False)
            return
        self._is_dry_run_preview = False
        # Non-scoped: surface the result without needing the log panel.
        self._report_result(message, success=False)

    def _show_preview_summary(self) -> None:
        """Show the plan and apply it when confirmed.

        Two intents reach this dialog. A ``start`` run keeps the confirm-before-
        apply path; a ``preview`` run exists to show the plan, so it applies only
        on "Sync now" and ends on Close. A run nobody is watching never opens the
        dialog: it applies a plan that deletes nothing and otherwise stops and
        asks for confirmation, so it can never block on a modal. *Apply changes
        that delete nothing* extends that rule to an interactive Start, for a
        plan that deletes nothing, once a confirmation has been shown: the first
        plan of an installation is always reviewed.
        """
        # The wait is over: the plan arrived or the comparison ended.
        self._exit_preparing_plan_ui()
        if self._comparison_errored and self._is_dry_run_preview:
            # A failed comparison produced no plan at all (a missing share, an
            # unreachable server…). "Nothing to sync" would claim an answer that
            # never came, and the SYNC that promotes the dry-run would fail the
            # same way: the engine already surfaced the error, so end the run.
            self._stop_preview_run()
            return
        s = self._preview_stats
        selection = self._selection_sync_active
        # Simulation Mode never applies the preview: the client exits after its
        # one-shot dry-run, so no SYNC command is ever sent.
        simulation = is_simulation_mode()
        # The intent only decides a dry-run: a stdin preview of a running session
        # keeps the sync semantics of the run that started it.
        preview_intent = self._is_dry_run_preview and self._preview_intent == "preview"
        # A plan is applied without the dialog when nobody is watching it, or
        # under *Apply changes that delete nothing* when it deletes nothing, once
        # the user has seen a confirmation. An explicit Preview never skips the
        # dialog: showing the plan is its whole purpose.
        quiet = (self._dry_run_unattended and self._is_dry_run_preview) or (
            self._is_dry_run_preview
            and not preview_intent
            and is_auto_apply_enabled()
            and not s.to_delete
            and has_seen_plan_confirmation()
        )

        if not s.has_work():
            self._preview_nothing_to_do(selection, preview_intent, simulation)
            return

        if quiet and not selection and not simulation:
            self._apply_plan_without_dialog(s)
            return

        if selection:
            # The preview process has already exited (or will): keep the scoped
            # op active, but mark the confirmation phase so a process-finished
            # event does not finalize while this modal dialog is open.
            self._selection_sync_phase = "confirm"

        download_bps, upload_bps = get_bandwidth_limits()
        scope = ""
        if selection and self._pending_selection_sync:
            scope = self._preview_path(self._pending_selection_sync[0])
        dlg = PreviewSummaryDialog(
            self._preview_stats,
            parent=self,
            simulation=simulation,
            download_bps=download_bps,
            upload_bps=upload_bps,
            # A scoped run has its own direction; reporting the persisted one
            # would mislabel it (Send now is always upload-only).
            direction=(
                self._pending_selection_sync[1]
                if self._pending_selection_sync
                else get_sync_direction()
            ),
            deletions_kept=get_deletion_policy() != "propagate",
            scope=scope,
            intent="preview" if preview_intent else "start",
            trash_retention_days=trash_retention_days(),
        )
        # The plan is on screen: *Apply changes that delete nothing* may skip the
        # next one. Any confirmation teaches, Preview included.
        mark_plan_confirmation_seen()
        # A comparison that starts while the dialog is open makes the plan on
        # screen stale (its data was reset behind it). Only the plan the dialog
        # was built from may be applied. The app's own periodic refreshes are
        # suppressed for the same reason: they are not the user's decision.
        plan_seq = self._comparison_seq
        self._plan_dialog_open = True
        try:
            answer = dlg.exec()
        finally:
            self._plan_dialog_open = False
        if answer == PreviewSummaryDialog.DialogCode.Accepted:
            if self._comparison_seq != plan_seq:
                message = tr("notif.engine_err_unknown")
                self._append_desktop_log(
                    "ERROR",
                    "Discarding the confirmed plan: another comparison started while "
                    f"its dialog was open ({message}).",
                )
                if selection:
                    self._finish_selection_sync("failed")
                elif self._is_dry_run_preview:
                    self._stop_preview_run()
                    self._report_result(message, success=False)
                else:
                    self._report_result(message, success=False)
                self._is_dry_run_preview = False
                return
            if selection:
                # Scoped Send/Receive: start the confirmed one-shot for real.
                args = self._pending_selection_sync
                if args:
                    self._start_selection_run(*args)
                else:
                    self._finish_selection_sync("failed")
            elif simulation:
                # Preview-only run: report it and let the one-shot process exit.
                self._append_desktop_log("INFO", tr("preview.simulation_no_changes"))
                self._report_result(tr("preview.simulation_no_changes"), success=False)
            else:
                # Send SYNC command — the running process will perform
                # the actual sync without needing a restart.
                self._engine.sync()
                # A "Preview changes" run was started to answer a question, not
                # to leave a daemon running: the plan it just applied ends the
                # run (see ``_on_sync_completed``). An explicit Start keeps the
                # documented continuous behaviour.
                self._preview_run_to_stop = self._preview_intent == "preview"
            self._is_dry_run_preview = False
        else:
            if selection:
                self._finish_selection_sync("cancelled")
            elif self._is_dry_run_preview:
                # Close/Cancel: the plan is not applied and the run ends.
                self._stop_preview_run()
            # If stdin preview, just close dialog - process keeps running
            self._is_dry_run_preview = False

    def _stop_preview_run(self) -> None:
        """End a dry-run whose plan was not applied: nothing is changed."""
        self._engine.stop_and_wait()
        self._is_dry_run_preview = False
        self._reset_ui_stopped()

    def _apply_plan_without_dialog(self, stats: PreviewStats) -> None:
        """Apply a plan that was not confirmed in the dialog.

        Deletions are the one thing a run must not decide alone: the
        settings-level gate already refused the destructive configurations, so a
        plan that still deletes files was introduced by this very plan and waits
        for the user to review it. The caller routes a deletable plan here only
        for an unattended run.
        """
        if stats.to_delete:
            self._stop_preview_run()
            self._report_plan_needs_confirmation()
            return
        message = tr("preview_summary.summary_changes").format(count=stats.action_count)
        self._append_desktop_log("INFO", message)
        # Reported through the toast *and* the OS while the window is in the
        # background: an unattended apply must never be silent.
        self._report_result(message, success=False)
        # Same session, same SYNC as a confirmed plan: no restart, no recount.
        self._engine.sync()
        self._is_dry_run_preview = False

    def _show_trash_dialog(self) -> None:
        """Open the trash of the active folder (ADR-0056).

        The store belongs to the client, so the dialog reads it through
        ``hsync trash list`` and acts through ``restore``/``empty``. Neither takes
        the folder lock, so the view opens while a sync runs; a restore is then a
        plain local write the next cycle propagates.
        """
        folder = str(self._local_path or "").strip()
        if not folder:
            QMessageBox.warning(dialog_parent(self), tr("notif.error"), tr("trash.list_failed"))
            return
        binary = self._engine.binary_path or find_hsync_binary() or ""
        if not binary:
            QMessageBox.warning(dialog_parent(self), tr("notif.error"), tr("trash.list_failed"))
            return
        direction = get_sync_direction()
        dialog = TrashDialog(
            dialog_parent(self),
            load=lambda: list_trash(binary, folder),
            restore=lambda path: restore_from_trash(binary, folder, path, direction=direction),
            restore_all=lambda: restore_all_from_trash(binary, folder, direction=direction),
            empty=lambda: empty_trash(binary, folder),
        )
        dialog.exec()

    def _refresh_trash_menu_label(self) -> None:
        """Refresh the "Sync → Trash…" count when the Sync menu opens.

        The listing is a ``hsync trash list`` subprocess, so it runs off the UI
        thread (``AsyncCall``): the menu opens immediately and the count lands a
        moment later. Without an active folder or binary the plain label stays.
        """
        folder = str(self._local_path or "").strip()
        binary = self._engine.binary_path or find_hsync_binary() or ""
        if not folder or not binary:
            self._act_trash.setText(tr("menu.sync.trash"))
            return

        from hsync_desktop.engine.async_probe import AsyncCall

        if self._trash_call is None:
            self._trash_call = AsyncCall(self)
            self._trash_call.done.connect(self._on_trash_count)
        self._trash_call.start(lambda: list_trash(binary, folder, timeout=5.0))

    @Slot(object)
    def _on_trash_count(self, result: object) -> None:
        """Label the Trash… item with its count, or keep the plain label."""
        if isinstance(result, TrashListResult) and result.ok and result.entries:
            self._act_trash.setText(tr("menu.sync.trash_count").format(count=len(result.entries)))
        else:
            self._act_trash.setText(tr("menu.sync.trash"))

    def _show_bandwidth_dialog(self) -> None:
        """Show the bandwidth settings dialog."""
        # Check if sync is active
        sync_active = self._engine.is_running

        # Show bandwidth dialog
        dlg = BandwidthDialog(self, sync_active=sync_active)
        if dlg.exec() == BandwidthDialog.DialogCode.Accepted:
            upload_mbps, download_mbps = dlg.get_bandwidth_values()

            # Convert MB/s to bytes/s
            upload_bps = mbps_to_bps(upload_mbps)
            download_bps = mbps_to_bps(download_mbps)

            # Format human-readable values for log
            upload_display = f"{upload_mbps}" if upload_mbps else "∞"
            download_display = f"{download_mbps}" if download_mbps else "∞"

            # If sync is running, send the new limits via stdin command
            if self._engine.is_running:
                self._engine.set_bandwidth(upload_bps, download_bps)
                self._append_desktop_log(
                    "INFO",
                    tr("bandwidth.applied").format(
                        upload=upload_display, download=download_display
                    ),
                )
            else:
                # If sync is not running, just save settings for next start
                self._append_desktop_log(
                    "INFO",
                    tr("bandwidth.saved").format(upload=upload_display, download=download_display),
                )
