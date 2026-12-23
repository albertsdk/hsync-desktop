# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Main window for HSYNC Desktop.

Contains:
- Action bar: Start/Stop, Sync, Preview, path selector, Settings
- File panel: real-time file transfer table with detail panel
- Log viewer: real-time scrolling log output
- Bottom bar: status indicator, peers, transfer stats (right-aligned)

UI is loaded from ui/main_window.ui (Qt Designer).
"""

from __future__ import annotations

from contextlib import suppress

from PySide6.QtCore import QSettings, QTimer, Slot
from PySide6.QtGui import (
    QGuiApplication,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
)

from hsync_desktop.engine import (
    HsyncEngine,
)
from hsync_desktop.group_roster import GroupRosterView
from hsync_desktop.main_window.actions import ActionsMixin
from hsync_desktop.main_window.events import EventsMixin
from hsync_desktop.main_window.lifecycle import LifecycleMixin
from hsync_desktop.main_window.shares import SharesMixin
from hsync_desktop.main_window.start import StartMixin
from hsync_desktop.main_window.temporary_share import TemporaryShareMixin
from hsync_desktop.main_window.trust import TrustMixin
from hsync_desktop.main_window.ui import UiBuildMixin
from hsync_desktop.notifications import NotificationManager
from hsync_desktop.platform_ui import uses_desktop_portal
from hsync_desktop.portal_appearance import AppearanceWatcher
from hsync_desktop.preferences import PreferencesDialog
from hsync_desktop.preview_summary_dialog import PreviewStats
from hsync_desktop.problems import ProblemRegistry
from hsync_desktop.settings import (
    SETTINGS_APP,
    SETTINGS_ORG,
    are_notifications_enabled,
    get_enabled_notification_categories,
    get_saved_theme,
    get_theme_setting,
    is_auto_sync_enabled,
)
from hsync_desktop.shares import ShareStore
from hsync_desktop.shares.dialog import SharesDialog
from hsync_desktop.sync_stamp import SyncStamp
from hsync_desktop.system_tray import SystemTray
from hsync_desktop.themes import (
    THEME_SYSTEM,
    apply_theme,
    reset_system_accent,
)
from hsync_desktop.wizard import SetupWizard


class MainWindow(
    UiBuildMixin,
    ActionsMixin,
    TemporaryShareMixin,
    EventsMixin,
    TrustMixin,
    SharesMixin,
    StartMixin,
    LifecycleMixin,
    QMainWindow,
):
    """Primary application window."""

    def __init__(self, engine: HsyncEngine, tray: SystemTray | None = None) -> None:
        super().__init__()

        # Cache for findChild results to avoid repeated lookups.

        self._engine = engine
        self._tray = tray
        # Built by ``main()`` once the tray exists and handed over through
        # ``attach_notifier``: a notifier created here would be replaced later,
        # leaving every connection made against it pointing at nothing.
        self._notifier: NotificationManager | None = None
        # The notifier the cycle feed is connected to, so a later
        # ``attach_notifier`` replaces the connection instead of stacking one.
        self._cycle_notifier: NotificationManager | None = None
        self._user_stopped = False  # track if stop was user-initiated
        # Connection badge next to the endpoint: the client's stable transport
        # code on a connection error, a transient override (``no_peers``), and
        # the derived state/reason rendered on the icon.
        self._conn_reason_code = ""
        self._conn_reason_override = ""
        self._conn_state = "stopped"
        self._conn_reason = ""
        # True while an alert/error badge replaces the endpoint mode icon.
        self._conn_badge_replaces_icon = False
        # Last engine link status (``connected``/``waiting``/…) and the endpoint's
        # own tooltip, restored when the badge is healthy.
        self._link_status = ""
        self._shown_status = ""
        self._remote_base_tip = ""
        # Discovery plan the client reported (``rendezvous_changed``): the badge
        # tooltip names the active channel, which is the first thing to check when
        # a device is not found.
        self._discovery_plan = ""
        self._discovery_servers = ""
        # Group size at the last "a device joined" notification: routine
        # connect/disconnect churn must not re-announce the same device.
        self._notified_peers_total = 1
        # True from the user clicking Stop until the engine reports it finished:
        # the window shows "Stopping…" and keeps Start/Stop disabled while set.
        self._stop_requested = False
        # Per-(scope, identity) last-prompted fingerprint for the trust dialogs:
        # the client retries continuously, so a repeated refusal for the same
        # fingerprint must not reopen a dialog the user already dismissed. Reset
        # on start/stop so a new session prompts again.
        self._trust_prompted: dict[tuple[str, str], str] = {}
        # Rendezvous/server fingerprint pre-flight (ADR-0035/0036): unknown hosts
        # are probed off the UI thread before the client starts.
        self._init_trust_preflight()
        # Release update check (ADR-0048): the probe is created on first use and
        # ``manual`` records whether the in-flight result answers a Help-menu
        # click or the opt-in startup check (the two render differently).
        self._update_probe = None
        self._update_manual = False
        # A launch into the tray (``--minimized``) defers the opt-in check to
        # the first time the window is shown (``showEvent``).
        self._startup_update_check_pending = False
        # "Sync → Trash…" count: the listing runs off the UI thread when the Sync
        # menu opens, so the call object is created on first use.
        self._trash_call = None

        # Preview statistics tracking
        self._preview_stats = PreviewStats()
        # Per-device backlog of the last serving pass (cid -> (here, there, held)).
        self._device_stats: dict[str, tuple[int, int, int]] = {}
        # Last "waiting for the inventory" counts of a serving pass.
        self._pending_inventory: tuple[int, int] | None = None
        # Authoritative roster keyed by CID, the local observer's sidebar CID and
        # the previous roster's membership (to detect a staleness-triggering
        # change). See EventsMixin._on_group_presence.
        self._group_devices: dict[str, dict] = {}
        self._group_roster: GroupRosterView | None = None
        self._self_cid = ""
        self._roster_fingerprint: frozenset[str] | None = None
        # The serving stint (authority CID/instance) and membership generation the
        # last roster described; a new stint retires the last verified group view.
        self._presence_authority_cid = ""
        self._presence_authority_instance = ""
        self._presence_generation = 0
        self._awaiting_preview_for_sync = False  # True when waiting for preview before sync
        self._plan_in_flight = False  # True while an applied cycle lists its queue
        self._plan_id: str | None = None  # identity of that applied-cycle queue
        self._pending_sync_path: str = ""  # Path saved for actual sync after preview
        self._is_dry_run_preview = False  # True when running in dry-run mode for initial preview
        # Which action started that dry-run: "start" (confirm, then apply) or
        # "preview" (show the plan, apply only on "Sync now"). See
        # StartMixin._begin_start and ActionsMixin._show_preview_summary.
        self._preview_intent = "start"
        # True between an accepted "Preview changes" plan and its cycle: the
        # run exists only to apply that plan, so it stops as soon as the cycle
        # completes instead of staying up as a daemon nobody asked for.
        self._preview_run_to_stop = False
        self._deferred_link_status: str | None = None
        self._deferred_peers: tuple[int, int] | None = None
        # Whether nobody is watching the dry-run in flight. A per-dry-run value,
        # not the run's origin: an auth retry after a credential prompt is
        # watched again, so its plan must be confirmed (see
        # MainWindow._retry_after_auth_fix).
        self._dry_run_unattended = False
        # True between a dry-run start and its plan: the progress toast and the
        # log marker make that wait visible (StartMixin._enter_preparing_plan_ui).
        self._preparing_plan = False
        # The "nothing to sync" result of that phase is reported once, even when
        # the SYNC has to be retried (see _show_preview_summary).
        self._dry_run_preview_reported = False
        # A comparison (preview or serving pass) is in flight: the manual check
        # stays disabled until its end marker clears it, so a click can never
        # queue a second full re-hash behind the running one.
        self._comparison_in_flight = False
        # Which marker pair opened the comparison (``preview`` or ``pass``); the
        # end marker must match it. Rows are additionally attributed by their
        # own comparison_id/plan_id.
        self._comparison_kind: str | None = None
        # Bumped by every comparison start: a modal plan is applied only if no
        # other comparison began while it was open.
        self._comparison_seq = 0
        # True while the plan dialog runs its nested event loop: automatic
        # previews are suppressed so they cannot invalidate the plan on screen.
        self._plan_dialog_open = False
        # The engine reported an error while that comparison ran: a failed preview
        # still emits its end marker, so only a clean one may claim a last check.
        self._comparison_errored = False
        self._pending_verdicts: dict[str, tuple[str, int, int, int, int]] = {}
        # Paths a terminal event settled while the current comparison ran: its
        # stale plan must not downgrade them (see EventsMixin._flush_verdicts).
        self._settled_during_comparison: set[str] = set()
        # The engine reported a connection failure: the link is down until the
        # client says otherwise (see UiBuildMixin._on_engine_error).
        self._link_down = False
        # A live link that goes silent is only *suspected* to be lost until this
        # one-shot window expires (see EventsMixin._start_link_loss_confirm).
        self._link_loss_pending = False
        self._link_loss_timer = QTimer(self)
        self._link_loss_timer.setSingleShot(True)
        self._link_loss_timer.timeout.connect(self._on_link_loss_confirmed)
        # When the last sync ran and whether it worked, plus the last comparison
        # that answered (see ``hsync_desktop/sync_stamp.py``): one value for the
        # status bar, the details card and the tray tooltip.
        self._sync_stamp = SyncStamp()
        # Devices in the group, self included (0 until the client reports it): a
        # lone device has nothing to compare, and the summary says so.
        self._peers_total = 0
        self._peers_connected = 0
        # Simulation Mode: read from settings and reflected in badge/title/tray.
        self._simulation_mode = False
        # Theme the log panel's colors are rendered with (updated on a theme change).
        self._log_theme = get_saved_theme()
        # Send/Receive sync pending confirmation: (subdir, direction) or None.
        self._pending_selection_sync: tuple[str, str] | None = None
        # Folder/row to restore after the scoped op reloads the file panel.
        self._selection_sync_view: tuple[str, str | None] | None = None
        # Scoped Send/Receive state: a user-invoked one-shot is in flight.
        self._selection_sync_active = False  # True while a scoped op runs
        self._selection_sync_phase = ""  # "preview" | "confirm" | "run"
        # The problems that currently hold: failed transfers (by path) and the
        # conditions a subsystem reported (by source). The status-bar badge
        # renders them and each one clears when its condition heals — a
        # notification is a moment, a problem is a state.
        self._problems = ProblemRegistry(self)
        # Whether the cycle in flight paused deletions: the guard problem clears
        # on the first cycle that completes without pausing.
        self._guard_paused_this_cycle = False
        # How many files the last outgoing guard pause refused, so the
        # confirmation the user is offered names what it would delete.
        self._guard_pause_deletes = 0
        self._ever_connected = False  # engine reached "connected" this process
        # A lost connection is notified once per loss: the latch re-arms on the
        # next "connected" so the drop cannot raise the toast twice (a "waiting"
        # followed by the terminal "disconnected").
        self._link_lost_notified = False
        self._p2p_enabled = False  # p2p mode for the current engine run
        self._initial_reconcile_done = False  # post-initial-sync catch-up ran
        # A catch-up requested but not yet answered: the one-shot is credited
        # only when its preview comes back (see EventsMixin._on_preview_ended).
        self._pending_initial_reconcile = False
        self._last_scan_preview_at = 0.0  # cooldown for scan-triggered previews
        self._table_width_fitted = False  # one-shot startup fit for saved columns
        # p2p role: unknown until the first role event; the text is shown only
        # once connected (see MainWindow._apply_role_visibility).
        self._role_known = False
        self._is_master: bool | None = None
        self._connected = False
        self._last_engine_error: str = ""
        # ^ Last error the engine reported this run. Also the "already reported"
        #   marker for a fatal exit after start (see ``_on_fatal_exit``).
        self._auth_prompt_active = False  # True while the auth re-prompt dialog is open
        # True only while ``HsyncEngine.start`` runs, so a launch failure is
        # reported once (by ``_start_engine``) and not also by the error slot.
        self._engine_starting = False
        # Startup-failure reporting: an automatic (saved-folder / OS autostart)
        # start must not raise an invisible modal while the app sits in the tray.
        self._start_is_automatic = False
        # Set by ``_on_auto_start`` for the queued start: ``_on_start`` defers the
        # run by half a second, so the origin has to survive that delay.
        self._pending_start_automatic = False
        self._startup_failure_surfaced = False
        self._startup_error_message = ""
        self._startup_failure_tail = ""

        # The two modeless configuration windows, if open (menu/tray re-clicks
        # raise them instead).
        self._preferences_dialog: PreferencesDialog | None = None
        self._shares_dialog: SharesDialog | None = None
        # Open setup wizard, if any (menu/tray re-clicks raise it instead).
        self._setup_wizard: SetupWizard | None = None

        # Named shares: the store keeps every saved share and writes the active
        # one into the flat keys. Configured flat keys always have a share.
        self._share_store = ShareStore(QSettings(SETTINGS_ORG, SETTINGS_APP))
        self._share_store.ensure_first_share()

        self._load_ui()
        self._connect_signals()
        self._file_panel.table.model().rowsInserted.connect(self._schedule_table_fit)

        # Restore window geometry
        s = QSettings(SETTINGS_ORG, SETTINGS_APP)
        geo = s.value("window/geometry")
        if geo:
            self.restoreGeometry(geo)
        QTimer.singleShot(0, self._schedule_table_fit)

        # Schedule auto-sync check after event loop starts
        if is_auto_sync_enabled():
            QTimer.singleShot(0, self._check_auto_sync)

    def showEvent(self, event: QShowEvent) -> None:
        """Fit the table columns once the window geometry is live."""
        super().showEvent(event)
        QTimer.singleShot(0, self._schedule_table_fit)
        # A tray start defers the opt-in release check until the window is first
        # revealed (ADR-0048), so the reminder never fires over a background
        # launch. Queued, so the modal lands after the window is painted.
        if self._startup_update_check_pending:
            self._startup_update_check_pending = False
            QTimer.singleShot(0, self.maybe_check_updates_on_startup)

    def _schedule_table_fit(self, *_args) -> None:
        """Schedule the one-shot table-width fit after rows are laid out."""
        if not self._table_width_fitted:
            QTimer.singleShot(0, self._fit_table_width)

    def _fit_table_width(self) -> None:
        """Grow the window once so the file table stays readable.

        The table keeps the user's column widths, but a narrow saved window (or
        the default one from ``ui/main_window.ui``) cannot hold the Name column
        and the fixed-width sections together, so the table starts truncated
        behind a horizontal scrollbar. The window is therefore sized from the
        columns' own requirement (``FileTransferTable.required_viewport_width``)
        and clamped to the screen; the fit runs once and never fights a later
        manual resize.
        """
        if self._table_width_fitted or self.isMaximized():
            return
        table = self._file_panel.table
        # Nothing to measure until the share is on screen with a live layout;
        # stay retryable (the show and rowsInserted hooks re-schedule the fit).
        if table.model().rowCount() == 0 or table.viewport().width() <= 0:
            return
        if not self.isVisible():
            return
        deficit = table.required_viewport_width() - table.viewport().width()
        if deficit <= 0:
            self._table_width_fitted = True
            return
        screen = self.screen().availableGeometry() if self.screen() is not None else None
        target = self.width() + deficit
        if screen is not None:
            target = min(target, screen.width())
        if target > self.width():
            self.resize(target, self.height())
        self._table_width_fitted = True

    # ── Notifications ─────────────────────────────────────────────────────

    def attach_notifier(self, notifier: NotificationManager) -> None:
        """Adopt the app's notifier and feed it the engine's cycles.

        The one wiring point. The notifier needs the tray, which exists only
        after the window is built, and the cycle feed is what turns the engine's
        per-cycle counters into a single summary per burst instead of one toast
        per file (see ``hsync_desktop/notifications.py::NotificationManager.flush``).
        """
        previous = self._cycle_notifier
        if previous is not None:
            with suppress(RuntimeError, TypeError):
                self._engine.sync_completed.disconnect(previous.cycle_finished)
        self._notifier = notifier
        notifier.enabled = are_notifications_enabled()
        notifier.categories = get_enabled_notification_categories()
        self._engine.sync_completed.connect(notifier.cycle_finished)
        self._cycle_notifier = notifier

    # ── UI loading from .ui file ─────────────────────────────────────────

    def _connect_signals(self) -> None:
        # Button signals
        self._btn_start.clicked.connect(self._on_start)
        self._btn_stop.clicked.connect(self._on_stop)
        self._btn_preview_changes.clicked.connect(self._on_preview_changes)

        # Engine signals
        e = self._engine
        e.log_received.connect(self._append_log)
        # The exact argv the engine is about to run, redacted; recorded at DEBUG
        # so the normal panel stays clean (Help → Engine command… is the UI).
        e.command_prepared.connect(self._on_engine_command_prepared)
        # A malformed engine event is a desktop-level diagnostic, not a client
        # log line: the window renders it in the shared grammar.
        e.event_error.connect(self._on_engine_event_error)
        e.status_changed.connect(self._on_status)
        e.activity_changed.connect(self._on_activity)
        e.peers_changed.connect(self._on_peers)
        e.group_presence.connect(self._on_group_presence)
        e.master_changed.connect(self._on_master)
        e.bucket_detected.connect(self._on_bucket_detected)
        e.group_detected.connect(self._on_group_detected)
        e.file_transferred.connect(self._on_file_transferred)
        e.transfer_failed.connect(self._on_transfer_failed)
        e.transfer_deferred.connect(self._on_transfer_deferred)
        e.sync_paused.connect(self._on_sync_paused)
        e.security_rejected.connect(self._on_security_rejected)
        e.file_progress.connect(self._on_file_progress)
        e.file_renamed.connect(self._on_file_renamed)
        e.directory_created.connect(self._on_directory_created)
        e.directory_status.connect(self._on_directory_status)
        # A completed cycle finishes a scoped Send/Receive with its counts.
        e.sync_completed.connect(self._on_sync_completed)
        e.folder_size_changed.connect(self._on_folder_size)
        self._file_panel.share_size_changed.connect(self._on_share_size_changed)
        self._file_panel.scan_found_new_files.connect(self._on_files_added_on_disk)
        self._file_panel.import_finished.connect(self._on_import_finished)
        self._file_panel.setup_requested.connect(self._open_setup_wizard)
        # Engine errors are always mirrored into the log panel; a start failure
        # additionally raises a modal dialog (see `_start_engine`). The handler
        # also owns the outcome of a scoped Send/Receive failure.
        e.error_occurred.connect(self._on_engine_error)
        # Non-fatal engine warnings (degraded watcher, unreachable rendezvous):
        # surfaced in-app and, when unfocused, as a system notification.
        e.warning_occurred.connect(self._on_engine_warning)
        e.warning_cleared.connect(self._on_engine_warning_cleared)
        e.path_not_found.connect(self._on_path_not_found)
        e.auth_error_occurred.connect(self._on_auth_error)
        e.auth_required_occurred.connect(self._on_auth_error)
        e.master_conflict.connect(self._on_master_conflict)
        e.no_master_warning.connect(self._on_no_master_warning)
        e.no_peers_warning.connect(self._on_no_peers)
        # The discovery plan the run is using (local network, search server, or
        # both): shown in the connection tooltip.
        e.rendezvous_changed.connect(self._on_rendezvous_changed)
        e.duplicate_identity.connect(self._on_duplicate_identity)
        e.conflict_resolved.connect(self._on_conflict_resolved)
        e.pairing_needed.connect(self._on_pairing_needed)
        e.fingerprint_changed.connect(self._on_fingerprint_changed)
        e.process_finished.connect(self._on_process_finished)
        # The child never reported "finished" after the kill escalation: the
        # engine declared the run stopped, so leave "Stopping…" with a warning.
        e.stop_timeout.connect(self._on_stop_timeout)
        # The engine died before readiness (exit-time safety net); the structured
        # startup error path arrives through ``error_occurred``.
        e.startup_failed.connect(self._on_startup_failed)
        # A fatal exit *after* readiness has no startup safety net: report it
        # instead of leaving the reason in the log only.
        e.fatal_exit.connect(self._on_fatal_exit)
        # Preview signals
        e.preview_started.connect(self._on_preview_started)
        e.preview_ended.connect(self._on_preview_ended)
        e.status_pass_started.connect(self._on_status_pass_started)
        e.status_pass_ended.connect(self._on_status_pass_ended)
        e.sync_plan_started.connect(self._on_sync_plan_started)
        e.sync_plan_ended.connect(self._on_sync_plan_ended)
        e.device_status.connect(self._on_device_status)
        e.preview_skipped.connect(self._on_preview_skipped)
        e.preview_warning.connect(self._on_preview_warning)
        e.file_status.connect(self._on_file_status)
        e.file_rename_status.connect(self._on_file_rename_status)

        # File panel selection signals for menu state. The selection-driven
        # signal carries every selected row, so the File menu can decide per
        # action; ``row_deselected`` keeps the single-row deselect path working.
        self._file_panel._table.selected_rows_changed.connect(self._on_file_selection_changed)
        self._file_panel._table.row_deselected.connect(lambda: self._set_file_menu_enabled(False))
        self._file_panel._table.send_selection_requested.connect(
            lambda filepath: self._sync_selection(filepath, "upload-only")
        )
        self._file_panel._table.receive_selection_requested.connect(
            lambda filepath: self._sync_selection(filepath, "download-only")
        )
        # A trash done with no run active applies on the next cycle: report when,
        # so the rows do not just vanish while nothing is running.
        self._file_panel._table.trash_queued.connect(self._on_trash_queued)

        # Tray signals are connected in main.py after _tray is set

        # Follow the desktop colour scheme when the theme is "System default".
        QGuiApplication.styleHints().colorSchemeChanged.connect(
            self._on_system_color_scheme_changed
        )
        # Linux runs a platform theme that never reports the scheme, nor the
        # accent: the desktop portal announces both instead.
        if uses_desktop_portal():
            self._appearance_watcher = AppearanceWatcher(parent=self)
            self._appearance_watcher.changed.connect(self._on_desktop_appearance_changed)

    # ── Slots ────────────────────────────────────────────────────────────

    @Slot()
    def _on_system_color_scheme_changed(self) -> None:
        """Re-apply the theme when the desktop scheme changes (system default)."""
        if get_theme_setting() != THEME_SYSTEM:
            return
        self._reapply_theme()

    @Slot()
    def _on_desktop_appearance_changed(self) -> None:
        """The desktop portal reported a new scheme or accent (Linux).

        The accent colours the light and dark themes as well, so the theme is
        re-applied whatever the setting; a fixed light/dark keeps its scheme.
        """
        reset_system_accent()
        self._reapply_theme()

    def _reapply_theme(self) -> None:
        """Apply the theme setting again and recolour what does not follow it."""
        app = QApplication.instance()
        if app:
            theme = apply_theme(app, get_theme_setting())  # type: ignore[arg-type]
            self._refresh_icons_for_theme()
            if theme != self._log_theme:
                self._log_theme = theme
                self._rerender_log()
