# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Temporary-share lifecycle for the main window.

One state machine owns the session: create/join, engine start with an isolated
profile, the banner, the invite, the countdown, completion prompting and the
typed end. While a session is active the ordinary run controls are locked, so
the session ends through its own End action and not by a stray Start/Stop.

Consumers: ``hsync_desktop.main_window.window.MainWindow`` (base class).
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, cast

from hsync_common.constants import RDV_DEFAULT_PORT
from hsync_common.endpoint import parse_endpoint_list
from hsync_common.protocol.events import applied_total
from PySide6.QtCore import QObject, QTimer, Slot
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QWidget,
)

from hsync_desktop.engine import (
    REASON_UNREACHABLE,
    HsyncEngine,
    ProbeOutcome,
    fetch_rendezvous_fingerprint,
    rendezvous_probe_outcome,
    show_device,
)
from hsync_desktop.file_panel import FilePanel
from hsync_desktop.i18n import register_language_callback, tr, trf
from hsync_desktop.icons import HEADER_ICON_PX, icon
from hsync_desktop.main_window._state import MainWindowState
from hsync_desktop.temporary_share import wizard as temporary_wizard
from hsync_desktop.temporary_share.args import (
    build_launch_profile,
    build_temporary_share_args,
)
from hsync_desktop.temporary_share.banner import TemporaryShareBanner
from hsync_desktop.temporary_share.capabilities import probe_temporary_capabilities
from hsync_desktop.temporary_share.dialog import EndShareDialog, InviteDialog
from hsync_desktop.temporary_share.invite import InviteError, encode_invite
from hsync_desktop.temporary_share.model import (
    TemporarySharePlan,
    TemporaryShareSession,
    creator_direction_label,
)
from hsync_desktop.temporary_share.session import (
    SESSIONS_DIRNAME,
    SessionError,
    UnsafeCleanup,
    adopt_recovered_session,
    cleanup_orphan,
    cleanup_session,
    create_file_session,
    create_receive_session,
    create_session_in_place,
    discover_orphans,
    has_user_content,
    import_staging_dir,
    start_folder_sweep,
    update_marker_phase,
)
from hsync_desktop.temporary_share.wizard import (
    CreateTemporaryShareWizard,
    JoinTemporaryShareWizard,
)
from hsync_desktop.widgets.blocking import run_in_worker
from hsync_desktop.widgets.dialogs import (
    MessageButton,
    build_confirm_box,
    build_message_box,
    dialog_parent,
)
from hsync_desktop.widgets.open_path import open_local_path
from hsync_desktop.widgets.rendezvous_suggestions import RendezvousSuggestions

__all__ = ["TemporaryShareMixin"]

# A short quiet period after the evidence settles; new activity invalidates the
# queued prompt instead of letting it fire on a stale pass.
COMPLETION_QUIET_MS = 1500


def _reach_text(key: str, endpoints: tuple[str, ...]) -> str:
    """Render a reach string, filling ``{endpoints}`` only when the session has some."""
    return trf(key, endpoints=", ".join(endpoints)) if endpoints else tr(key)


def _connected_remote_cids(devices: dict[str, dict], self_cid: str) -> set[str]:
    """CIDs of the other devices that are connected and have published their inventory."""
    return {
        cid
        for cid, device in devices.items()
        if cid != self_cid
        and device.get("connection") == "connected"
        and str(device.get("inventory") or "") == "published"
    }


class TemporaryShareMixin(MainWindowState):
    """Session state, banner and end/cleanup flow for the main window."""

    _temporary_session: TemporaryShareSession | None
    _temporary_banner: TemporaryShareBanner
    _temporary_ready: bool
    _temporary_invite_dialog: InviteDialog | None
    _temporary_state: str
    _temporary_expecting_stop: bool
    _temporary_invite_auto_opened: bool
    _temporary_prompted_cids: set[str]
    _temporary_stop_uncertain: bool
    _temporary_pass_complete: bool
    _temporary_invite_text: str | None
    _temporary_previous_title: str
    _temporary_menu_was_visible: bool
    _log_pane: Any
    _path_icon_label: Any
    _temporary_prompt_queued: bool
    _temporary_activity_generation: int
    _temporary_prompt_generation: int
    _path_label: Any
    _remote_label: Any
    _remote_icon: Any
    # Provided by ``UiBuildMixin``; declared as a callable (never as a method body)
    # so the typing hint cannot shadow the implementation in the MRO.
    _endpoint_icon_name: Callable[[], str]
    _remote_base_tip: str
    _sync_dir_icon: Any
    _temporary_last_counters: dict
    _serving_sync_state: Callable[[], tuple[str, int, int, int]]
    # The selected-files snapshot is being copied.
    _temporary_copying: bool
    _temporary_capability_ok: bool
    _temporary_progress_shown: bool
    _info_banner: Any
    _info_banner_kind: str | None
    _hide_info_banner: Callable[[], None]
    _update_path_display: Callable[[], None]
    _apply_sync_direction_indicator: Callable[[str], None]
    _apply_log_visibility: Callable[[], None]
    _tray: Any
    _engine: HsyncEngine
    _menu_file: QMenu
    _menu_sync: QMenu
    _file_panel: FilePanel
    _btn_start: QPushButton
    _btn_stop: QPushButton
    _btn_preview_changes: QPushButton
    _act_start: Any
    _act_stop: Any
    _act_preview_changes: Any
    _act_file_send: Any
    _act_file_receive: Any
    _act_file_trash: Any
    _act_trash: Any
    _act_shares: Any
    _shares_button: Any
    _set_path: Callable[[str], None]
    _p2p_enabled: bool
    _reset_ui_stopped: Callable[[], None]
    _update_menu_state: Callable[[], None]
    _append_desktop_log: Callable[[str, str], None]
    _show_info_banner: Callable[..., None]
    _prepare_engine_run: Callable[..., None]
    _start_engine: Callable[..., bool]
    _enter_running_ui: Callable[[], None]

    def _init_temporary_share(self) -> None:
        """Create the banner, timers and signal wiring (called once)."""
        self._temporary_session = None
        self._temporary_ready = False
        self._temporary_invite_dialog = None
        self._temporary_state = "idle"
        self._temporary_expecting_stop = False
        self._temporary_invite_auto_opened = False
        self._temporary_prompted_cids = set()
        self._temporary_stop_uncertain = False
        self._temporary_pass_complete = False
        self._temporary_invite_text = None
        self._temporary_previous_title = ""
        self._temporary_menu_was_visible = True
        self._temporary_prompt_queued = False
        self._temporary_activity_generation = 0
        self._temporary_prompt_generation = 0
        self._temporary_last_counters = {}
        self._temporary_copying = False
        self._temporary_capability_ok = False
        self._temporary_progress_shown = False

        widget = cast(QMainWindow, self)
        self._temporary_banner = TemporaryShareBanner(widget.centralWidget())
        central = widget.centralWidget()
        root = cast(QBoxLayout, central.layout()) if central is not None else None
        if root is not None:
            # Below the action bar, above the file/log splitter.
            root.insertWidget(min(root.count(), 1), self._temporary_banner)
        self._temporary_banner.hide()
        self._temporary_banner.invite_requested.connect(self._on_temporary_invite)
        self._temporary_banner.open_folder_requested.connect(self._on_temporary_open_folder)
        self._temporary_banner.end_requested.connect(self._on_temporary_end)

        self._engine.temporary_host_ready.connect(self._on_temporary_host_ready)
        self._engine.sync_completed.connect(self._on_temporary_sync_completed)
        self._engine.peers_changed.connect(self._on_temporary_peers)
        self._engine.file_transferred.connect(self._on_temporary_activity)
        self._engine.process_finished.connect(self._on_temporary_process_finished)
        self._engine.auth_error_occurred.connect(self._on_temporary_auth_blocked)
        self._engine.fingerprint_changed.connect(self._on_temporary_trust_blocked)
        self._engine.stop_timeout.connect(self._on_temporary_stop_timeout)
        self._engine.client_ready.connect(self._on_temporary_client_ready)
        self._engine.status_pass_started.connect(self._on_temporary_pass_started)
        self._engine.status_pass_ended.connect(self._on_temporary_pass_ended)
        register_language_callback(self._retranslate_temporary)
        QTimer.singleShot(0, self._offer_temporary_recovery)
        QTimer.singleShot(0, self._refresh_temporary_capability)
        QTimer.singleShot(0, lambda: start_folder_sweep(cast(QObject, self)))

    def _offer_temporary_recovery(self) -> None:
        """Offer cleanup of a share a previous run left behind (never automatic).

        Discovery only reads: the user chooses Delete (safe roots only) or Keep.
        A marker whose roots no longer match is left untouched for inspection.
        """
        try:
            orphans = discover_orphans()
        except OSError:
            return
        if not orphans:
            return
        folder = str(orphans[0].folder)
        can_continue = any(orphan.continuable for orphan in orphans)
        specs = [
            MessageButton(tr("temporary.recovery.cleanup"), QMessageBox.ButtonRole.DestructiveRole),
            MessageButton(tr("temporary.recovery.keep"), QMessageBox.ButtonRole.RejectRole),
        ]
        if can_continue:
            specs.insert(
                0,
                MessageButton(tr("temporary.recovery.continue"), QMessageBox.ButtonRole.AcceptRole),
            )
        box, added = build_message_box(
            cast(QWidget, self),
            title=tr("temporary.recovery.title"),
            text=trf("temporary.recovery.text", folder=folder),
            buttons=specs,
            default_index=len(specs) - 1,
        )
        delete = added[-2]
        continue_button = added[0] if can_continue else None
        box.exec()
        if continue_button is not None and box.clickedButton() is continue_button:
            candidate = next(orphan for orphan in orphans if orphan.continuable)
            self._continue_recovered_share(candidate)
            return
        if box.clickedButton() is not delete:
            return
        for orphan in orphans:
            try:
                run_in_worker(
                    cast(QWidget, self),
                    partial(cleanup_orphan, orphan),
                    label=tr("temporary.recovery.title"),
                )
            except OSError as exc:
                self._append_desktop_log("WARNING", f"Temporary cleanup failed: {exc}")

    # ── Menu ─────────────────────────────────────────────────────────────

    def _create_temporary_share_menu(self) -> None:
        """Add the create/join workflow as a Sync submenu (before Trash).

        Ending a session is not in the menu: the menu bar is hidden for the
        whole session, so the banner's End button (and Stop) are the controls.
        """
        self._menu_temporary = self._menu_sync.addMenu(tr("temporary.menu.title"))
        self._act_temporary_create = self._menu_temporary.addAction(tr("temporary.menu.create"))
        self._act_temporary_create.triggered.connect(self._on_temporary_create)
        self._act_temporary_join = self._menu_temporary.addAction(tr("temporary.menu.join"))
        self._act_temporary_join.triggered.connect(self._on_temporary_join)

    def _retranslate_temporary(self) -> None:
        if hasattr(self, "_act_temporary_create"):
            self._menu_temporary.setTitle(tr("temporary.menu.title"))
            self._act_temporary_create.setText(tr("temporary.menu.create"))
            self._act_temporary_join.setText(tr("temporary.menu.join"))
        if hasattr(self, "_temporary_banner"):
            self._temporary_banner.retranslate()
            if self._temporary_session is not None:
                self._render_temporary_banner()

    # ── Create / join ────────────────────────────────────────────────────

    @Slot()
    def _refresh_temporary_capability(self) -> None:
        """Disable the entry points with a reason when the client is too old."""
        problem = self._temporary_capability_problem()
        self._temporary_capability_ok = problem is None
        for action in (
            getattr(self, "_act_temporary_create", None),
            getattr(self, "_act_temporary_join", None),
        ):
            if action is None:
                continue
            action.setEnabled(self._temporary_capability_ok and self._temporary_session is None)
            action.setToolTip(
                trf("temporary.capability.unsupported", reason=problem) if problem else ""
            )

    def _temporary_capability_problem(self) -> str | None:
        binary = getattr(self._engine, "binary_path", "") or ""
        capabilities = probe_temporary_capabilities(binary)
        if capabilities.supported:
            return None
        if capabilities.reason == "missing_option" and capabilities.missing_options:
            return "missing " + ", ".join(capabilities.missing_options)
        return capabilities.reason

    def _confirm_stop_running_sync(self) -> bool:
        """Ask before stopping a live persistent sync; an idle engine never prompts.

        The Yes/No buttons carry the app's own icons (not the platform glyphs),
        and a ``No`` leaves the caller's page untouched so the user returns to it
        instead of the main window.
        """
        if not self._engine.is_running:
            return True
        box = build_confirm_box(
            dialog_parent(cast(QWidget, self)),
            title=tr("temporary.create.title"),
            text=tr("temporary.create.stop_current"),
            icon_name=QMessageBox.Icon.Question,
        )
        if box.exec() != QMessageBox.StandardButton.Yes:
            return False
        self._engine.stop_and_wait()
        self._reset_ui_stopped()
        return True

    def _temporary_preflight_problem(self, plan: TemporarySharePlan) -> str | None:
        """Refuse an unsupported client, an overlapping root or a name collision."""
        engine_direction = plan.direction if plan.role == "host" else plan.participant_direction
        if plan.selection_mode == "files" and engine_direction != "upload-only":
            return tr("temporary.select.error_files_not_allowed")
        if plan.selection_mode == "folder" and plan.receive_folder is None:
            return tr("temporary.select.error_no_folder")
        capability = self._temporary_capability_problem()
        if capability is not None:
            return trf("temporary.preflight.capability", reason=capability)
        if (
            plan.selection_mode == "folder"
            and plan.receive_folder is not None
            and self._folder_in_persistent_share(plan.receive_folder)
        ):
            return tr("temporary.preflight.path_conflict")
        home = Path.home().resolve()
        # A persistent share rooted at home (or above it) would contain the
        # generated folder: never create a temporary share inside it.
        if any(root == home or root in home.parents for root in self._persistent_roots()):
            return tr("temporary.preflight.path_conflict")
        if plan.role == "joiner" and plan.share_name:
            try:
                names = {share.name for share in self._share_store.shares()}
            except Exception:
                names = set()
            if plan.share_name in names:
                return tr("temporary.preflight.name_conflict")
        return None

    def _persistent_roots(self) -> list[Path]:
        roots: list[Path] = []
        if self._local_path:
            roots.append(Path(self._local_path))
        with contextlib.suppress(Exception):
            roots.extend(
                Path(str(share.values.get("path/local", "")))
                for share in self._share_store.shares()
                if share.values.get("path/local")
            )
        resolved: list[Path] = []
        for root in roots:
            try:
                resolved.append(root.resolve())
            except OSError:
                continue
        return resolved

    @staticmethod
    def _paths_overlap(left: Path, right: Path) -> bool:
        return left == right or left.is_relative_to(right) or right.is_relative_to(left)

    def _folder_in_persistent_share(self, folder: Path) -> bool:
        """Whether *folder* equals, contains or sits inside a persistent root."""
        try:
            candidate = folder.resolve()
        except OSError:
            return False
        return any(self._paths_overlap(candidate, root) for root in self._persistent_roots())

    def _temporary_start_problem(self, plan: TemporarySharePlan) -> str | None:
        """Start-time preflight run inside the wizard, before the stop prompt.

        A refused preflight is shown inline on the review page (the caller keeps
        the wizard open) and never stops a running sync.
        """
        problem = self._temporary_preflight_problem(plan)
        if problem is not None:
            return problem
        if plan.selection_mode == "files":
            sessions_root = (Path.home() / SESSIONS_DIRNAME).resolve()
            for root in self._persistent_roots():
                if self._paths_overlap(sessions_root, root):
                    return tr("temporary.preflight.path_conflict")
        # A participant that downloads cannot start when the invite's size does
        # not fit the destination; the host flow has no such bound.
        downloading = plan.participant_direction in ("download-only", "bidirectional")
        if (
            plan.role == "joiner"
            and downloading
            and temporary_wizard.insufficient_space(plan.receive_folder, plan.required_bytes)
        ):
            return temporary_wizard.insufficient_space_message(
                plan.required_bytes or 0,
                temporary_wizard.free_space_bytes(plan.receive_folder) or 0,
            )
        return None

    @Slot()
    def _on_temporary_create(self) -> None:
        self._run_temporary_create()

    def _known_rendezvous(self) -> RendezvousSuggestions:
        """The discovery servers offered in the reach step: configured, then trusted."""
        return RendezvousSuggestions(
            self._share_store.rendezvous_endpoints(), self._engine.binary_path
        )

    def _probe_temporary_rendezvous(self, normalized: str) -> ProbeOutcome:
        """Check that a typed discovery-server list answers; runs off the UI thread."""
        binary = self._engine.binary_path
        if not binary:
            return ProbeOutcome(False, reason=REASON_UNREACHABLE)
        endpoints = parse_endpoint_list(normalized, strict=True, default_port=RDV_DEFAULT_PORT)
        return rendezvous_probe_outcome(binary, endpoints, fetch=fetch_rendezvous_fingerprint)

    def _temporary_initial_folder(self) -> Path | None:
        """The folder a wizard opens on, unless it belongs to a persistent share.

        A persistent root is refused as a temporary target, so pre-filling it
        would only show a folder that cannot start; the user picks another one.
        """
        initial = Path(self._local_path) if self._local_path else None
        if initial is not None and self._folder_in_persistent_share(initial):
            return None
        return initial

    def _run_temporary_create(self, *, back_to_setup: bool = False) -> bool:
        """Open the create wizard; True when Back asked for the setup wizard."""
        if self._temporary_copying:
            return False
        if self._temporary_session is not None:
            self._show_temporary_active_hint()
            return False
        initial = self._temporary_initial_folder()
        dialog = CreateTemporaryShareWizard(
            cast(QWidget, self),
            initial_folder=initial,
            back_to_setup=back_to_setup,
            persistent_folder_probe=self._folder_in_persistent_share,
            preflight_start=self._temporary_start_problem,
            confirm_start=self._confirm_stop_running_sync,
            known_rendezvous=self._known_rendezvous(),
            probe_rendezvous=self._probe_temporary_rendezvous,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return dialog.return_to_setup()
        plan = dialog.result_plan()
        if plan is not None:
            self._begin_temporary_session(plan)
        return False

    @Slot()
    def _on_temporary_join(self) -> None:
        if self._temporary_copying:
            return
        if self._temporary_session is not None:
            self._show_temporary_active_hint()
            return
        initial = self._temporary_initial_folder()
        dialog = JoinTemporaryShareWizard(
            cast(QWidget, self),
            initial_folder=initial,
            persistent_folder_probe=self._folder_in_persistent_share,
            preflight_start=self._temporary_start_problem,
            confirm_start=self._confirm_stop_running_sync,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        plan = dialog.result_plan()
        if plan is not None:
            self._begin_temporary_session(plan)

    def _begin_temporary_session(self, plan: TemporarySharePlan) -> None:
        """Create the ephemeral roots and start the engine with its profile.

        The wizard already ran the start preflight and the stop confirmation; the
        preflight is re-checked here as a defensive guard for direct callers and
        for a state that changed while the wizard was open.
        """
        problem = self._temporary_start_problem(plan)
        if problem is not None:
            QMessageBox.critical(cast(QWidget, self), tr("temporary.create.title"), problem)
            return

        try:
            creator_cid = "" if plan.role == "host" else (plan.creator_cid or "")
            creator_fingerprint = "" if plan.role == "host" else (plan.creator_fingerprint or "")
            share_name = None if plan.role == "host" else plan.share_name
            if plan.selection_mode == "files":
                session = self._copy_temporary_session(
                    plan,
                    creator_cid=creator_cid,
                    creator_fingerprint=creator_fingerprint,
                    share_name=share_name,
                )
            else:
                if plan.receive_folder is None:
                    raise SessionError("no folder was selected")
                folder = plan.receive_folder
                engine_direction = (
                    plan.direction if plan.role == "host" else plan.participant_direction
                )
                if folder.exists():
                    session = create_session_in_place(
                        plan,
                        folder,
                        creator_cid=creator_cid,
                        creator_fingerprint=creator_fingerprint,
                        share_name=share_name,
                    )
                elif engine_direction == "upload-only":
                    raise SessionError("the selected folder does not exist")
                else:
                    session = create_receive_session(
                        plan,
                        folder,
                        creator_cid=creator_cid,
                        creator_fingerprint=creator_fingerprint,
                        share_name=share_name,
                        create=True,
                    )
        except (SessionError, OSError) as exc:
            if str(exc) != "cancelled":
                QMessageBox.critical(
                    cast(QWidget, self),
                    tr("temporary.create.title"),
                    trf("temporary.create.error", reason=exc),
                )
            return

        self._activate_temporary_session(session)

    def _copy_temporary_session(
        self,
        plan: TemporarySharePlan,
        *,
        creator_cid: str,
        creator_fingerprint: str,
        share_name: str | None,
    ) -> TemporaryShareSession:
        """Snapshot the selected files on a worker, with working cancel."""
        cancel = threading.Event()
        total = max(len(plan.source_paths), 1)
        state = (tr("temporary.copy.progress"), 0, total)

        def _progress(index: int, count: int, source: Path) -> bool:
            nonlocal state
            state = (trf("temporary.copy.file", name=source.name), index, max(count, 1))
            return not cancel.is_set()

        self._temporary_copying = True
        try:
            session = run_in_worker(
                cast(QWidget, self),
                lambda: create_file_session(
                    plan,
                    creator_cid=creator_cid,
                    creator_fingerprint=creator_fingerprint,
                    share_name=share_name,
                    progress=_progress,
                    should_cancel=cancel.is_set,
                ),
                label=state[0],
                cancel=cancel,
                status=lambda: state,
            )
        finally:
            self._temporary_copying = False
        if cancel.is_set():
            # Cancelled after the last file: nothing may be left behind.
            cleanup_session(session)
            raise SessionError("cancelled")
        return session

    def _remove_temporary_session(
        self, session: TemporaryShareSession, *, interactive: bool = True
    ) -> None:
        """``cleanup_session``, off the GUI thread while someone is watching."""
        if not interactive:
            cleanup_session(session)
            return
        run_in_worker(
            cast(QWidget, self),
            lambda: cleanup_session(session),
            label=tr("temporary.toast.ending"),
        )

    def _activate_temporary_session(
        self, session: TemporaryShareSession, *, adopted: bool = False
    ) -> None:
        """Start an already allocated session with the isolated profile.

        ``adopted`` marks a recovered host whose folder already holds user data:
        a failed start keeps the roots for another recovery instead of deleting
        them.
        """
        # Shares is locked for the session: the open window commits and closes.
        if self._shares_dialog is not None:
            self._shares_dialog.close()
        self._show_temporary_progress("temporary.toast.starting")
        self._temporary_previous_path = self._local_path
        self._temporary_session = session
        self._temporary_state = "starting"
        self._temporary_ready = False
        self._temporary_stop_uncertain = False
        self._temporary_expecting_stop = False
        self._temporary_invite_auto_opened = False
        self._temporary_prompted_cids.clear()
        self._temporary_pass_complete = False
        self._apply_temporary_file_policy(session)
        with contextlib.suppress(OSError):
            update_marker_phase(session, "prepared")
        if not session.is_host and not self._pin_temporary_creator(session):
            self._discard_failed_temporary_session(session, keep_roots=adopted)
            return
        # Event paths are absolute; _rel_path matches them against _local_path.
        # Without pointing it at the session folder, a temporary share of a
        # different folder than the saved one leaves every status path absolute
        # and the table renders its leading segments as stray rows.
        self._set_path(str(session.folder))
        self._prepare_engine_run(str(session.folder), persist_path=False)
        # The run boundary above clears every toast, the starting one included.
        self._show_temporary_progress("temporary.toast.starting")
        self._p2p_enabled = True
        self._apply_temporary_header()
        args = build_temporary_share_args(session, self._saved_device_name())
        profile = build_launch_profile(session)
        if not self._start_engine(args, profile=profile):
            self._discard_failed_temporary_session(session, keep_roots=adopted)
            return
        self._enter_running_ui()
        self._render_temporary_banner()
        self._temporary_banner.show()
        self._append_desktop_log(
            "INFO",
            trf(
                "temporary.log.started",
                role=tr(f"temporary.role.{session.plan.role}"),
                name=session.share_name,
            ),
        )
        self._update_menu_state()

    def _saved_device_name(self) -> str | None:
        """This device's name, or ``None`` when the client cannot tell it."""
        binary = self._engine.binary_path
        info = show_device(binary) if binary else None
        return info.name if info is not None else None

    def _pin_temporary_creator(self, session: TemporaryShareSession) -> bool:
        """Pin the invite's fingerprint in the session's known-peers store.

        The participant runs --p2p-trust strict, so the creator must be pinned
        before the engine starts. The pin is written by the client's own
        ``trust peer add`` subcommand (no client internals imported), into the
        session's isolated state directory, and only the invite fingerprint is
        trusted. A failure aborts the start instead of falling back to TOFU.
        """
        binary = self._engine.binary_path
        if not binary or not session.creator_cid or not session.creator_fingerprint:
            return False
        import os

        from hsync_desktop.engine.cli import add_peer_pin

        env = {key: value for key, value in os.environ.items() if not key.startswith("HSYNC_")}
        env["HSYNC_STATE_DIR"] = str(session.state_dir)
        env["HSYNC_LOCKS_DIR"] = str(session.state_dir / "locks")
        if not add_peer_pin(
            binary,
            session.creator_cid,
            session.share_name,
            session.creator_fingerprint,
            env=env,
        ):
            self._append_desktop_log("ERROR", tr("temporary.log.pin_failed"))
            return False
        return True

    def _restore_temporary_path(self) -> None:
        """Put the persistent folder back into the path used by event normalization."""
        previous = getattr(self, "_temporary_previous_path", "")
        if not previous:
            return
        if self._local_path != previous:
            self._set_path(previous)
        # Reload even when the path already matches: the panel still holds the
        # temporary session's rows and policy until the next scan clears them.
        self._file_panel.load_local_files(previous)

    def _discard_failed_temporary_session(
        self, session: TemporaryShareSession, *, keep_roots: bool = False
    ) -> None:
        """The engine never started: remove empty roots, or keep recovered data."""
        self._hide_temporary_progress()
        self._temporary_session = None
        self._temporary_state = "idle"
        self._file_panel.set_temporary_drop(False)
        self._restore_temporary_header(session)
        self._restore_temporary_path()
        try:
            if keep_roots:
                update_marker_phase(session, "stopped")
            else:
                self._remove_temporary_session(session)
        except (UnsafeCleanup, OSError) as exc:
            self._append_desktop_log("WARNING", f"Temporary cleanup failed: {exc}")
        self._temporary_banner.hide()
        self._update_menu_state()

    # ── Host readiness / invite ──────────────────────────────────────────

    @Slot(str, str)
    def _on_temporary_host_ready(self, cid: str, fingerprint: str) -> None:
        session = self._temporary_session
        if session is None or not session.is_host or not cid or not fingerprint:
            return
        self._temporary_session = replace(session, creator_cid=cid, creator_fingerprint=fingerprint)
        self._temporary_ready = True
        if self._temporary_state == "starting":
            self._temporary_state = "running"
            self._hide_temporary_progress()
        self._render_temporary_banner()
        self._append_desktop_log("INFO", tr("temporary.log.ready"))
        if not self._temporary_invite_auto_opened:
            self._temporary_invite_auto_opened = True
            self._open_temporary_invite()

    @Slot()
    def _on_temporary_invite(self) -> None:
        session = self._temporary_session
        if session is None or not session.is_host:
            return
        if not self._temporary_ready or not session.creator_fingerprint:
            QMessageBox.information(
                cast(QWidget, self), tr("temporary.invite.title"), tr("temporary.invite.not_ready")
            )
            return
        self._open_temporary_invite()

    def _open_temporary_invite(self) -> None:
        session = self._temporary_session
        if session is None:
            return
        try:
            text = encode_invite(session)
        except InviteError:  # pragma: no cover - guarded by the branch above
            return
        self._temporary_invite_text = text
        self._temporary_invite_dialog = InviteDialog(text, session.plan.code, cast(QWidget, self))
        self._temporary_invite_dialog.exec()
        self._temporary_invite_dialog = None

    @Slot()
    def _on_temporary_open_folder(self) -> None:
        session = self._temporary_session
        if session is not None:
            open_local_path(cast(QWidget, self), str(session.folder))

    def _apply_temporary_header(self) -> None:
        """Replace persistent-share indicators with the generic temporary surface."""
        window = cast(QMainWindow, self)
        self._temporary_previous_title = window.windowTitle()
        window.setWindowTitle(tr("temporary.window.title"))
        # Hide the persistent menu bar; the banner keeps Invite, Open folder and
        # End reachable. The log pane is not part of the persistent chrome: it
        # keeps whatever visibility the user set before starting the share.
        self._temporary_menu_was_visible = bool(window.menuBar().isVisible())
        window.menuBar().setVisible(False)
        self._path_icon_label.setEnabled(False)
        self._path_label.setEnabled(False)
        self._remote_label.setEnabled(False)
        self._apply_temporary_identity()

    def _apply_temporary_identity(self) -> None:
        """Render the session identity: its users, and the reach it actually uses."""
        session = self._temporary_session
        if session is None:
            return
        endpoints = session.plan.endpoints
        reach_key = (
            "temporary.window.reach_rendezvous" if endpoints else "temporary.window.reach_lan"
        )
        self._path_icon_label.setPixmap(icon("folder-open").pixmap(HEADER_ICON_PX, HEADER_ICON_PX))
        self._path_icon_label.show()
        self._path_label.setText(tr("temporary.window.title"))
        self._path_label.setToolTip(_reach_text(reach_key, endpoints))
        self._path_label.show()
        self._shares_button.setVisible(False)
        self._apply_sync_direction_indicator(session.engine_direction)
        identity = tr("temporary.window.users")
        tip_key = (
            "temporary.window.users_tip_rendezvous" if endpoints else "temporary.window.users_tip"
        )
        reach = _reach_text(tip_key, endpoints)
        self._remote_base_tip = reach
        self._remote_icon.setPixmap(
            icon(self._endpoint_icon_name()).pixmap(HEADER_ICON_PX, HEADER_ICON_PX)
        )
        self._remote_icon.setToolTip(reach)
        self._remote_icon.show()
        self._remote_label.setText(identity)
        self._remote_label.setToolTip(reach)
        self._remote_label.show()

    def _restore_temporary_header(self, session: TemporaryShareSession) -> None:
        del session
        window = cast(QMainWindow, self)
        if self._temporary_previous_title:
            window.setWindowTitle(self._temporary_previous_title)
        window.menuBar().setVisible(self._temporary_menu_was_visible)
        self._apply_log_visibility()
        self._path_icon_label.setEnabled(True)
        self._path_label.setEnabled(True)
        self._remote_label.setEnabled(True)
        for widget in (
            getattr(self, "_btn_start", None),
            getattr(self, "_btn_stop", None),
            getattr(self, "_btn_preview_changes", None),
        ):
            if widget is not None:
                widget.setVisible(True)
        self._update_path_display()
        self._shares_button.setVisible(self._share_store.has_shares())

    def _invalidate_temporary_invite(self) -> None:
        """Clear readiness: a stale invite must not be shown or copied."""
        if self._temporary_invite_dialog is not None:
            self._temporary_invite_dialog.reject()
            self._temporary_invite_dialog = None
        self._temporary_invite_text = None

    def _clear_temporary_clipboard(self) -> None:
        """Clear the clipboard only when it still holds this session's invite."""
        invite = self._temporary_invite_text
        self._temporary_invite_text = None
        if not invite:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None and clipboard.text() == invite:
            clipboard.clear()

    def _show_temporary_active_hint(self) -> None:
        QMessageBox.information(
            cast(QWidget, self), tr("temporary.menu.title"), tr("temporary.active.hint")
        )

    # ── Banner / countdown / presence ────────────────────────────────────

    def _show_temporary_progress(self, key: str) -> None:
        """Announce a slow start/end step in the progress toast.

        Starting (pin subprocess, client launch) and ending (bounded wait for the
        client to exit) block the event loop, so the toast is painted right away:
        a queued paint would only land once the step is over.
        """
        self._show_info_banner(tr(key), kind="progress")
        self._temporary_progress_shown = True
        self._info_banner.repaint()

    def _hide_temporary_progress(self) -> None:
        """Withdraw the start/end toast, never a toast something else showed since."""
        if not self._temporary_progress_shown:
            return
        self._temporary_progress_shown = False
        if self._info_banner_kind == "progress":
            self._hide_info_banner()

    def _render_temporary_banner(self) -> None:
        session = self._temporary_session
        if session is None:
            return
        key = "temporary.direction." + creator_direction_label(session.creator_direction)
        self._temporary_banner.set_state(
            direction_key=key,
            participants=max(getattr(self, "_peers_connected", 0), 0),
            remaining=self._temporary_state_text(),
            is_host=session.is_host,
            path_text=self._temporary_path_text(session),
        )

    def _temporary_path_text(self, session: TemporaryShareSession) -> str:
        if session.plan.selection_mode == "files":
            return trf("temporary.banner.sending_files", path=session.owned_root or session.folder)
        direction = session.plan.direction
        if direction == "upload-only":
            key = "temporary.banner.sharing"
        elif direction == "download-only":
            key = "temporary.banner.receiving_into"
        else:
            key = "temporary.banner.exchange_folder"
        return trf(key, path=session.folder)

    def _temporary_state_text(self) -> str:
        if self._temporary_state == "starting":
            return tr("temporary.state.starting")
        if self._temporary_state == "client_exited":
            return tr("temporary.state.client_exited")
        if self._temporary_state == "blocked":
            return tr("temporary.state.blocked")
        if self._temporary_state == "ending":
            return tr("temporary.state.ending")
        if self._temporary_state == "cleanup_failed":
            return tr("temporary.state.cleanup_failed")
        return ""

    @Slot(int, int)
    def _on_temporary_peers(self, connected: int, total: int) -> None:
        self._peers_connected = connected
        self._peers_total = total
        session = self._temporary_session
        if session is not None:
            if not session.is_host and self._temporary_state == "starting" and total >= 2:
                self._temporary_state = "running"
                self._hide_temporary_progress()
                self._render_temporary_banner()
            # The banner counts connected devices, self included, so it matches
            # the roster numerator in Details instead of the known-member total.
            self._temporary_banner.set_participants(max(connected, 0))

    def _on_temporary_roster_lost(self) -> None:
        """A participant that lost the creator reaches nobody but itself.

        The roster a participant shows is the creator's broadcast; once the link
        to the creator drops no later snapshot arrives, so the banner would keep
        the last count. The creator's own count stays roster-driven.
        """
        session = self._temporary_session
        if session is None or session.is_host:
            return
        self._peers_connected = 1
        self._temporary_banner.set_participants(1)

    @Slot(str, str, int, str)
    def _on_temporary_activity(self, _direction: str, _path: str, _size: int, _id: str) -> None:
        self._temporary_activity_generation += 1

    @Slot(dict)
    def _on_temporary_pass_started(self, _meta: dict | None = None) -> None:
        if self._temporary_session is not None:
            self._temporary_pass_complete = False

    @Slot(dict)
    def _on_temporary_pass_ended(self, meta: dict | None = None) -> None:
        if self._temporary_session is None:
            return
        self._temporary_pass_complete = str((meta or {}).get("outcome") or "") == "complete"
        if self._temporary_pass_complete:
            self._queue_temporary_completion_check()

    # ── Completion ───────────────────────────────────────────────────────

    @Slot(dict)
    def _on_temporary_sync_completed(self, counters: dict | None = None) -> None:
        self._temporary_last_counters = dict(counters or {})
        self._queue_temporary_completion_check()

    def _queue_temporary_completion_check(self) -> None:
        if self._temporary_prompt_queued or self._temporary_session is None:
            return
        self._temporary_prompt_queued = True
        self._temporary_prompt_generation = self._temporary_activity_generation
        QTimer.singleShot(COMPLETION_QUIET_MS, self._maybe_prompt_temporary_completion)

    def _completion_evidence_holds(self, session: TemporaryShareSession) -> bool:
        """Whether the link, the pass and the roster verify convergence for *session*."""
        if self._link_down or not self._temporary_pass_complete:
            return False
        if int(self._temporary_last_counters.get("failed", 0) or 0) > 0:
            return False
        roster = self._group_roster
        if roster is not None and (roster.state != "current" or roster.pending_inventory):
            return False
        authority = self._presence_authority_cid
        if authority and session.creator_cid and authority != session.creator_cid:
            return False
        return self._serving_sync_state()[0] == "in_sync"

    def _maybe_prompt_temporary_completion(self) -> None:
        """Prompt only on verified convergence with content and a new device.

        Evidence: a complete serving pass for the current stint, a current
        (non-stale) roster, known zero per-device backlog, non-empty content, and
        at least one connected remote CID not prompted in this session. A later
        convergence of the same CID does not re-arm; a new CID does.
        """
        self._temporary_prompt_queued = False
        if self._temporary_prompt_generation != self._temporary_activity_generation:
            return
        session = self._temporary_session
        if session is None or self._temporary_state != "running":
            return
        if session.is_host and not self._temporary_ready:
            return
        if not self._completion_evidence_holds(session):
            return
        remote_cids = _connected_remote_cids(self._group_devices, self._self_cid)
        if not remote_cids or not remote_cids.issubset(self._device_stats):
            return
        if not remote_cids - self._temporary_prompted_cids:
            return
        # "Non-empty content" is the verified sync set, never the filtered view.
        if applied_total(self._temporary_last_counters) <= 0 and self._share_total_bytes <= 0:
            return
        self._temporary_prompted_cids.update(remote_cids)
        if session.plan.auto_end_after_sync:
            self._end_temporary_session(after_sync=True)
            return
        self._prompt_temporary_converged()

    def _prompt_temporary_converged(self) -> None:
        if self._temporary_session is None:
            return
        session = self._temporary_session
        text = f"{tr('temporary.complete.text')}\n\n" + trf(
            "temporary.complete.location", path=session.folder
        )
        box, (end, _keep) = build_message_box(
            cast(QWidget, self),
            title=tr("temporary.complete.title"),
            text=text,
            icon_name=QMessageBox.Icon.Information,
            buttons=[
                MessageButton(tr("temporary.complete.end"), QMessageBox.ButtonRole.AcceptRole),
                MessageButton(tr("temporary.complete.keep"), QMessageBox.ButtonRole.RejectRole),
            ],
            default_index=1,
        )
        box.exec()
        if box.clickedButton() is end:
            self._on_temporary_end()

    # ── End / cleanup ────────────────────────────────────────────────────

    @Slot()
    def _on_temporary_end(self) -> None:
        self._end_temporary_session()

    def _end_temporary_session(self, *, after_sync: bool = False) -> None:
        session = self._temporary_session
        window = cast(QMainWindow, self)
        window.raise_()
        window.activateWindow()
        if session is None or self._temporary_state == "ending":
            return
        # No new drop/mutation is accepted once the end decision is open.
        self._file_panel.set_temporary_drop(
            True, allow_drops=False, allow_mutations=False, staging_dir=None
        )
        if after_sync:
            self._temporary_state = "ending"
            self._show_temporary_progress("temporary.toast.ending")
            self._stop_temporary_engine()
            if self._temporary_state == "cleanup_failed":
                self._hide_temporary_progress()
                return
        else:
            dialog = EndShareDialog(
                self._end_summary(session),
                cast(QWidget, self),
                folder=str(session.folder),
            )
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.choice is None:
                # Cancelled: restore the role's normal drop/mutation policy.
                self._temporary_state = (
                    "running" if self._temporary_ready else self._temporary_state
                )
                self._apply_temporary_file_policy(session)
                return
            self._temporary_state = "ending"
            self._show_temporary_progress("temporary.toast.ending")
            self._stop_temporary_engine()
            if self._temporary_state == "cleanup_failed":
                self._hide_temporary_progress()
                return

        if not self._finish_temporary_cleanup(session):
            self._hide_temporary_progress()
            return
        self._restore_temporary_path()
        ended = tr("temporary.log.auto_ended") if after_sync else tr("temporary.log.ended")
        self._append_desktop_log("INFO", ended)
        self._temporary_progress_shown = False
        self._show_info_banner(ended, kind="success")
        self._update_menu_state()

    def _apply_temporary_file_policy(self, session: TemporaryShareSession) -> None:
        """Receiving roles cannot drop or mutate: their changes would never sync."""
        receiving = session.engine_direction == "download-only"
        staging = (
            session.state_dir / "imports"
            if session.folder_owned
            else import_staging_dir(session.folder, session.session_id)
        )
        self._file_panel.set_temporary_drop(
            True,
            allow_drops=not receiving,
            # Delete/trash/rename are disabled in every temporary role,
            # including Exchange; drops/new files/content edits stay enabled.
            allow_mutations=False,
            staging_dir=str(staging),
        )

    def _stop_temporary_engine(self, *, interactive: bool = True) -> None:
        """Stop the owned client and verify it actually exited before deletion.

        ``stop_and_wait`` only waits a bounded time and the child may outlive it;
        an uncertain stop must keep the session and its marker, never delete.
        """
        session = self._temporary_session
        if session is None:
            return
        imports_stopped = True
        shutdown_imports = getattr(self._file_panel, "shutdown_imports", None)
        if callable(shutdown_imports):
            imports_stopped = bool(shutdown_imports())
        if not imports_stopped:
            self._temporary_state = "cleanup_failed"
            self._render_temporary_banner()
            self._update_menu_state()
            if interactive:
                QMessageBox.warning(
                    cast(QWidget, self),
                    tr("temporary.end.title"),
                    tr("temporary.end.stop_unconfirmed"),
                )
            return
        if not self._engine.is_running:
            if self._temporary_stop_uncertain:
                self._mark_stop_unconfirmed()
            else:
                with contextlib.suppress(OSError, AttributeError):
                    update_marker_phase(session, "stopped")
            return
        self._temporary_expecting_stop = True
        self._temporary_stop_uncertain = False
        self._engine.stop_and_wait()
        self._temporary_expecting_stop = False
        if not self._engine.is_running and not self._temporary_stop_uncertain:
            with contextlib.suppress(OSError, AttributeError):
                update_marker_phase(session, "stopped")
        if self._engine.is_running or self._temporary_stop_uncertain:
            self._mark_stop_unconfirmed(warn=interactive)

    def _mark_stop_unconfirmed(self, *, warn: bool = False) -> None:
        """Enter the cleanup-failed state; End reports it, quit only records it."""
        self._temporary_state = "cleanup_failed"
        self._render_temporary_banner()
        self._update_menu_state()
        if warn:
            QMessageBox.warning(
                cast(QWidget, self),
                tr("temporary.end.title"),
                tr("temporary.end.stop_unconfirmed"),
            )

    def _finish_temporary_cleanup(
        self, session: TemporaryShareSession, *, interactive: bool = True
    ) -> bool:
        """Remove the session and restore the ordinary UI; False on failure.

        Shared by End and the quit guard: both must warn identically and never
        leave a half-reset window when cleanup fails.
        """
        try:
            self._remove_temporary_session(session, interactive=interactive)
        except (UnsafeCleanup, OSError) as exc:
            self._temporary_state = "cleanup_failed"
            self._render_temporary_banner()
            self._update_menu_state()
            if not interactive:
                self._append_desktop_log("WARNING", f"Temporary cleanup failed: {exc}")
                return False
            QMessageBox.warning(
                cast(QWidget, self),
                tr("temporary.end.title"),
                trf("temporary.end.cleanup_failed", reason=exc),
            )
            return False
        self._clear_temporary_clipboard()
        self._temporary_session = None
        self._temporary_state = "idle"
        self._temporary_ready = False
        self._temporary_invite_dialog = None
        self._temporary_prompted_cids.clear()
        self._temporary_banner.hide()
        self._file_panel.set_temporary_drop(False)
        self._restore_temporary_header(session)
        return True

    def _end_summary(self, session: TemporaryShareSession) -> str:
        if session.folder_owned:
            key = "temporary.end.summary_snapshot"
        elif session.folder_created and has_user_content(session.folder) is False:
            # The folder exists only because this share created it and nothing
            # was received: End takes it away with the session.
            key = "temporary.end.summary_kept_empty"
        else:
            key = "temporary.end.summary_kept"
        return trf(key, folder=session.owned_root or session.folder)

    def _temporary_prepare_quit(self, *, interactive: bool = True) -> bool:
        """Quit guard: stop the client, remove only app-owned roots and exit.

        A folder the user picked is always kept; the selected-files snapshot and
        a created receive/exchange folder left empty are removed. Returns False
        to cancel the quit when shutdown cannot be verified. Not ``interactive``
        (termination signal, session end) asks and reports nothing on screen.
        """
        session = self._temporary_session
        if session is None:
            return True
        if self._temporary_state == "ending":
            # The removal already under way is joined before the app exits.
            return not interactive
        if interactive:
            dialog = EndShareDialog(
                self._end_summary(session),
                cast(QWidget, self),
                folder=str(session.folder),
            )
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.choice is None:
                return False
        self._temporary_state = "ending"
        self._file_panel.set_temporary_drop(
            True, allow_drops=False, allow_mutations=False, staging_dir=None
        )
        self._stop_temporary_engine(interactive=interactive)
        if self._temporary_state == "cleanup_failed":
            return False
        return self._finish_temporary_cleanup(session, interactive=interactive)

    # ── Ordinary-control lock ────────────────────────────────────────────

    def _apply_temporary_lock(self) -> None:
        """Apply the temporary state's control set after every menu refresh.

        Start exists only to restart a run that exited unexpectedly; Stop and End
        both enter the typed end flow; every ordinary run/recovery/settings path
        stays disabled until cleanup succeeds.
        """
        active = self._temporary_session is not None
        state = getattr(self, "_temporary_state", "idle")
        if hasattr(self, "_act_temporary_create"):
            self._act_temporary_create.setEnabled(not active and self._temporary_capability_ok)
            self._act_temporary_join.setEnabled(not active and self._temporary_capability_ok)
        tray_lock = getattr(getattr(self, "_tray", None), "set_temporary_locked", None)
        if callable(tray_lock):
            tray_lock(active, can_restart=state == "client_exited")
        if not active:
            # The lock disables some ordinary commands that no other refresh path
            # owns; restore them when the session ends.
            self._set_temporary_widgets(
                ("_act_shares", "_act_setup_wizard", "_shares_button"), enabled=True
            )
            self._set_temporary_widgets(
                (
                    "_act_start",
                    "_act_stop",
                    "_act_preview_changes",
                    "_btn_preview_changes",
                ),
                visible=True,
            )
            # Start and Stop share one slot: the run state picks which shows.
            apply_button_styles = getattr(self, "_apply_button_styles", None)
            if callable(apply_button_styles):
                apply_button_styles()
            return
        can_restart = state == "client_exited"
        can_end = state not in ("starting", "ending")
        self._set_temporary_widgets(
            (
                "_act_preview_changes",
                "_btn_preview_changes",
                "_act_file_send",
                "_act_file_receive",
                "_act_file_trash",
                "_act_file_rename",
                "_act_trash",
                "_act_shares",
                "_act_setup_wizard",
                "_shares_button",
            ),
            enabled=False,
        )
        self._set_temporary_widgets(
            (
                "_act_start",
                "_btn_start",
                "_act_stop",
                "_btn_stop",
                "_act_preview_changes",
                "_btn_preview_changes",
            ),
            visible=False,
        )
        self._set_temporary_widgets(("_act_start", "_btn_start"), enabled=can_restart)
        self._set_temporary_widgets(("_act_stop", "_btn_stop"), enabled=can_end)

    def _set_temporary_widgets(
        self,
        names: tuple[str, ...],
        *,
        enabled: bool | None = None,
        visible: bool | None = None,
    ) -> None:
        """Apply one state to the optional action/button attributes of *names*."""
        for name in names:
            widget = getattr(self, name, None)
            if widget is None:
                continue
            if enabled is not None:
                widget.setEnabled(enabled)
            if visible is not None:
                widget.setVisible(visible)

    def _continue_recovered_share(self, orphan) -> None:
        """Continue a host recovery with the same folder/state and a new invite."""
        try:
            session = adopt_recovered_session(orphan)
        except (UnsafeCleanup, OSError, ValueError) as exc:
            QMessageBox.warning(
                cast(QWidget, self),
                tr("temporary.recovery.title"),
                trf("temporary.end.cleanup_failed", reason=exc),
            )
            return
        problem = self._temporary_preflight_problem(session.plan)
        if problem is not None:
            QMessageBox.critical(cast(QWidget, self), tr("temporary.create.title"), problem)
            return
        if not self._confirm_stop_running_sync():
            return
        self._activate_temporary_session(session, adopted=True)

    def _temporary_orphan_start_blocked(self) -> bool:
        """A kept recovery record blocks normal starts until it is resolved."""
        if self._temporary_session is not None:
            return False
        try:
            orphans = discover_orphans()
        except OSError:
            return False
        candidate = Path(self._local_path).resolve() if self._local_path else None
        overlapping = []
        for orphan in orphans:
            if candidate is None:
                overlapping.append(orphan)
                continue
            folder = orphan.folder
            if candidate == folder or candidate in folder.parents or folder in candidate.parents:
                overlapping.append(orphan)
        if not overlapping:
            return False
        self._show_info_banner(
            tr("temporary.orphan.blocked"),
            kind="warning",
            title=tr("temporary.recovery.title"),
        )
        return True

    def _temporary_start_blocked(self, *, preview: bool = False) -> bool:
        """Route Start after an unexpected exit; refuse every other start path."""
        if self._temporary_copying:
            return True
        if self._temporary_session is None:
            return False
        if self._temporary_state == "client_exited" and not preview:
            self._restart_temporary_session()
            return True
        self._show_info_banner(
            tr("temporary.locked.start"), kind="warning", title=tr("temporary.menu.title")
        )
        return True

    def _restart_temporary_session(self) -> None:
        """Restart the owned engine in the same live session (same identity/invite)."""
        session = self._temporary_session
        if session is None or self._temporary_state != "client_exited":
            return
        if self._engine.is_running:
            return
        self._temporary_state = "starting"
        self._temporary_ready = False
        self._temporary_stop_uncertain = False
        self._temporary_expecting_stop = False
        self._apply_temporary_file_policy(session)
        with contextlib.suppress(OSError):
            update_marker_phase(session, "prepared")
        self._prepare_engine_run(str(session.folder), persist_path=False)
        self._show_temporary_progress("temporary.toast.starting")
        self._p2p_enabled = True
        self._apply_temporary_header()
        args = build_temporary_share_args(session, self._saved_device_name())
        profile = build_launch_profile(session)
        if not self._start_engine(args, profile=profile):
            self._temporary_state = "client_exited"
            self._hide_temporary_progress()
            self._render_temporary_banner()
            self._update_menu_state()
            return
        self._enter_running_ui()
        self._render_temporary_banner()
        self._update_menu_state()
        self._append_desktop_log("INFO", tr("temporary.log.restarted"))

    @Slot()
    def _on_temporary_client_ready(self) -> None:
        session = self._temporary_session
        if session is None:
            return
        with contextlib.suppress(OSError):
            update_marker_phase(session, "client_started")

    @Slot(int, str)
    def _on_temporary_process_finished(self, _code: int, _desc: str) -> None:
        """The owned client exited: expected (end) or client_exited/blocked."""
        session = self._temporary_session
        if session is None:
            return
        if self._temporary_expecting_stop or self._temporary_state in (
            "ending",
            "cleanup_failed",
        ):
            return
        self._temporary_ready = False
        self._invalidate_temporary_invite()
        if self._temporary_state == "blocked":
            self._update_menu_state()
            return
        # Auth/trust failures arrive on their own signals and keep precedence;
        # give them one event-loop turn before classifying a plain exit.
        QTimer.singleShot(0, self._classify_temporary_exit)

    def _classify_temporary_exit(self) -> None:
        if self._temporary_session is None:
            return
        if self._temporary_state in ("blocked", "ending", "cleanup_failed"):
            return
        self._temporary_state = "client_exited"
        self._hide_temporary_progress()
        self._render_temporary_banner()
        self._append_desktop_log("WARNING", tr("temporary.log.client_exited"))
        self._update_menu_state()

    @Slot(str, str)
    def _on_temporary_auth_blocked(self, _message: str = "", _comparison_id: str = "") -> None:
        self._enter_temporary_blocked()

    @Slot(str, str, str, str)
    def _on_temporary_trust_blocked(
        self, _scope: str, _cid: str, _address: str, _fingerprint: str
    ) -> None:
        self._enter_temporary_blocked()

    def _enter_temporary_blocked(self) -> None:
        session = self._temporary_session
        if session is None or self._temporary_expecting_stop:
            return
        if self._temporary_state in ("ending", "cleanup_failed"):
            return
        self._temporary_state = "blocked"
        self._temporary_ready = False
        self._hide_temporary_progress()
        self._invalidate_temporary_invite()
        self._render_temporary_banner()
        self._append_desktop_log("ERROR", tr("temporary.log.blocked"))
        self._update_menu_state()

    @Slot()
    def _on_temporary_stop_timeout(self) -> None:
        if self._temporary_session is not None:
            self._temporary_stop_uncertain = True
