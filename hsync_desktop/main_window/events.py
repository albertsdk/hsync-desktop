# mypy: disable-error-code="attr-defined, has-type, assignment, call-overload, arg-type, operator, index, union-attr, return-value"
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""EventsMixin: engine signals, status, file events and role indicator."""

from __future__ import annotations

import contextlib
import os
import time
from collections import Counter

from hsync_common.format import format_bytes, format_duration
from hsync_common.models.presence import (
    ActivityState,
    ConnectionState,
    DevicePresence,
    InventoryState,
)
from hsync_common.protocol.events import applied_total
from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtWidgets import (
    QMessageBox,
)

from hsync_desktop.app_settings import app_settings, is_p2p_enabled
from hsync_desktop.device_labels import clean_device_name, device_identity, device_label
from hsync_desktop.file_panel import TransferStatus
from hsync_desktop.file_panel.models import IN_FLIGHT_STATUSES
from hsync_desktop.group_roster import GroupRosterView
from hsync_desktop.i18n import tr, trf
from hsync_desktop.main_window._state import MainWindowState
from hsync_desktop.settings.tab_indices import _SYNC_TAB_INDEX
from hsync_desktop.sync_stamp import SyncStamp, format_absolute, save_stamp
from hsync_desktop.themes import (
    COLOR_CONNECTED,
    COLOR_DISCONNECTED,
    COLOR_STOPPED,
    COLOR_WAITING,
)
from hsync_desktop.widgets.dialogs import MessageButton, build_message_box

# Minimum spacing between scan-triggered previews: a burst of missed events
# (many renames in a row) coalesces into at most one extra full scan per window.
_SCAN_PREVIEW_COOLDOWN_S = 15.0

# An out-of-date file list is reported in the bottom bar: a short label there and
# the full wording in its tooltip, so the list itself never loses a row to a
# notice. The label keys take the reason's parameters (``{count}``).
_STALE_LABEL_KEYS = {
    "waiting": "sync.state.stale_waiting",
    "failed": "sync.state.stale_failed",
    "cancelled": "sync.state.stale_cancelled",
    "authority": "sync.state.stale_authority",
    "membership": "sync.state.stale_membership",
}
_STALE_DETAIL_KEYS = {
    "waiting": "tip.stale_waiting",
    "failed": "tip.stale_failed",
    "cancelled": "tip.stale_cancelled",
    "authority": "tip.stale_authority",
    "membership": "tip.stale_membership",
}
# Only a check that did not finish is abnormal; the other reasons are the normal
# dynamics of a group (a device preparing its list, a handoff, a join/leave).
_STALE_WARNING_REASONS = frozenset({"failed"})
# States that say more than an out-of-date list and therefore replace its notice.
_STALE_SUPERSEDED_STATES = frozenset({"offline", "idle"})

# How long a live link must stay silent before its loss is announced. A drop is
# a *suspicion* at first: the client retries on its own, and a presence heartbeat
# gap or a Wi-Fi handover heals within seconds. Three missed heartbeats is the
# classic hold-timer rule (``hsync_client/config/constants.py::HEARTBEAT_INTERVAL``
# is 5 s), and it stays below the master's own 30 s liveness hold
# (``hsync_client/p2p/link.py::MASTER_LINK_HOLD_SECONDS``), so the two ends agree
# on when a peer is gone.
LINK_LOSS_CONFIRM_MS = 15_000

# ``security_rejected`` op the client uses when it refuses a device rather than a
# path (``hsync_client.p2p.handler``, ``[INSECURE MASTER]``).
_SECURITY_OP_CONNECT = "connect"


# Upper bound on the roster rows a single tooltip lists. A large group must not
# produce an unwieldy tooltip; the summary's counts stay exact. "This device"
# and the serving device are always kept visible.
ROSTER_DISPLAY_CAP = 12


def _scoped_outcome(counters: dict) -> tuple[str, int]:
    """Outcome and applied-action count for a scoped run, from the engine payload."""
    applied = applied_total(counters)
    if int(counters.get("failed", 0) or 0) > 0:
        return "failed", applied
    return ("done" if applied else "already_synced"), applied


# Refresh period of the share-wide "left" total while a cycle moves bytes.
REMAINING_REFRESH_MS = 1000


def format_eta(seconds: float) -> str:
    """Render an arrival estimate only as precisely as it can honestly claim.

    A rate measured over about a second swings by a lot: past two minutes the
    estimate is given to the minute (``"6m"``, not ``"6m 0s"``), below that to
    the second; past an hour ``format_duration`` already drops the seconds.
    """
    if seconds < 120:
        return format_duration(round(seconds))
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes}m"
    return format_duration(minutes * 60)


# Link states a moving transfer overrides in the status label.
_LINK_PENDING_STATUSES = frozenset({"connecting", "waiting"})

# Shown state → (i18n key, dot colour) of the status bar.
_STATUS_LABELS = {
    "connected": ("status.connected", COLOR_CONNECTED),
    "transferring": ("status.transferring", COLOR_CONNECTED),
    "disconnected": ("status.disconnected", COLOR_DISCONNECTED),
    "connecting": ("status.connecting", COLOR_WAITING),
    "waiting": ("status.waiting", COLOR_WAITING),
    "stopping": ("status.stopping", COLOR_WAITING),
    "error": ("status.error", COLOR_DISCONNECTED),
    "stopped": ("status.stopped", COLOR_STOPPED),
}


class EventsMixin(MainWindowState):
    # The out-of-date notice as (reason, params), or None when the list is
    # current: rendered short on the bottom bar with the full wording in its
    # tooltip (see ``_set_stale_notice``).
    _stale_notice: tuple[str, dict[str, object]] | None
    # The last "waiting for the inventory" counts (published, expected).
    _pending_inventory: tuple[int, int] | None
    # The serving stint the current roster belongs to and its membership
    # generation: a serving pass from a different stint (or a roster change)
    # invalidates the last verified group view.
    _presence_authority_instance: str
    _presence_generation: int
    # The previous roster's membership, to detect a staleness-triggering change.
    _roster_fingerprint: frozenset[str] | None
    # Which marker pair opened the comparison (``preview`` or ``pass``) and the
    # identity its end marker must match; rows are attributed by their own
    # comparison_id/plan_id. The generation and authority instance are the
    # serving stint of a pass (a preview carries none).
    _comparison_kind: str | None
    _comparison_id: str | None
    _comparison_generation: int | None
    _comparison_authority_instance: str | None
    # Bumped by every comparison start: a modal plan is applied only if no other
    # comparison began while it was open.
    _comparison_seq: int
    # An applied cycle is listing its queue, and that queue's identity.
    _plan_in_flight: bool
    _plan_id: str | None
    # Verdicts of the comparison in flight, keyed by row path. They are applied
    # once, when the pass ends: applying them per event made a folder row flip
    # "synced" → "to sync" → "synced" (and its Modified time jump forward and
    # back) while the plan was still being computed. The last verdict per path
    # wins; a directory verdict stores the status only and re-reads the mtime at
    # flush time, so the timestamp reflects the settled tree.
    _pending_verdicts: dict[str, tuple[str, int, int, int, int]]
    # Paths a terminal transfer or a live ``dir_status`` settled while the
    # comparison is in flight. Its plan is a snapshot older than that fact, so
    # ``_flush_verdicts`` must not let the plan downgrade these paths.
    _settled_during_comparison: set[str]
    # Link facts suppressed while bytes were moving: the bar keeps showing the
    # transfer instead of "no device", and these are applied as soon as the last
    # in-flight row settles (`_settle_deferred_link_state`).
    _deferred_link_status: str | None
    # Whether some row is in flight (see ``_set_live_transfer``).
    _live_transfer: bool
    _shown_status: str
    _deferred_peers: tuple[int, int] | None
    # A lost connection already raised its notification: re-armed on "connected".
    _link_lost_notified: bool
    # The link went silent after being up and is waiting out
    # ``LINK_LOSS_CONFIRM_MS`` before the loss is announced.
    _link_loss_pending: bool
    # Data-movement phase reported by the engine (``syncing``/``idle``): an
    # axis of its own, so a busy link keeps reading ``connected``.
    _activity: str | None

    @Slot(str)
    def _on_bucket_detected(self, bucket: str) -> None:
        """Record the active share name and show it next to the folder icon.

        The share name is the user-facing identity, so it labels the local
        folder in the action bar (the local path is a tooltip/click target); the
        window title stays the app name.
        """
        self._bucket = bucket
        self._update_window_title()
        self._update_path_display()

    def _set_status_label(self, status: str) -> None:
        """Update the status dot/label/tray without the connection-loss effects."""
        self._link_status = status
        if status == "connected":
            # A live link clears every transport failure the badge may hold.
            self._conn_reason_code = ""
            self._conn_reason_override = ""
            self._link_down = False
        self._render_status_label()
        self._render_connection_badge()

    def _displayed_status(self) -> str:
        """The state the dot/label/tray show: the link, unless bytes are moving.

        A p2p slave transfers before it opens its WebSocket, and a reconnecting
        link keeps finishing the transfers already under way: while the link
        still reads ``connecting``/``waiting``, a moving transfer is the truer
        answer to "is anything happening?".
        """
        status = self._link_status
        if status in _LINK_PENDING_STATUSES and self._transfer_in_flight():
            return "transferring"
        if status in ("", "disconnected") and not self._engine.is_running:
            # Nothing was asked to connect: "Disconnected" in red reads as a
            # failure. The link state itself stays ``disconnected`` (the
            # connectivity badge derives from it).
            return "stopped"
        return status

    def _render_status_label(self) -> None:
        """Paint the dot, the label and the tray from :meth:`_displayed_status`."""
        status = self._displayed_status()
        self._shown_status = status
        key, color = _STATUS_LABELS.get(status, ("status.unknown", COLOR_DISCONNECTED))
        self._status_dot.setStyleSheet(f"color: {color.name()}; font-size: 14px;")
        self._status_label.setText(tr(key))
        if self._tray:
            self._tray.update_status(status)

    def _refresh_status_label(self) -> None:
        """Re-derive the shown state when transfers start or settle."""
        if self._displayed_status() != self._shown_status:
            self._render_status_label()

    @Slot(str)
    def _on_status(self, status: str) -> None:
        self._set_status_label(status)
        # "Local" rows are grey only while a link can compare them, so the idle
        # list keeps the default text colour instead of looking disabled.
        self._file_panel.set_connected(status == "connected")
        # The role text appears only once connected (icon is always shown in p2p).
        self._connected = status == "connected"
        self._apply_role_visibility()
        # The comparison action explains itself: "compare now" once linked, the
        # state-dependent wording (or the last check time) otherwise.
        self._update_preview_changes_tooltip()

        if status == "disconnected" and self._activity == "syncing":
            # The engine is gone, so no cycle can still be moving bytes: a phase
            # last reported by a process that exited cannot stay on screen.
            self._activity = None
            self._render_sync_state()

        if status in ("disconnected", "waiting"):
            # The peer count is only meaningful while connected: clear it so a
            # stale "N/M" does not outlive the link. Per-file statuses keep their
            # last known value: losing the link makes the comparison stale, it
            # does not make a synced file local.
            # While files are actually moving, though, the label must not claim
            # "no device": a p2p sync runs before the slave opens its WebSocket,
            # so the serving side legitimately reports zero clients during the
            # transfer and the bar would contradict what the user sees.
            if self._transfer_in_flight():
                # Remember the fact and apply it once the transfer settles.
                self._deferred_link_status = status
            else:
                self._mark_group_roster_stale()
                # A serving master between cycles is not offline, and neither is
                # a loss that is still inside its confirmation window.
                if not self._link_is_resting():
                    self._set_sync_state("offline" if self._ever_connected else "idle")
            # An established link that is now silent is a *suspected* loss: the
            # client retries on its own, so only ``_start_link_loss_confirm``
            # decides when it becomes an announcement. The client names a drop
            # "waiting" (server mode and p2p) rather than "disconnected", which
            # only the engine reports when the process ends, so both take this
            # path. A run that never linked stays silent (a one-shot must not
            # claim a lost connection), the latch keeps a following terminal
            # "disconnected" from re-arming the window, and a serving master is
            # not even suspected: having no peer is its resting state.
            if (
                self._ever_connected
                and not self._link_lost_notified
                and not self._user_stopped
                and not self._link_is_resting()
            ):
                self._start_link_loss_confirm()
            else:
                self._cancel_link_loss_confirm()
        elif status == "connected":
            self._ever_connected = True
            self._link_lost_notified = False
            self._link_down = False
            # The link answered inside the window: nothing was lost.
            self._cancel_link_loss_confirm()
            # The dry-run preview phase is over: the client is linked and no
            # further SYNC retry is needed (see _show_preview_summary).
            self._is_dry_run_preview = False
            self._awaiting_preview_for_sync = False
            # A new link carries no file-set answer yet: the refresh below asks
            # for one, so the label reads "checking" until the preview answers.
            self._set_sync_state("checking")
            # Refresh path display (server_ip now available)
            self._update_path_display()
            # A scoped Send/Receive owns its banner; only the normal flow hides
            # it and auto-runs the preview on connect. A plan still being
            # prepared keeps its own progress toast until it arrives.
            if not self._selection_sync_active and not self._preparing_plan:
                if self._info_banner_kind == "progress":
                    self._hide_info_banner()
                if self._engine.is_running:
                    self._on_connected_refresh()

    @Slot(str)
    def _on_activity(self, activity: str) -> None:
        """Render the engine's data-movement phase, never the link state.

        ``syncing`` means a cycle is moving bytes right now and ``idle`` that
        none is: the bar animates for the former, while the link label keeps
        saying whether a device is reachable and the rows keep their verified
        verdict. A repeated value is dropped, so a stream of cycles does not
        re-render the bar for nothing.
        """
        if activity == self._activity:
            return
        self._activity = activity
        self._track_remaining_while_syncing()
        self._render_sync_state()

    def _remaining_timer_obj(self, name: str, *, single_shot: bool) -> QTimer:
        """The lazily created timer *name*, firing ``_on_remaining_tick``."""
        timer = getattr(self, name, None)
        if timer is None:
            timer = QTimer(self)
            timer.setInterval(REMAINING_REFRESH_MS)
            timer.setSingleShot(single_shot)
            timer.timeout.connect(self._on_remaining_tick)
            setattr(self, name, timer)
        return timer

    def _track_remaining_while_syncing(self) -> None:
        """Re-render the bar every second while bytes move.

        Progress samples do not re-render the bar, so without this tick the
        amount left and the estimate would only move when a file completes.
        """
        timer = self._remaining_timer_obj("_remaining_ticker", single_shot=False)
        if self._activity == "syncing" or self._live_transfer:
            timer.start()
        else:
            timer.stop()

    def _set_live_transfer(self, live: bool) -> None:
        """Track whether rows are in flight, whatever moves them.

        The engine's ``activity`` covers whole cycles only: a live change, or a
        peer pulling from this device, moves bytes outside one.
        """
        if live == self._live_transfer:
            return
        self._live_transfer = live
        self._track_remaining_while_syncing()
        self._render_sync_state()

    def _on_remaining_tick(self) -> None:
        self._remaining_at = None
        if self._live_transfer:
            self._set_live_transfer(self._transfer_in_flight())
        self._render_sync_state()

    def _remaining_transfer_text(self) -> str:
        """``"1.2 GB left · about 6m"`` for the pending transfers, or ``""``.

        Deriving it scans every row of the share, and the bar re-renders on
        every completed transfer (whatever the engine's activity, a serving
        master included): at most one scan per ``REMAINING_REFRESH_MS``. A
        render inside that window reuses the last text and arms one deferred
        re-render, so the value shown is never older than the window.
        """
        now = time.monotonic()
        cached = getattr(self, "_remaining_text", None)
        derived_at = getattr(self, "_remaining_at", None)
        if (
            cached is not None
            and derived_at is not None
            and now - derived_at < REMAINING_REFRESH_MS / 1000
        ):
            throttle = self._remaining_timer_obj("_remaining_throttle", single_shot=True)
            if not throttle.isActive():
                throttle.start()
            return cached
        self._remaining_at = now
        self._remaining_text = text = self._derive_remaining_text()
        return text

    def _derive_remaining_text(self) -> str:
        remaining, eta = self._file_panel.table.pending_transfer_totals()
        if remaining <= 0:
            return ""
        size = format_bytes(int(remaining))
        if eta is None:
            return tr("sync.state.remaining").format(size=size)
        return tr("sync.state.remaining_eta").format(size=size, time=format_eta(eta))

    def _on_connected_refresh(self) -> None:
        """Refresh the file list after a connect, with a one-off catch-up.

        The realtime channel is opened only after the initial sync, so peer
        changes made meanwhile (e.g. a remote delete) were not delivered. On the
        first connect of a p2p run, mark them with a preview and run one real
        cycle now instead of waiting for the periodic resync. Later reconnects
        only refresh the preview.

        The catch-up is credited only when the preview answers
        (``_on_preview_ended``): a command the client never consumed (e.g. a
        master whose role has no stdin reader) must not burn the one-shot.
        """
        if self._plan_dialog_open:
            # The user is deciding on a plan: an automatic refresh behind the
            # modal would supersede it. The next connect/resync refreshes.
            return
        if self._p2p_enabled and not self._initial_reconcile_done:
            self._pending_initial_reconcile = True
            self._engine.preview()
            self._engine.sync()
        else:
            self._engine.preview()

    # ── Sync state (link status ≠ file-set state) ────────────────────────

    def _set_sync_state(
        self, state: str, downloads: int = 0, uploads: int = 0, others: int = 0
    ) -> None:
        """Remember the file-set state and render it in the bottom bar.

        States: ``idle`` (no run/no link), ``checking`` (a preview is running),
        ``no_devices`` (nothing to compare against), ``in_sync``, ``pending``
        (downloads/uploads) and ``pending_other`` (only deletes/renames). A state
        that says more than a stale verdict (no run, no link) drops the notice: the
        bar cannot show both, and "Offline" already implies the last known rows.
        """
        self._sync_state = (state, downloads, uploads, others)
        if state in _STALE_SUPERSEDED_STATES:
            self._stale_notice = None
        self._render_sync_state()

    def _set_stale_notice(self, reason: str, **params: object) -> None:
        """Report the file list as out of date, short in the bar, detailed in the tooltip.

        ``reason`` selects both wordings (``_STALE_LABEL_KEYS`` /
        ``_STALE_DETAIL_KEYS``) and ``params`` fill their placeholders; storing
        the reason instead of a rendered string keeps a language change working.
        """
        self._stale_notice = (reason, dict(params))
        self._render_sync_state()

    def _clear_stale_notice(self) -> None:
        """Drop the out-of-date notice (a comparison answered or the share changed)."""
        if self._stale_notice is None:
            return
        self._stale_notice = None
        self._render_sync_state()

    @staticmethod
    def _stale_text(key: str, params: dict[str, object]) -> str:
        count = params.get("count")
        text = tr(key, count) if isinstance(count, int) else tr(key)
        for name, value in params.items():
            text = text.replace(f"{{{name}}}", str(value))
        return text

    def _mark_files_verified(self) -> None:
        """A comparison answered: stamp the rows and drop any out-of-date notice."""
        self._file_panel.mark_verified()
        self._clear_stale_notice()

    def _render_sync_state(self) -> None:
        """Render the remembered sync state with the active language."""
        label = self._sync_state_label
        state, downloads, uploads, others = self._sync_state
        notice = self._stale_notice
        if notice is not None:
            # The notice names why the list cannot be trusted right now; it is
            # what the user needs from the bar, and the state stays in the tooltip.
            text = self._stale_text(_STALE_LABEL_KEYS[notice[0]], notice[1])
        elif state == "pending":
            # Only the directions that have work: "0 to download" is noise.
            parts = [
                tr(key, count)
                for key, count in (
                    ("sync.state.pending_download", downloads),
                    ("sync.state.pending_upload", uploads),
                )
                if count
            ]
            remaining = self._remaining_transfer_text()
            if remaining:
                parts.append(remaining)
            text = " · ".join(parts)
        elif state == "pending_other":
            text = tr("sync.state.pending_other", others)
        elif state == "idle":
            # Nothing to report: the status beside it already says why.
            text = ""
        elif state == "in_sync" and self._live_transfer:
            # The last comparison's verdict is outdated by the bytes moving now.
            text = " · ".join(
                part
                for part in (tr("status.transferring"), self._remaining_transfer_text())
                if part
            )
        else:
            text = tr(f"sync.state.{state}")
        # The busy glyph tracks work in progress on either axis: a comparison this
        # window asked for, or the data movement the engine reports. It is not
        # bound to the ``checking`` state, which is also the resting "waiting for
        # a file-set answer" (a link that came up, an inventory still missing) and
        # not work happening now. Buffered through ``BusyText`` so a fast
        # comparison never flickers. A notice is a resting verdict, so it never
        # animates.
        self._sync_busy.set_text(text)
        if notice is None and (
            self._activity == "syncing"
            or self._live_transfer
            or (self._comparison_in_flight and state == "checking")
        ):
            self._sync_busy.start()
        else:
            self._sync_busy.stop()
        self._apply_stale_level(label, notice)
        # The bar is also the comparison's entry point: a state that names pending
        # work invites the click that shows the plan (see ``eventFilter``).
        clickable = state in ("pending", "pending_other") and self._can_preview_changes()
        label.setCursor(
            Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor
        )
        tooltip = self._sync_state_tooltip()
        if clickable:
            tooltip = f"{tooltip}\n{tr('tip.sync_state_click')}"
        label.setToolTip(tooltip)

    @staticmethod
    def _apply_stale_level(label, notice: tuple[str, dict[str, object]] | None) -> None:
        """Tint the label only for the reasons that need attention.

        The colour comes from the theme (``QLabel#syncStateLabel[stale="warning"]``),
        so light and dark stay correct; re-polishing is what makes Qt re-evaluate
        a dynamic-property selector after the value changes.
        """
        level = "warning" if notice is not None and notice[0] in _STALE_WARNING_REASONS else ""
        if label.property("stale") == level:
            return
        label.setProperty("stale", level)
        style = label.style()
        style.unpolish(label)
        style.polish(label)

    def _sync_state_tooltip(self) -> str:
        """Explain the state, with one line per device on a serving pass.

        The bar answers "is every device converged?" with the device furthest
        behind, so the detail names the devices instead of hiding them behind a
        union count. Labels are resolved through the roster (self/serving marks,
        duplicate disambiguation) and bounded by ``ROSTER_DISPLAY_CAP``. An
        out-of-date notice opens the tooltip with its full wording and the moment
        the shown rows were last compared.
        """
        lines: list[str] = []
        notice = self._stale_notice
        if notice is not None:
            lines.append(self._stale_text(_STALE_DETAIL_KEYS[notice[0]], notice[1]))
            verified_at = self._file_panel.last_verified_at
            if verified_at:
                lines.append(trf("tip.stale_suffix", time=format_absolute(verified_at)))
        lines.append(tr("tip.sync_state"))
        if self._pending_inventory is not None:
            published, expected = self._pending_inventory
            lines.append(f"{tr('label.peers')} {published}/{expected}")
        if self._device_stats:
            stats = dict(self._device_stats)
            ordered = sorted(stats, key=lambda cid: (-(stats[cid][0] + stats[cid][1]), cid))
            shown, hidden = self._cap_roster_rows(ordered, stats)
            names = self._roster_names()
            for cid in shown:
                here, there, _held = stats[cid]
                name = names.get(cid) or device_label(cid, None)
                lines.append(f"{name}  ↓ {here} · ↑ {there}")
            if hidden:
                lines.append(trf("roster.more", count=hidden))
        return "\n".join(lines)

    def _roster_names(self) -> dict[str, str]:
        """Resolve every roster device's display label for the tooltips."""
        devices = self._group_devices
        labels = {cid: device_label(cid, device.get("label")) for cid, device in devices.items()}
        counts = Counter(label.casefold() for label in labels.values())
        names: dict[str, str] = {}
        for cid, label in labels.items():
            base = device_label(cid, label, ambiguous=counts[label.casefold()] > 1)
            marks = []
            if cid == self._self_cid:
                marks.append(tr("state.this_device"))
            if cid == self._presence_authority_cid:
                marks.append(tr("state.serving"))
            if marks:
                base = f"{base} ({', '.join(marks)})"
            names[cid] = base
        return names

    def _cap_roster_rows(
        self, ordered: list[str], stats: dict[str, tuple[int, int, int]]
    ) -> tuple[list[str], int]:
        """Apply ``ROSTER_DISPLAY_CAP`` while keeping self and serving visible."""
        if len(ordered) <= ROSTER_DISPLAY_CAP:
            return ordered, 0
        keep = ordered[:ROSTER_DISPLAY_CAP]
        for protected in (self._self_cid, self._presence_authority_cid):
            if protected and protected in stats and protected not in keep:
                keep[-1] = protected
        keep = sorted(set(keep), key=ordered.index)
        return keep, len(ordered) - len(keep)

    def _roster_ordered(self) -> list[str]:
        """Order roster CIDs: self, serving, connected, discovered, offline."""
        connection_rank = {"connected": 0, "discovered": 2, "offline": 3}

        def key(cid: str) -> tuple[int, str, str]:
            if cid == self._self_cid:
                rank = -2
            elif cid == self._presence_authority_cid:
                rank = -1
            else:
                rank = connection_rank.get(str(self._group_devices[cid].get("connection")), 1)
            label = device_label(cid, self._group_devices[cid].get("label"))
            return (rank, label.casefold(), cid)

        return sorted(self._group_devices, key=key)

    def _sync_state_after_preview(self) -> tuple[str, int, int, int]:
        """Derive the file-set state from the comparison counters just collected.

        A comparison that classified nothing while the table has rows is not "in
        sync": the other device has not published what it holds yet (the serving
        device answers ``status_pass_start``/``status_pass_end`` only), so the
        answer is still pending.
        """
        stats = self._preview_stats
        downloads = stats.to_download
        uploads = stats.to_upload
        others = stats.to_delete + stats.to_rename
        if downloads or uploads:
            return "pending", downloads, uploads, others
        if others:
            return "pending_other", 0, 0, others
        if self._p2p_enabled and self._peers_total == 1:
            # Alone in the group: an empty answer is the absence of a peer, not
            # a share that is already in sync (a failed preview classifies nothing).
            return "no_devices", 0, 0, 0
        if stats.synced or self._file_panel.table.model().rowCount() == 0:
            return "in_sync", 0, 0, 0
        if self._sync_state[0] in ("no_devices", "waiting_inventory", "offline"):
            # Keep the honest waiting/stale state: a burst that classified
            # nothing is not evidence of being in sync.
            return self._sync_state
        return "checking", 0, 0, 0

    # ── Info banner ──────────────────────────────────────────────────────

    @Slot(int, int)
    def _on_folder_size(self, local_bytes: int, total_bytes: int) -> None:
        """Show the client-provided local/sync-set totals while the engine runs."""
        self._share_local_bytes = local_bytes
        self._share_total_bytes = total_bytes
        self._render_share_size()

    @Slot(int, int)
    def _on_peers(self, connected: int, total: int) -> None:
        """Server-mode counters (the P2P roster uses ``_on_group_presence``)."""
        self._peers_label.setText(f"{connected}/{total}")
        self._apply_peer_group_counts(connected, total)

    def _sync_group_devices(self) -> None:
        """Tell the table how many devices fetch from this one."""
        serving = self._p2p_enabled and self._is_master is True
        view = self._group_roster
        ignoring = sum(
            view is None
            or (cid in view.devices and view.devices[cid].connection is ConnectionState.CONNECTED)
            for cid in self._send_only_devices
        )
        fetching = self._peers_connected - 1 - ignoring
        self._file_panel.table.set_group_devices(fetching if serving else 0)

    def _apply_peer_group_counts(self, connected: int, total: int) -> None:
        # Presence includes this device: 1 means nothing to compare against.
        self._peers_total = total
        self._peers_connected = connected
        self._sync_group_devices()
        banner = getattr(self, "_temporary_banner", None)
        if banner is not None and getattr(self, "_temporary_session", None) is not None:
            banner.set_participants(max(connected, 0))
        if self._p2p_enabled:
            if total <= 1:
                # Alone in the group: there is no file set to compare against —
                # unless bytes are moving, which proves the peer is there even
                # before its WebSocket count converges.
                if self._transfer_in_flight():
                    self._deferred_peers = (connected, total)
                elif not self._link_down:
                    self._set_sync_state("no_devices")
            elif self._sync_state[0] == "no_devices" and not self._link_down:
                # A device joined: wait for its inventory before claiming one.
                self._set_sync_state("checking")
        if self._notifier:
            self._notify_peer_joined(connected, total)
        # Scoped op in progress: surface how many other devices are in reach.
        if self._selection_sync_active and total > 1:
            self._show_info_banner(
                tr("sync.sel_peers_fmt", total - 1),
                auto_hide_ms=0,
                kind="progress",
            )

    def _render_group_roster(self, view: GroupRosterView) -> None:
        """Render the typed P2P roster; stale rows stay consultable, not fresh."""
        if view.state == "current":
            self._peers_label.setText(f"{view.connected}/{view.known}")
        else:
            # Never show an old N/M as if it were current.
            self._peers_label.setText("—")
        self._peers_total = view.known
        self._peers_connected = view.connected
        self._sync_group_devices()
        rows: list[str] = []
        if view.devices:
            names = self._roster_names()
            ordered = self._roster_ordered()
            shown, hidden = self._cap_roster_rows(ordered, dict.fromkeys(ordered, (0, 0, 0)))
            rows = [f"{names[cid]} · {_device_state_label(view.devices[cid])}" for cid in shown]
            if hidden:
                rows.append(trf("roster.more", count=hidden))
        if view.state == "current":
            self._peers_label.setToolTip("\n".join(rows))
        elif view.state == "stale":
            header = tr("roster.stale_tip")
            self._peers_label.setToolTip("\n".join([header, *rows]) if rows else header)
        else:
            self._peers_label.setToolTip(tr("roster.unavailable_tip"))

    def _mark_group_roster_stale(self) -> None:
        """Label the last known roster as not current instead of silently fresh."""
        view = self._group_roster
        if view is not None:
            stale = view.with_state("stale")
            self._group_roster = stale
            self._render_group_roster(stale)
        else:
            self._peers_label.setText("—")
            if self._p2p_enabled:
                self._peers_label.setToolTip(tr("roster.unavailable_tip"))
            else:
                self._peers_label.setToolTip("")
        # Last: the stale render above restores the old connected count.
        if getattr(self, "_temporary_session", None) is not None:
            self._on_temporary_roster_lost()

    @Slot(dict, str)
    def _on_group_presence(self, presence: dict, self_cid: str = "") -> None:
        """Render the authoritative P2P roster (server mode keeps peers_changed).

        The roster is the serving device's view of the group, so it is also the
        authority for "which serving stint is current": a new stint (an election
        re-elected someone) invalidates the last verified group view, and a
        membership change re-derives the waiting bar so a device admitted after
        the last pass keeps the group out of "in sync" until a new one confirms.
        """
        raw = presence.get("devices")
        if not isinstance(raw, list):
            return
        if self_cid:
            self._self_cid = self_cid
        try:
            view = GroupRosterView.from_presence(
                presence, self_cid=self._self_cid, received_at=time.monotonic()
            )
        except ValueError:
            return
        self._group_roster = view
        devices: dict[str, dict] = {
            device.cid: device.to_payload() for device in view.presence.devices
        }
        self._group_devices = devices
        connected = view.connected
        known = view.known

        authority_instance = str(presence.get("authority_instance") or "")
        previous_instance = self._presence_authority_instance
        previous_generation = self._presence_generation
        stint_changed = bool(previous_instance) and authority_instance != previous_instance
        # Always refresh the fingerprint (an ``or`` would skip it on a stint
        # change and fake a membership change on the next snapshot).
        membership_changed = self._roster_fingerprint_changed(devices)
        try:
            generation = int(presence.get("generation") or 0)
        except (TypeError, ValueError):
            generation = 0
        scope_changed = bool(previous_instance) and generation != previous_generation
        generation_changed = stint_changed or membership_changed or scope_changed
        self._presence_authority_cid = str(presence.get("authority_cid") or "")
        self._presence_authority_instance = authority_instance
        self._presence_generation = generation

        if stint_changed:
            # The previous serving stint's rows and verdicts no longer describe
            # this group; the new authority's pass must re-establish them.
            self._clear_serving_verdicts()
            if self._file_panel.has_verified_snapshot():
                self._set_stale_notice("authority")
        elif scope_changed or membership_changed:
            # Same authority, but its admitted publishers or membership changed:
            # the last verified rows no longer describe the current scope.
            self._clear_serving_verdicts()
            if not self._comparison_in_flight and self._file_panel.has_verified_snapshot():
                self._set_stale_notice("membership")

        self._apply_peer_group_counts(connected, known)
        self._render_group_roster(view)
        if getattr(self, "_temporary_session", None) is not None:
            self._on_temporary_peers(connected, known)
        if generation_changed:
            invalidated = (scope_changed or membership_changed) and not self._comparison_in_flight
            if (
                invalidated
                and self._peers_total > 1
                and not self._link_down
                and not self._roster_has_pending()
            ):
                # The last verified snapshot no longer covers this scope; wait
                # for the next completed pass instead of re-labelling it fresh.
                self._set_sync_state("checking")
            else:
                self._derive_roster_bar()
        elif not self._comparison_in_flight and not self._link_down and self._roster_has_pending():
            # A peer can go back to publishing its inventory without changing the
            # membership (e.g. it reconnected), so the wait is re-asserted on
            # every snapshot, not only when the group changed.
            self._set_sync_state("waiting_inventory")

    def _roster_fingerprint_changed(self, devices: dict[str, dict]) -> bool:
        """Whether connected membership changed since the last snapshot.

        Discovery-only and offline rows are hints, not admitted publishers:
        their churn must not invalidate a verified snapshot.
        """
        previous = self._roster_fingerprint
        current = frozenset(
            cid for cid, device in devices.items() if device.get("connection") == "connected"
        )
        self._roster_fingerprint = current
        return previous is not None and previous != current

    def _clear_serving_verdicts(self) -> None:
        """Forget the previous authority's per-device rows and waiting counts."""
        self._device_stats.clear()
        self._pending_inventory = None

    def _roster_has_pending(self) -> bool:
        """Whether a connected device still owes the roster its inventory."""
        return any(
            device.get("connection") == "connected"
            and str(device.get("inventory") or "") == "pending"
            for device in self._group_devices.values()
        )

    def _derive_roster_bar(self) -> None:
        """Re-derive the bar from the current roster outside a comparison.

        A pass in flight owns the bar, and a down link shows its own state. A
        device still publishing its inventory is a wait, not a verdict; anything
        else that the change invalidated is honestly "checking" until the next
        completed pass confirms it.
        """
        if self._comparison_in_flight or self._link_down:
            return
        if self._peers_total <= 1:
            self._set_sync_state("no_devices")
            return
        self._set_sync_state("waiting_inventory" if self._roster_has_pending() else "checking")

    def _notify_peer_joined(self, connected: int, total: int) -> None:
        """Announce a device appearing in the group, at most once per join.

        ``peers_changed`` also moves when an existing device connects or
        disconnects, and this device alone reads 1/1: notifying those turns
        routine churn into news. Only a larger group is worth a notification, and
        the watermark follows it back down so a device that returns is announced
        again.
        """
        if self._notifier is None:
            return
        previous = self._notified_peers_total
        self._notified_peers_total = max(1, total)
        if total > previous and total > 1:
            self._notifier.peer_joined(connected, total)

    @Slot(bool)
    def _on_master(self, is_master: bool) -> None:
        self._role_known = True
        self._is_master = is_master
        self._sync_group_devices()
        self._retranslate_role()
        if is_master and self._notifier:
            self._notifier.became_master()

    @Slot(str)
    def _on_group_detected(self, group: str) -> None:
        """Update the group label in the bottom bar and the remote label in the top bar."""
        if getattr(self, "_temporary_session", None) is not None:
            # The temporary header owns its identity; the engine's group is the
            # generated session bucket and must never replace the generic label.
            return
        self._group_label.setText(group)
        # Also update the remote label if p2p mode is active
        s = app_settings()
        if is_p2p_enabled(s):
            if group:
                self._remote_label.setText(group)
            else:
                self._remote_label.setText(tr("label.remote_p2p_no_group"))
            self._group_label.hide()

    def _refresh_transfer_labels(self) -> None:
        """Render the session sent/received counters (distinct files + bytes)."""
        st = self._engine.stats
        self._sent_label.setText(f"{st.files_sent} ({format_bytes(st.bytes_sent)})")
        self._recv_label.setText(f"{st.files_received} ({format_bytes(st.bytes_received)})")

    def _note_transfer_progress(self, direction: str) -> None:
        """Retire one plan item per completed transfer, so the label stays live.

        The file-set label is a snapshot taken at the comparison end, so nothing
        else re-computes it while files move: without this the pending counts
        stay at the plan for the whole transfer, and a comparison that left no
        verdict keeps reading "checking". A completed transfer retires the matching plan item;
        while the label still reads "checking" the counts are re-derived from the
        plan rows the table shows, because a file actually moving proves the peer
        is reconciled.
        """
        if direction not in ("↓", "↑"):
            return
        state, downloads, uploads, others = self._sync_state
        if state == "checking":
            downloads, uploads, others = self._pending_from_table()
            state = (
                "pending" if (downloads or uploads) else ("pending_other" if others else "in_sync")
            )
        elif state == "pending":
            if direction == "↓" and downloads > 0:
                downloads -= 1
            elif direction == "↑" and uploads > 0:
                uploads -= 1
            if not downloads and not uploads:
                state = "pending_other" if others else "in_sync"
        else:
            # Nothing to retire, but the transfer still ended: this is exactly
            # when the last in-flight row may settle, so the settlement must not
            # be skipped here (the counts are already exhausted and the state is
            # ``in_sync``, so no further completion would ever apply it).
            self._settle_deferred_link_state()
            return
        self._set_sync_state(state, downloads, uploads, others)
        self._settle_deferred_link_state()

    def _settle_deferred_link_state(self) -> None:
        """Apply the link facts held back while bytes were moving.

        Called on every completed transfer: once the last in-flight row settles
        there is no longer a transfer to justify hiding them, so the bar returns
        to telling the truth about the link (a lost connection, or a lone
        device). Only then — applying them earlier would replace the transfer
        state with "no device" again.
        """
        in_flight = self._transfer_in_flight()
        self._set_live_transfer(in_flight)
        if in_flight:
            return
        if self._shown_status == "transferring":
            self._render_status_label()
        deferred_status = self._deferred_link_status
        deferred_peers = self._deferred_peers
        self._deferred_link_status = None
        self._deferred_peers = None
        if deferred_status is not None:
            self._mark_group_roster_stale()
            # Same rules as the live transition: a master at rest is not
            # offline, and a loss that is still inside its confirmation window
            # is not announced by the bar either.
            if not self._link_is_resting() and not self._link_loss_pending:
                self._set_sync_state("offline" if self._ever_connected else "idle")
        if deferred_peers is not None:
            connected, total = deferred_peers
            self._peers_label.setText(f"{connected}/{total}")
            if total <= 1 and not self._link_down:
                self._set_sync_state("no_devices")

    def _transfer_in_flight(self) -> bool:
        """True while the engine is moving bytes (not merely planning them).

        Only the in-flight statuses count: a planned ``TO_*`` row belongs to a
        comparison, and suppressing the link state for one would make the bar
        lie during a preview. A busy row is what justifies keeping the last
        device count instead of replacing it with "no device".
        """
        return any(
            transfer.status in IN_FLIGHT_STATUSES
            for transfer in self._file_panel.table._transfers.values()
        )

    def _link_is_resting(self) -> bool:
        """True when a serving p2p master has no peer — its normal idle state.

        Only a master is presumed to keep waiting: a slave or a server-mode
        client holds one link it must keep, so silence from it is a loss. The
        role is elected after start, so before it is known no endpoint can be
        called at rest.
        """
        return bool(self._p2p_enabled and self._is_master is True and self._engine.is_running)

    def _start_link_loss_confirm(self) -> None:
        """Suspect a loss and give the link ``LINK_LOSS_CONFIRM_MS`` to recover.

        One window per outage, never one per event: the client repeats the
        negative status (``waiting``, then the terminal ``disconnected``) and
        re-arming on each of them would push the announcement out indefinitely.
        """
        if self._link_loss_pending or self._user_stopped:
            return
        self._link_loss_pending = True
        self._render_connection_badge()
        self._link_loss_timer.start(LINK_LOSS_CONFIRM_MS)

    def _cancel_link_loss_confirm(self) -> None:
        """Retract a suspected loss: the link answered, or it was never a loss."""
        self._link_loss_timer.stop()
        if not self._link_loss_pending:
            return
        self._link_loss_pending = False
        self._render_connection_badge()

    def _on_link_loss_confirmed(self) -> None:
        """Announce the loss the link did not recover from within the window."""
        if not self._link_loss_pending:
            # The link answered (or the run ended) before the timer did: a late
            # timeout must not announce a loss that no longer exists.
            return
        self._link_loss_pending = False
        self._render_connection_badge()
        # While rows are in flight the bar keeps the transfer on screen: the
        # deferred link state applies the outcome when the last one settles.
        if not self._transfer_in_flight():
            self._set_sync_state("offline" if self._ever_connected else "idle")
        if self._link_lost_notified or self._user_stopped:
            return
        self._link_lost_notified = True
        self._notify_warning(tr("notif.connection_lost"), tr("notif.connection_lost_msg"))

    def _pending_from_table(self) -> tuple[int, int, int]:
        """Plan rows the table still shows as pending: (downloads, uploads, others)."""
        transfers = self._file_panel.table._transfers.values()
        downloads = sum(
            1
            for f in transfers
            if f.status in (TransferStatus.TO_DOWNLOAD, TransferStatus.DOWNLOADING)
        )
        uploads = sum(
            1 for f in transfers if f.status in (TransferStatus.TO_UPLOAD, TransferStatus.UPLOADING)
        )
        others = sum(
            1 for f in transfers if f.status in (TransferStatus.TO_DELETE, TransferStatus.TO_RENAME)
        )
        return downloads, uploads, others

    def _rel_path(self, path: str) -> str:
        """Map a client-reported absolute path onto the table's relative key."""
        normalized = path.replace("\\", "/")
        base = self._local_path.replace("\\", "/").rstrip("/")
        if base and normalized.startswith(base + "/"):
            return normalized[len(base) + 1 :]
        if base and normalized == base:
            return ""
        # Outside the share the table keeps the raw key it was handed (an
        # absolute path from a test or a foreign event); only the relative path
        # under the share uses the canonical forward-slash form.
        return path

    @Slot(str, str, int, str)
    def _on_file_transferred(
        self, direction: str, filename: str, size: int, transfer_id: str = ""
    ) -> None:
        self._refresh_transfer_labels()
        rel_path = self._rel_path(filename)
        if direction == "↑" and not self._file_panel.table.complete_attempt(rel_path, transfer_id):
            # Another device still needs the file: neither the row nor the plan
            # item behind it is done.
            if not self._file_panel.table.has_failed_attempt(rel_path):
                self._problems.resolve_failure(rel_path)
            self._settle_deferred_link_state()
            return
        self._file_panel.table.note_transfer_completed(transfer_id)
        # A success on this path settles whatever failed on it: the problem is a
        # state, and the state no longer holds.
        self._problems.resolve_failure(rel_path)
        # Read the current mtime (and the size, when the event omits it) from disk.
        mtime = 0.0
        if direction in ("↓", "↑") and self._local_path:
            try:
                st = os.stat(os.path.join(self._local_path, rel_path))
                mtime = st.st_mtime
                if size <= 0:
                    size = st.st_size
            except OSError:
                pass
        holders, devices = self._file_panel.table.coverage_after(rel_path, sent=direction == "↑")
        # Update file panel with actual transfer
        if direction == "↓":
            if self._notifier:
                # Buffered, not announced per file: a burst of downloads leaves
                # as one notification (``NotificationManager.flush``).
                self._notifier.file_downloaded(rel_path or filename)
            self._file_panel.update_file_status(
                rel_path,
                "synced",
                size=size,
                mtime=mtime,
                holders=holders,
                devices=devices,
            )
        elif direction == "↑":
            self._file_panel.update_file_status(
                rel_path,
                "synced",
                size=size,
                mtime=mtime,
                holders=holders,
                devices=devices,
            )
        elif direction == "✕":
            # File was deleted - show briefly then remove
            self._file_panel.mark_deleted(rel_path)
        if direction in ("↓", "↑") and self._comparison_in_flight:
            # The comparison still running may hold a plan for this path from
            # before it settled; the terminal event is the newer fact.
            self._settled_during_comparison.add(rel_path)
        # The row above is already settled, so the live backlog the label derives
        # never counts the file that just completed.
        self._note_transfer_progress(direction)

    @Slot(str, int, int, str, str, str)
    def _on_file_progress(
        self,
        filepath: str,
        bytes_transferred: int,
        total_bytes: int,
        op: str,
        peer_cid: str = "",
        transfer_id: str = "",
    ) -> None:
        """Handle real-time file transfer progress updates."""
        rel = self._rel_path(filepath)
        self._file_panel.update_transfer_progress(
            rel, bytes_transferred, total_bytes, op, transfer_id, peer_cid
        )
        if not self._live_transfer and self._file_panel.table.is_in_flight(rel):
            self._set_live_transfer(True)
        if self._shown_status != "transferring" and self._link_status in _LINK_PENDING_STATUSES:
            self._refresh_status_label()

    @Slot(str, str)
    def _on_file_renamed(self, old_path: str, new_path: str) -> None:
        """Handle a file rename event from the engine."""
        base_path = self._local_path
        old_rel = old_path
        new_rel = new_path
        if base_path:
            if old_path.startswith(base_path):
                old_rel = old_path[len(base_path) :].lstrip("/\\")
            if new_path.startswith(base_path):
                new_rel = new_path[len(base_path) :].lstrip("/\\")
        # Read the mtime from the filesystem: the destination once the rename
        # has landed, otherwise the source (the event can arrive just before the
        # local rename is applied).
        mtime = 0.0
        if base_path:
            for candidate in (new_rel, old_rel):
                try:
                    mtime = os.stat(os.path.join(base_path, candidate)).st_mtime
                    break
                except OSError:
                    continue
        self._file_panel.rename_file(
            old_rel,
            new_rel,
            mtime=mtime,
        )
        # A rename can merge two tracked paths into one, changing the distinct
        # file count even though no bytes moved.
        self._refresh_transfer_labels()

    @Slot(str)
    def _on_directory_created(self, dirpath: str) -> None:
        """Handle a directory creation event from the engine."""
        self._on_directory_status(dirpath, "synced")

    @Slot(str, str, str)
    def _on_directory_status(self, dirpath: str, status: str, comparison_id: str = "") -> None:
        """Render the engine's verdict for a directory on its folder row.

        An empty directory is synchronised as its internal ``.hsynckeep``
        sentinel, which never becomes a file row, so the engine reports the
        directory itself (``dir_status``): both for a directory it created
        from a remote event and for one already in sync.

        During a comparison the verdict is buffered with the per-file ones, so a
        passing classification cannot make the row flicker; the live event that
        creates a directory outside a pass is applied at once. A scoped row from
        another comparison is discarded by its id.
        """
        if not self._comparison_is_current(comparison_id):
            return
        base_path = self._local_path
        rel_path = dirpath
        if base_path and dirpath.startswith(base_path):
            rel_path = dirpath[len(base_path) :].lstrip("/\\")
        # Folder entries use a trailing slash as their key; normalize so the
        # sync status updates the same row instead of creating a file-like key.
        dir_key = rel_path.strip("/\\").replace("\\", "/")
        if not dir_key:
            return
        if self._comparison_in_flight:
            # The mtime is read when the buffer is flushed (``_flush_verdicts``),
            # against the settled tree, not mid-classification.
            self._buffer_verdict(dir_key + "/", (status, 0, -1, -1, 0))
            if status == "synced":
                self._settled_during_comparison.add(dir_key + "/")
            return
        # Read directory metadata from filesystem
        mtime = 0.0
        if base_path:
            try:
                full = os.path.join(base_path, rel_path)
                mtime = os.stat(full).st_mtime
            except OSError:
                pass
        self._file_panel.update_file_status(
            dir_key + "/",
            status,
            size=0,
            mtime=mtime,
        )

    def _peer_text(self, cid: str, name: str) -> str:
        """The short text for a peer named by an event, told apart like in the roster."""
        cleaned = clean_device_name(name).casefold()
        shared = any(
            other != cid and clean_device_name(device.get("label")).casefold() == cleaned
            for other, device in self._group_devices.items()
        )
        return device_label(cid, name, ambiguous=shared)

    @Slot(str, str, str, str)
    def _on_master_conflict(
        self, conflict_type: str, peer_cid: str, peer_address: str, peer_name: str = ""
    ) -> None:
        """Handle a prefer_master conflict or takeover notification.

        A ``takeover`` means the peer is configured to prefer the primary role
        and this device is not, so the handover is the expected election
        outcome: it is logged but does not raise a warning (the new role is
        shown in the status bar). Only a genuine two-prefer_master conflict
        (``conflict_lost`` / ``conflict_won``) is surfaced as a warning.
        """
        device = self._peer_text(peer_cid, peer_name)
        if conflict_type == "conflict_lost":
            msg = trf("notif.master_conflict_lost", device=device, ip=peer_address)
        elif conflict_type == "conflict_won":
            msg = trf("notif.master_conflict_won", device=device, ip=peer_address)
        else:  # takeover by a peer that prefers the primary role
            msg = trf("notif.master_takeover", device=device, ip=peer_address)
            # The handover settles the contest: a conflict problem (if one was
            # reported) no longer holds.
            self._problems.clear_warning("master_conflict")
            self._append_desktop_log("INFO", msg)
            return
        self._problems.record_warning("master_conflict", tr("notif.master_conflict_title"), msg)
        self._notify_warning(tr("notif.master_conflict_title"), msg)
        self._append_desktop_log("WARNING", msg)

    @Slot(str, str, str, str)
    def _on_transfer_failed(
        self, op: str, filepath: str, message: str, transfer_id: str = ""
    ) -> None:
        """Surface a per-file transfer that gave up after retries.

        A failure is a state, not a moment: it is recorded in the problems badge
        by path — so the user can tell *which* file — and it clears itself when
        that path transfers or when the cycle reports nothing left to move. The
        toast only announces it, so it auto-hides instead of parking on screen.
        """
        arrow = "↑" if op == "upload" else "↓"
        self._append_desktop_log("ERROR", f"{arrow} {filepath}: {message}")
        # The row would otherwise keep showing an in-flight progress bar.
        rel_path = self._rel_path(filepath)
        self._file_panel.mark_failed(rel_path, transfer_id)
        # A failed row leaves the in-flight set just like a completed one, so it
        # may be the last one: apply the link facts held back during the transfer.
        self._settle_deferred_link_state()
        # One system notification per burst: a failing cycle can give up on many
        # files at once, and the badge and the toast already carry the count and
        # the names.
        first_of_burst = self._problems.failure_count == 0
        self._problems.record_failure(rel_path, message)
        if not self._selection_sync_active:
            self._show_info_banner(
                tr("notif.transfers_failed", self._problems.failure_count),
                kind="error",
                title=tr("notif.error"),
            )
        if self._notifier and first_of_burst:
            # The per-file cause is the client's technical sentence: it stays in
            # the log and the badge tooltip, while the interruption itself says
            # what happened in the user's language.
            self._notifier.error(
                tr("notif.error"),
                trf("notif.transfer_failed_msg", file=rel_path),
            )

    @Slot(str, str, int, float, str)
    def _on_transfer_deferred(
        self,
        op: str,
        filepath: str,
        attempts: int,
        retry_in: float,
        transfer_id: str = "",
    ) -> None:
        """Surface a transfer that stopped short of the version it listed.

        The path ends as *waiting*, not as a failure: the source is still writing
        the file, so the client parked it and retries once it settles. Nothing
        here is actionable, so the row leaves the in-flight set with a waiting
        status, the fact is logged at WARNING, and neither the problems badge nor
        a notification is raised — only a streak that spends its retry budget
        escalates, and it arrives through :meth:`_on_transfer_failed`.
        """
        if op == "upload":
            # Another device was fetching a version this one just replaced: it
            # comes back for the new one, so there is nothing to warn about.
            rel_path = self._rel_path(filepath)
            self._append_desktop_log("INFO", f"↑ {filepath}: changed while it was being sent")
            self._file_panel.table.postpone_attempt(rel_path, transfer_id)
            self._settle_deferred_link_state()
            return
        arrow = "↓"
        self._append_desktop_log(
            "WARNING",
            f"{arrow} {filepath}: the remote copy changed, retrying in {retry_in:g}s "
            f"(attempt {attempts})",
        )
        # The row would otherwise keep showing an in-flight progress bar.
        rel_path = self._rel_path(filepath)
        self._file_panel.mark_deferred(rel_path)
        # A row that stops moving leaves the in-flight set just like a completed
        # one, so it may be the last: apply the held-back link facts.
        self._settle_deferred_link_state()

    @Slot(str, int, int, str)
    def _on_sync_paused(self, reason: str, deletes: int, _local: int, side: str) -> None:
        """Surface the mass-deletion guard pausing the delete phase.

        The pause is a state that repeats every cycle, so it is recorded as a
        problem (and clears itself on the first cycle that completes without
        pausing) instead of only flashing a toast.

        The two sides are different conditions with different remedies: the
        incoming one skips *this* device's deletions until the limits allow them,
        while the outgoing one stops the cycle because the folder looks like it
        lost its content — the only fix is the operator saying that the removal
        was intentional. They get their own keys so the badge can offer that
        confirmation for the outgoing one alone.
        """
        outgoing = side == "remote"
        msg_key = "notif.sync_paused_remote_msg" if outgoing else "notif.sync_paused_msg"
        msg = tr(msg_key, deletes).replace("{reason}", reason)
        self._guard_paused_this_cycle = True
        if outgoing:
            # Only the outgoing pause is confirmed, so only its count is kept: an
            # incoming pause must not rewrite the number the dialog will show.
            self._guard_pause_deletes = deletes
        self._problems.record_warning(
            "deletion_guard_outgoing" if outgoing else "deletion_guard",
            tr("notif.sync_paused_title"),
            msg,
        )
        self._notify_warning(tr("notif.sync_paused_title"), msg)
        self._append_desktop_log("WARNING", msg)

    @Slot(str, str, str)
    def _on_security_rejected(self, op: str, path: str, message: str) -> None:
        """Surface a refusal by the client's security guards.

        Most refusals are an unsafe remote path. With ``op == "connect"`` the
        client refused a device instead (a primary without HTTPS and a
        certificate fingerprint, ``[INSECURE MASTER]``) and ``path`` carries
        that device's ID.
        """
        if op == _SECURITY_OP_CONNECT:
            title = tr("notif.insecure_device_title")
            msg = trf("notif.insecure_device_msg", device=path or "?")
        else:
            title = tr("notif.security_rejected_title")
            msg = trf("notif.security_rejected_msg", path=path or "?")
        self._notify_warning(title, msg)
        detail = f" ({op}: {message})" if message else f" ({op})"
        self._append_desktop_log("WARNING", f"{msg}{detail}")

    @Slot(str, str)
    def _on_no_master_warning(self, _detail: str, reason: str = "") -> None:
        """Handle the [NO MASTER] warning (no node will serve files).

        The share has no device to serve it: a state that repeats while it holds,
        so it is recorded as a problem and the client retracts it (with
        ``warning_cleared``) as soon as an election gives the group a primary.

        ``reason`` separates "nobody else is running" from "everyone refuses the
        role": the first needs the other device started, the second needs
        ``--never-master`` lifted on one of them.
        """
        key = "notif.no_master_msg_no_peers" if reason == "no_peers" else "notif.no_master_msg"
        msg = tr(key)
        self._problems.record_warning("master", tr("notif.no_master_title"), msg)
        self._notify_warning(tr("notif.no_master_title"), msg)
        self._append_desktop_log("WARNING", msg)

    def _on_no_peers(self, _message: str) -> None:
        """A p2p one-shot aborted with no peer: the scoped op has no target."""
        self._set_sync_state("no_devices")
        self._conn_reason_override = "no_peers"
        self._render_connection_badge()
        if self._selection_sync_active:
            self._finish_selection_sync("no_devices")

    @Slot(dict)
    def _on_sync_completed(self, counters: dict | None = None) -> None:
        """Finish a scoped Send/Receive with the counters the engine reported.

        The engine is the single source of truth for what the cycle did: use its
        per-action counters instead of inferring the result from the event stream.
        """
        payload = counters or {}
        failed = int(payload.get("failed", 0) or 0)
        # A completed cycle is the last synchronization: stamp when it ran and
        # whether it worked, with the engine's own counters, so the bar, the
        # details card and the tray all report the same verdict.
        self._record_cycle_outcome(failed=failed, conflicts=int(payload.get("conflicts", 0) or 0))
        # A cycle that reports nothing failed leaves no failing transfer behind:
        # the engine's counters are the authoritative end-of-cycle verdict.
        if failed == 0:
            self._problems.clear_failures()
        # The deletion guard is a per-cycle verdict: the problem clears on the
        # first cycle that completes without pausing. Both sides are cleared —
        # each keeps its own key (see `_on_sync_paused`).
        if not self._guard_paused_this_cycle:
            self._problems.clear_warning("deletion_guard")
            self._problems.clear_warning("deletion_guard_outgoing")
            self._guard_pause_deletes = 0
        self._guard_paused_this_cycle = False
        # A cycle that ran proves the share exists on the server again.
        self._problems.clear_warning("share_missing")
        was_scoped = self._selection_sync_active
        if was_scoped and self._selection_sync_phase == "run":
            outcome, applied = _scoped_outcome(payload)
            send_report = None
            if "send_accepted" in payload or "send_ignored" in payload:
                send_report = (
                    int(payload.get("send_accepted", 0) or 0),
                    int(payload.get("send_ignored", 0) or 0),
                )
            self._finish_selection_sync(outcome, applied=applied, send_report=send_report)
        # The cycle just moved files: recompute the local size instead of keeping
        # the value the client reported before its transfers.
        self._file_panel.refresh_share_size()
        if not was_scoped and self._preview_run_to_stop:
            self._finish_preview_run(payload)
            return
        if not was_scoped and self._engine.is_running:
            self._mark_files_verified()
            # The cycle may have reconciled a path whose live rename/add event
            # was missed while the link was down (the scan then shows a stale
            # "Local"). Refresh the statuses so a file now present on both sides
            # reads "Synced" again instead of waiting for the next connect/manual
            # preview. Not while a plan dialog is open: that plan must stay the
            # one the user is deciding on.
            if not self._plan_dialog_open:
                self._engine.preview()

    def _finish_preview_run(self, payload: dict) -> None:
        """End the run an accepted "Preview changes" plan existed for.

        The run answered its question, so it returns to the stopped state instead
        of staying up as a daemon (which would also change how the next
        Preview/Start behaves, without the user asking for it). The verdict uses
        the wording of a scoped Send/Receive, so "applied N items" / "already up
        to date" reads identically.
        """
        self._preview_run_to_stop = False
        outcome, applied = _scoped_outcome(payload)
        self._stop_preview_run()
        if outcome == "failed":
            self._append_desktop_log("WARNING", tr("sync.sel_failed_msg"))
            self._report_result(tr("sync.sel_failed_msg"), success=False)
        elif outcome == "done":
            message = tr("preview_summary.summary_changes").format(count=applied)
            self._append_desktop_log("INFO", message)
            self._report_result(message)
        else:
            self._append_desktop_log("INFO", tr("preview.no_actions"))
            self._report_result(tr("preview.no_actions"), success=False)

    @Slot()
    def _on_files_added_on_disk(self) -> None:
        """Refresh the statuses when the scan finds paths outside the event flow.

        A remote rename/add event lost while the link was down leaves the new
        path created by the consistency scan as a stale "Local"; a preview
        classifies it (typically "Synced") within the scan interval instead of
        waiting for the periodic sync.

        The scan reports the whole batch, so a burst of missed renames is one
        call, not one per file. The cooldown caps the extra full scans too: a
        continuous stream of external renames cannot trigger one every 5 s.
        """
        if self._plan_dialog_open:
            # Leave the cooldown untouched so a later scan can still refresh once
            # the user has decided on the plan.
            return
        if not (
            self._engine.is_running
            and self._connected
            and self._p2p_enabled
            and not self._selection_sync_active
        ):
            return
        now = time.monotonic()
        if now - self._last_scan_preview_at < _SCAN_PREVIEW_COOLDOWN_S:
            return
        self._last_scan_preview_at = now
        self._engine.preview()

    @Slot(str, str, str)
    def _on_duplicate_identity(self, peer_cid: str, peer_address: str, peer_name: str = "") -> None:
        """Handle a duplicated device identity (cloned HSYNC_DEVICE_DIR).

        A cloned device identity keeps colliding until the user fixes the copy,
        and the client cannot observe that: the entry stays in the badge until
        the run ends (or the user dismisses it), which is what a problem needing
        action should do.
        """
        peer = peer_address or "?"
        msg = trf(
            "notif.duplicate_identity_msg", device=device_identity(peer_cid, peer_name), ip=peer
        )
        self._problems.record_warning(
            "duplicate_identity", tr("notif.duplicate_identity_title"), msg
        )
        self._notify_warning(tr("notif.duplicate_identity_title"), msg)
        self._append_desktop_log("WARNING", msg)

    @Slot(str, str)
    def _on_conflict_resolved(self, filepath: str, conflict_copy: str) -> None:
        """Handle a file conflict resolved by keeping the remote version."""
        msg = trf("notif.conflict_resolved_msg", file=filepath, conflict_copy=conflict_copy)
        if self._notifier:
            self._notifier.info(tr("notif.conflict_resolved_title"), msg)
        self._append_desktop_log("INFO", msg)

    # ── Trust refusal dialogs (SSH-style, no terminal) ──────────────────────

    @Slot(dict)
    def _on_preview_started(self, meta: dict | None = None) -> None:
        """Handle the start of the preview this window requested.

        A preview is the user's explicit action and wins over a serving pass that
        happens to overlap it: the pass buffer is abandoned, and its rows (which
        carry their own comparison id) are discarded instead of hijacking the
        preview's counters.
        """
        if self._comparison_in_flight:
            if self._comparison_kind == "pass":
                self._abandon_comparison()
            else:
                return
        self._begin_comparison("preview", meta)

    @Slot(dict)
    def _on_preview_ended(self, meta: dict | None = None) -> None:
        """Handle the end of the preview this window requested."""
        if not _comparison_matches(self, meta, "preview"):
            return
        outcome = str((meta or {}).get("outcome") or "complete")
        if outcome != "complete":
            # A failed/cancelled preview must not verify rows, clear the stale
            # banner or stamp the last check; drop its partial verdicts.
            self._comparison_errored = True
            was_dry_run = self._is_dry_run_preview and not self._selection_sync_active
            self._abandon_comparison()
            self._awaiting_preview_for_sync = False
            self._exit_preparing_plan_ui()
            if was_dry_run:
                # A start-intent dry-run has no plan to confirm and the client
                # parks waiting for SYNC: end the run instead of leaving the
                # engine alive and blocking the next Start.
                self._stop_preview_run()
            return
        self._append_desktop_log("INFO", "--- File status updated ---")
        self._finish_comparison()
        # The preview answered: it is now safe to credit the one-shot catch-up.
        if self._pending_initial_reconcile and not self._comparison_errored:
            self._pending_initial_reconcile = False
            self._initial_reconcile_done = True
        if self._awaiting_preview_for_sync:
            self._awaiting_preview_for_sync = False
            if not self._comparison_errored or self._is_dry_run_preview:
                self._show_preview_summary()
        else:
            self._exit_preparing_plan_ui()

    @Slot(dict)
    def _on_status_pass_started(self, meta: dict | None = None) -> None:
        """Handle a serving device's classification pass starting.

        A serving pass that overlaps another comparison does not own the
        comparison state; every row it emits is rejected by its differing
        ``comparison_id``.
        """
        if self._comparison_in_flight:
            return
        self._begin_comparison("pass", meta)

    @Slot(dict)
    def _on_status_pass_ended(self, meta: dict | None = None) -> None:
        """Close the serving pass, verifying only a current, complete pass."""
        if not _comparison_matches(self, meta, "pass"):
            return
        # Direct callers (and the pre-comparison tests) do not pass metadata;
        # the engine always provides the outcome. Treat a bare end as complete.
        if meta is None:
            meta = {"outcome": "complete"}
        outcome = str(meta.get("outcome") or "")
        if outcome != "complete":
            # Never publish partial rows: drop the buffer before choosing the
            # resting state, then re-apply the inventory detail the tooltip uses.
            self._abandon_comparison()
            missing = [str(cid) for cid in (meta or {}).get("missing_cids", []) if cid]
            if outcome == "awaiting_inventory":
                self._pending_inventory = _inventory_counts(meta)
                if not self._link_down:
                    self._set_sync_state("waiting_inventory")
                self._set_stale_notice("waiting", count=len(missing) or 1)
            elif outcome == "no_comparable_devices":
                # Nothing to compare against is a plain state, not a stale notice:
                # the bar already says "No devices" and the list holds no verdict
                # to invalidate.
                if not self._link_down:
                    self._set_sync_state("no_devices")
                self._clear_stale_notice()
            elif outcome == "cancelled":
                if not self._link_down:
                    self._set_sync_state("checking")
                self._set_stale_notice("cancelled")
            else:
                # A failed pass is not proof that no device is connected.
                if not self._link_down:
                    self._set_sync_state("checking" if self._peers_total > 1 else "no_devices")
                self._set_stale_notice("failed")
            return
        # A complete pass from a serving stint the roster has since superseded
        # cannot vouch for the share: discard its rows and wait for the new one.
        if self._pass_from_superseded_stint():
            self._abandon_comparison()
            if not self._link_down:
                self._set_sync_state("checking")
            self._set_stale_notice("cancelled")
            return
        self._append_desktop_log("INFO", "--- File status updated ---")
        self._mark_files_verified()
        self._set_sync_state(*self._serving_sync_state())
        self._stamp_last_check()
        self._end_comparison()
        self._exit_preparing_plan_ui()

    def _pass_from_superseded_stint(self) -> bool:
        """Whether the pass belongs to a stint or roster scope already replaced."""
        pass_stint = self._comparison_authority_instance
        current = self._presence_authority_instance
        if bool(pass_stint) and bool(current) and pass_stint != current:
            return True
        if not bool(pass_stint):
            # A direct call carries no authority identity: there is no real
            # stint to compare.
            return False
        pass_generation = self._comparison_generation
        current_generation = self._presence_generation
        return (
            pass_generation is not None
            and current_generation is not None
            and pass_generation != current_generation
        )

    @Slot(str)
    def _on_sync_plan_started(self, plan_id: str = "") -> None:
        """Handle an applied cycle starting to list its transfer queue."""
        self._plan_in_flight = True
        self._plan_id = plan_id or None

    @Slot(str)
    def _on_sync_plan_ended(self, plan_id: str = "") -> None:
        """Handle the end of an applied cycle's transfer queue.

        The rows were applied immediately by ``_on_file_status`` (the queue is
        not a comparison, so it never buffers). This only mirrors the announced
        backlog on the bar: the pending counts come from the table, so the user
        sees the whole queue before the first byte instead of a count that grows
        with each transfer. A comparison in flight owns the bar, so it is never
        overridden here.
        """
        if plan_id and self._plan_id and plan_id != self._plan_id:
            return
        self._plan_in_flight = False
        self._plan_id = None
        if self._comparison_in_flight:
            return
        downloads, uploads, others = self._pending_from_table()
        if downloads or uploads:
            self._set_sync_state("pending", downloads, uploads, others)
        elif others:
            self._set_sync_state("pending_other", 0, 0, others)
        # An empty queue is a cycle with nothing to transfer (a no-op resync):
        # the bar keeps whatever it showed rather than claim a fresh comparison.

    @Slot(str, int, int, int, str, bool)
    @Slot(str, int, int, int)
    def _on_device_status(
        self,
        peer_cid: str,
        pending_here: int,
        pending_there: int,
        held: int,
        comparison_id: str = "",
        receives: bool = True,
    ) -> None:
        """Record one device's backlog reported by the serving pass.

        A row tagged with a comparison id other than the active one belongs to a
        superseded pass and is discarded; an untagged row (older client or a
        direct caller) is accepted as before.
        """
        if not peer_cid:
            return
        active = self._comparison_id
        if comparison_id and (active is None or comparison_id != active):
            return
        self._device_stats[peer_cid] = (pending_here, pending_there, held)
        if receives == (peer_cid in self._send_only_devices):
            self._send_only_devices ^= {peer_cid}
            self._sync_group_devices()

    def _serving_sync_state(self) -> tuple[str, int, int, int]:
        """Derive the file-set state from the per-device rows of a serving pass.

        The aggregate is the device **furthest behind**, never the union: a file
        only one device holds is in sync for that device and still pending for
        the others, so the bar answers "is every device converged?". The counts
        are that device's backlog, which is exactly the union view when a single
        device is connected.
        """
        if not self._device_stats:
            return ("no_devices", 0, 0, 0)
        pending_here, pending_there, _held = max(
            self._device_stats.values(), key=lambda row: (row[0] + row[1], row[0])
        )
        if not pending_here and not pending_there:
            return ("in_sync", 0, 0, 0)
        return ("pending", pending_here, pending_there, 0)

    def _begin_comparison(self, kind: str = "preview", meta: dict | None = None) -> None:
        """Start any comparison: reset the counters and read "checking".

        Both marker pairs open one — the preview this window requested and the
        pass a serving device runs on its own share — so the counters never
        accumulate across comparisons, and the waiting counts of a previous pass
        cannot outlive it. A comparison that runs with the link down (the client
        retries it on its own) keeps saying so instead of reading "checking".

        *kind* records the producer; the markers and every row inside the burst
        also carry a ``comparison_id``, so a concurrent burst of the other kind
        is discarded instead of contaminating this one.
        """
        self._append_desktop_log("INFO", "--- Updating file status... ---")
        self._preview_stats.reset()
        self._device_stats.clear()
        self._pending_inventory = None
        self._pending_verdicts.clear()
        self._settled_during_comparison.clear()
        self._set_comparison_in_flight(True)
        self._comparison_kind = kind
        self._comparison_id = (meta or {}).get("comparison_id")
        self._comparison_generation = (meta or {}).get("group_generation")
        # The serving stint this pass belongs to (serving passes only; a preview
        # start carries none), so verification can reject a superseded authority.
        self._comparison_authority_instance = (meta or {}).get("authority_instance")
        self._comparison_seq += 1
        self._comparison_errored = False
        if not self._link_down:
            self._set_sync_state("checking")
        self._update_menu_state()

    def _clear_comparison_identity(self) -> None:
        """Forget which comparison (and serving stint) the in-flight rows belong to."""
        self._comparison_kind = None
        self._comparison_id = None
        self._comparison_generation = None
        self._comparison_authority_instance = None

    def _reset_comparison_state(self) -> None:
        """Single owner of the comparison/plan bookkeeping defaults.

        Used at construction, at the start of an engine run and when the process
        ends: a comparison, an applied cycle's queue or a plan being prepared
        cannot outlive the process that produced it. Attribute defaults only; the
        panel mirror (``_set_comparison_in_flight``) is the caller's to refresh.
        """
        # A comparison (preview or serving pass) in flight keeps the manual check
        # disabled until its end marker, so a click can never queue a second full
        # re-hash behind the running one.
        self._comparison_in_flight = False
        self._clear_comparison_identity()
        # The engine reported an error while it ran: a failed preview still emits
        # its end marker, so only a clean one may claim a last check.
        self._comparison_errored = False
        self._plan_in_flight = False
        self._plan_id = None
        self._pending_verdicts = {}
        self._settled_during_comparison = set()
        # True from a dry-run start to its plan (progress toast and log marker).
        self._preparing_plan = False
        # True between an accepted "Preview changes" plan and its cycle: the run
        # exists only to apply that plan, so a run that ended without its cycle
        # must not make the next one stop after the first pass.
        self._preview_run_to_stop = False

    def _reset_session_state(self) -> None:
        """Single owner of the defaults of what one engine process reports."""
        self._ever_connected = False
        # Notified once per loss: re-armed by the next "connected".
        self._link_lost_notified = False
        # The p2p role is unknown until the election event.
        self._role_known = False
        self._is_master = None
        self._connected = False
        self._peers_total = 0
        self._peers_connected = 0
        self._share_total_bytes = -1

    def _reset_run_state(self) -> None:
        """Single owner of the per-run defaults: a fresh engine run starts here.

        Called from ``MainWindow.__init__`` and ``ActionsMixin._prepare_engine_run``
        (widget refreshes stay with the latter).
        """
        self._reset_comparison_state()
        self._reset_session_state()
        self._comparison_seq = 0
        self._plan_dialog_open = False
        self._link_loss_pending = False
        self._conn_reason_code = ""
        self._conn_reason_override = ""
        self._link_down = False
        self._initial_reconcile_done = False
        # A catch-up requested but not yet answered; credited only when its
        # preview comes back.
        self._pending_initial_reconcile = False
        # The "nothing to sync" result of a dry-run is reported once per run.
        self._dry_run_preview_reported = False
        # Whether nobody is watching the dry-run in flight: decided again by each
        # dry-run, not by the run's origin.
        self._dry_run_unattended = False
        self._last_scan_preview_at = 0.0
        self._deferred_link_status = None
        self._deferred_peers = None
        self._live_transfer = False
        self._sync_stamp = SyncStamp()

    def _set_comparison_in_flight(self, in_flight: bool) -> None:
        """Track a running comparison and mirror it into the file panel.

        The panel's "only changes" empty state says *comparing* instead of *not
        compared yet* while a check runs, so the two must flip together; the
        guard keeps the mixin usable on a host without a panel (test stubs).
        """
        self._comparison_in_flight = in_flight
        self._file_panel.set_comparing(in_flight)

    def _finish_comparison(self) -> None:
        """Render the outcome of the preview this window requested.

        Only a comparison that stayed clean may publish its verified view; an
        error during the run leaves the previous snapshot and its stale label in
        place.
        """
        if self._comparison_errored:
            self._abandon_comparison()
            # Keep the outcome visible to the caller: abandoning clears the
            # in-flight flag, but the preview still failed.
            self._comparison_errored = True
            return
        self._mark_files_verified()
        self._stamp_last_check()
        # Apply the verdicts first: a plan item dropped because a terminal event
        # settled its path is also retired from the counters, so the bar and the
        # confirmation summary describe what the pass actually left to do.
        self._end_comparison()
        self._set_sync_state(*self._sync_state_after_preview())

    def _stamp_last_check(self) -> None:
        """Record when a comparison answered (never for a failed one)."""
        if not self._comparison_errored:
            self._sync_stamp.last_check_at = time.time()
            self._render_sync_stamp()

    def _record_cycle_outcome(self, *, failed: int, conflicts: int = 0) -> None:
        """Stamp the cycle that just ended and refresh every surface showing it.

        ``failed`` counts transfers that gave up: any of them makes the attempt a
        failure, and the success stamp keeps its previous moment instead of
        moving — a run that moved nothing must never read "synced just now".
        ``conflicts`` is what the cycle left unresolved; it never blocks the
        success stamp but it is part of the warning the user sees.
        """
        if failed:
            self._sync_stamp.record_failure(failed=failed, conflicts=conflicts)
        else:
            self._sync_stamp.record_success(conflicts=conflicts)
        save_stamp(self._sync_stamp, self._local_path)
        self._render_sync_stamp()

    def _end_comparison(self) -> None:
        """Close the comparison a start marker opened and re-enable the action.

        Both marker pairs share it, so the manual check is never left disabled
        after a serving pass and never re-enabled while another one still runs.
        The buffered verdicts are applied here, once, so the rows move straight
        from their previous state to the plan's outcome instead of flickering
        through it while the classification is still running.
        """
        self._flush_verdicts()
        self._set_comparison_in_flight(False)
        self._clear_comparison_identity()
        # A pass that classified nothing leaves the label at ``checking`` while
        # the inventory is still missing: that is a wait, not work, and the glyph
        # must stop here instead of animating for the whole wait. Any other state
        # was already rendered by ``_set_sync_state``, so this is the only case
        # that needs a second pass.
        if self._sync_state[0] == "checking":
            self._render_sync_state()
        self._update_menu_state()

    def _abandon_comparison(self) -> None:
        """Drop the active comparison's partial verdicts without applying them.

        Used when a preview fails/cancels or a serving pass overlaps the preview
        the user asked for: neither may publish a plan or a verification.
        """
        self._pending_verdicts.clear()
        self._preview_stats.reset()
        self._device_stats.clear()
        self._pending_inventory = None
        self._settled_during_comparison.clear()
        self._end_comparison()
        self._exit_preparing_plan_ui()

    def _buffer_verdict(self, rel_path: str, verdict: tuple[str, int, int, int, int]) -> None:
        """Record a comparison verdict without letting a stale plan undo a fact.

        A ``synced`` verdict is a statement about the path (a finished transfer
        or a directory a peer confirmed); a change verdict from the same
        comparison was read from an older snapshot and must not replace it.
        """
        existing = self._pending_verdicts.get(rel_path)
        if existing is not None and existing[0] == "synced" and verdict[0] != "synced":
            return
        self._pending_verdicts[rel_path] = verdict

    def _flush_verdicts(self) -> None:
        """Apply the verdicts buffered during the comparison that just ended.

        One update per path (the last verdict wins), directories last so their
        mtime is read from the settled tree. Only a current, complete comparison
        reaches this method; failed/cancelled/superseded passes are abandoned
        before their partial buffer could publish a verdict.
        """
        # A completed comparison replaces the blocked-row set even when it found
        # nothing: a path it no longer reports must stop reading "not applied".
        # An errored or unpaired pass leaves the previous rows alone.
        if self._comparison_in_flight and not self._comparison_errored:
            self._file_panel.retain_blocked(
                {
                    rel_path
                    for rel_path, verdict in self._pending_verdicts.items()
                    if verdict[0] in ("to_download_blocked", "to_upload_blocked")
                }
            )
        if not self._pending_verdicts:
            return
        pending = self._pending_verdicts
        self._pending_verdicts = {}
        kept: dict[str, tuple[str, int, int, int, int]] = {}
        for rel_path, verdict in pending.items():
            if verdict[0] != "synced" and rel_path in self._settled_during_comparison:
                # A terminal transfer or a live ``dir_status`` proved this path
                # settled after the comparison snapshot was taken: its plan is
                # older than that fact, so it must not downgrade the row (the
                # next comparison will). Retire it from the plan too: the bar
                # and the summary must not keep counting completed work.
                self._preview_stats.retire_verdict(verdict[0], rel_path, verdict[1])
                continue
            kept[rel_path] = verdict
        pending = kept
        for rel_path, (status, size, holders, devices, synced_at) in pending.items():
            if not rel_path.endswith("/"):
                self._file_panel.update_file_status(
                    rel_path,
                    status,
                    size,
                    holders=holders,
                    devices=devices,
                    synced_at=synced_at,
                    preview=True,
                )
        for rel_path, (status, size, holders, devices, synced_at) in pending.items():
            if rel_path.endswith("/"):
                key = rel_path.rstrip("/")
                mtime = 0.0
                if self._local_path:
                    with contextlib.suppress(OSError):
                        mtime = os.stat(os.path.join(self._local_path, key)).st_mtime
                self._file_panel.update_file_status(
                    rel_path,
                    status,
                    size=size,
                    mtime=mtime,
                    holders=holders,
                    devices=devices,
                    synced_at=synced_at,
                )

    def _preview_path(self, path: str) -> str:
        """User-facing path: relative to the selected folder when it is below it."""
        return self._rel_path(path)

    def _row_belongs_to_active_scope(self, comparison_id: str, plan_id: str) -> bool:
        """Whether a scoped row belongs to the active comparison/queue.

        An unknown scoped id is discarded instead of being interpreted as live;
        an untagged row keeps the direct-call behaviour.
        """
        if comparison_id:
            return self._comparison_is_current(comparison_id)
        return self._plan_is_current(plan_id)

    def _comparison_is_current(self, comparison_id: str) -> bool:
        """Whether an event tagged *comparison_id* belongs to the active comparison.

        An untagged event (empty id) is always current.
        """
        return not comparison_id or (
            self._comparison_in_flight and comparison_id == self._comparison_id
        )

    def _plan_is_current(self, plan_id: str) -> bool:
        """Whether an event tagged *plan_id* belongs to the applied cycle's queue."""
        return not plan_id or (
            self._plan_in_flight and (self._plan_id is None or plan_id == self._plan_id)
        )

    @Slot(str, str, int, int, int, int, str, str)
    def _on_file_status(
        self,
        status: str,
        filepath: str,
        size: int,
        holders: int = -1,
        devices: int = -1,
        synced_at: int = 0,
        comparison_id: str = "",
        plan_id: str = "",
    ) -> None:
        """Handle a per-file status, with its device coverage when known.

        The plan counters are recorded immediately (they are the summary's data
        and are not shown on a row), while the row verdict is buffered until the
        pass ends: a per-event update made the containing folder flip between
        "synced" and "to sync" for as long as the classification ran.

        A status inside an applied cycle's plan (``sync_plan_start`` …
        ``sync_plan_end``) is not a comparison: its row is applied at once and it
        never touches the summary counters, which belong to the last comparison
        the user is about to confirm. It also carries no per-device view, so the
        row keeps the coverage a previous comparison gave it.

        ``synced_at`` is the engine's own record of when this device agreed on
        the path: it rides with the verdict, including through the buffer, so a
        row is never dated with this front-end's clock.
        """
        rel_path = self._preview_path(filepath)
        if not (self._plan_is_current(plan_id) and self._comparison_is_current(comparison_id)):
            return
        if self._plan_in_flight and not comparison_id:
            # The applied cycle's queue is not a comparison verdict: the row is
            # applied at once (``preview=True`` still keeps it from hiding a live
            # transfer) and it carries no per-device view, so a previously known
            # coverage survives instead of being blanked until the next pass.
            if holders < 0 and devices < 0:
                row = self._file_panel.table._transfers.get(rel_path)
                if row is not None:
                    holders, devices = row.holders, row.devices
            self._file_panel.update_file_status(
                rel_path,
                status,
                size,
                holders=holders,
                devices=devices,
                synced_at=synced_at,
                preview=True,
            )
        elif self._comparison_in_flight:
            self._buffer_verdict(rel_path, (status, size, holders, devices, synced_at))
            if status == "synced":
                self._settled_during_comparison.add(rel_path)
        else:
            self._file_panel.update_file_status(
                rel_path,
                status,
                size,
                holders=holders,
                devices=devices,
                synced_at=synced_at,
                preview=True,
            )
        # Accumulate the plan: counts, sizes and the rows the confirmation lists.
        # A plan burst is not a comparison and never feeds the summary.
        if not self._plan_in_flight:
            self._accumulate_preview_counters(status, rel_path, size)

    def _accumulate_preview_counters(self, status: str, rel_path: str, size: int) -> None:
        if status in ("to_download_blocked", "to_upload_blocked"):
            # A direction-blocked transfer is not pending work: count it apart
            # (the summary reports it), and it rides the diagnostic row map via
            # update_file_status, never the plan counters.
            if status == "to_download_blocked":
                self._preview_stats.blocked_download += 1
            else:
                self._preview_stats.blocked_upload += 1
        elif status == "to_download":
            self._preview_stats.record_transfer("download", rel_path, size)
        elif status == "to_upload":
            self._preview_stats.record_transfer("upload", rel_path, size)
        elif status == "to_delete":
            self._preview_stats.record_delete(rel_path, size)
        elif status == "to_delete_remote":
            self._preview_stats.record_delete(rel_path, size, remote=True)
        elif status == "synced":
            self._preview_stats.synced += 1

    @Slot(str, str, int, str, str)
    def _on_file_rename_status(
        self,
        src: str,
        dst: str,
        size: int,
        comparison_id: str = "",
        plan_id: str = "",
    ) -> None:
        """Handle a planned rename: the row keeps the current path, the plan both."""
        if not self._row_belongs_to_active_scope(comparison_id, plan_id):
            return
        rel_src = self._preview_path(src)
        if self._comparison_in_flight and not plan_id:
            self._buffer_verdict(rel_src, ("to_rename", size, -1, -1, 0))
        else:
            self._file_panel.update_file_status(rel_src, "to_rename", size, preview=True)
        self._preview_stats.record_rename(rel_src, self._preview_path(dst))

    @Slot(str, int, int, str)
    def _on_preview_skipped(
        self, _reason: str, count: int, _size: int, comparison_id: str = ""
    ) -> None:
        """The plan dropped actions before emitting them (deletion policy)."""
        if not self._comparison_is_current(comparison_id):
            return
        self._preview_stats.skipped_deletes = count

    @Slot(str, int, int, str, str)
    def _on_preview_warning(
        self, _reason: str, deletes: int, local: int, side: str, comparison_id: str = ""
    ) -> None:
        """The plan would trip the mass-deletion guard: say so before asking."""
        if not self._comparison_is_current(comparison_id):
            return
        self._preview_stats.guard_deletes = deletes
        self._preview_stats.guard_local = local
        self._preview_stats.guard_side = side

    @Slot(int, str)
    def _on_startup_failed(self, code: int, tail: str) -> None:
        """Present an engine that exited before it reported readiness.

        The structured-reason path arrives as ``error(reason="startup")``; this
        is the safety net for older clients, crashes, and failures that happened
        before the client could emit the event.
        """
        self._startup_failure_tail = tail
        self._present_startup_failure(code)

    def _present_startup_failure(self, code: int) -> None:
        """Report a startup failure once per run (manual modal / automatic tray)."""
        if self._startup_failure_surfaced:
            return
        self._startup_failure_surfaced = True
        detail = (self._startup_error_message or self._startup_failure_tail).strip()
        # The structured path already mirrored its message into the log; the
        # safety-net tail is only in the engine's transient buffer, so record it.
        if detail and not self._startup_error_message:
            self._append_desktop_log("ERROR", detail.replace("\n", " "))
        self._report_engine_start_failure(
            code=code,
            detail=detail,
            automatic=self._start_is_automatic,
        )

    @Slot(int, str)
    def _on_fatal_exit(self, code: int, detail: str) -> None:
        """Present an engine that died with the documented FATAL code after start.

        The startup safety net only covers exits before readiness: a client that
        refuses later (the folder's instance lock, a failed trust/connectivity
        resolution) or dies on an unexpected exception exits *normally* with
        code 1, which would otherwise leave the window on "disconnected" with
        the reason in the log only.

        Nothing is reported twice: a scoped Send/Receive owns its own outcome, a
        run the user stopped is not a failure, and an error the client already
        explained on the error channel is already on screen.
        """
        if self._user_stopped or self._selection_sync_active:
            return
        if self._last_engine_error or self._startup_failure_surfaced:
            return
        if detail:
            self._append_desktop_log("ERROR", detail)
        self._report_engine_stop_failure(
            code=code,
            detail=detail,
            automatic=self._start_is_automatic,
        )

    @Slot(int, str)
    def _on_process_finished(self, code: int, desc: str) -> None:
        # The run is gone: leave the stopping state (see StartMixin._on_stop) so
        # the button state restored below reflects a stopped engine.
        self._stop_requested = False
        # A run that never reached readiness and reported a structured startup
        # error is presented here, where the exit code is known. The exit-time
        # safety net (``_on_startup_failed``) handles the no-event case first.
        if self._startup_error_message and not self._startup_failure_surfaced:
            self._present_startup_failure(code)
        # A scoped Send/Receive that ended without a typed outcome (crash, user
        # stop) is finalized here; while the confirmation dialog is open
        # (phase "confirm") the op is still in flight and must not be closed.
        was_scoped = self._selection_sync_active
        if self._selection_sync_active and self._selection_sync_phase != "confirm":
            if self._user_stopped:
                self._finish_selection_sync("cancelled")
            else:
                # No sync_complete arrived: the run ended without reporting a
                # cycle, so there is nothing to claim as done.
                self._finish_selection_sync("failed")
        # Also resets the p2p role: the next process runs a fresh election.
        self._reset_session_state()
        # A window still open belongs to the link of a process that no longer
        # exists: confirming it would announce a loss of a run already gone.
        self._cancel_link_loss_confirm()
        # A dead process cannot finish its comparison (nor produce or apply a
        # plan, nor leave verdicts behind): close the window so the manual check
        # is not left disabled for the next run.
        self._reset_comparison_state()
        self._set_comparison_in_flight(False)
        # Nor does its busy animation: stop it before the window shows the
        # disconnected state.
        self._sync_busy.stop()
        self._retranslate_role()
        self._render_share_size()
        # The run moved files: rescan so the local size is post-sync, not the
        # value the client reported at the start of its last cycle.
        self._file_panel.refresh_share_size()
        # No engine process means no live connection: drop the status out of
        # "connecting"/"connected" (the client cannot report the final state)
        # and clear the now-meaningless peer count.
        self._set_status_label("disconnected")
        # Interrupted transfers never report an outcome: clear their rows.
        self._file_panel.clear_transient_progress(self._local_path or "")
        self._set_live_transfer(False)
        self._file_panel.set_connected(False)
        self._mark_group_roster_stale()
        self._reset_ui_stopped()
        self._append_desktop_log("INFO", f"--- Process finished ({desc}, exit code {code}) ---")

        # Notify only for truly unexpected crashes (not user stop, auth error,
        # force sync, app quit, etc.). A startup failure already has its own
        # report, so it must not also raise the generic crash toast.
        if desc == "crashed" and not self._user_stopped and not self._startup_failure_surfaced:
            self._notify_error(
                tr("notif.error"),
                trf("notif.process_crashed", code=code),
            )
        elif not was_scoped and not self._user_stopped and self._problems.failure_count > 0:
            # The run ended with transfers still failing: one toast, whose count
            # the badge keeps reporting until the user acts on it.
            self._show_info_banner(
                tr("notif.transfers_failed", self._problems.failure_count),
                kind="error",
                title=tr("notif.error"),
            )
        self._problems.clear_all()
        # The run is fully settled: reap the workers the teardown released.
        self._file_panel.join_released_threads()

    @Slot(str)
    def _on_path_not_found(self, path: str) -> None:
        """Handle shared path not found error."""
        self._engine.stop_and_wait()
        self._reset_ui_stopped()
        message = trf("notif.path_not_found_msg", path=path)
        self._append_desktop_log("WARNING", message)
        msg, (open_btn, _close) = build_message_box(
            self,
            title=tr("notif.error"),
            text=message,
            buttons=[
                MessageButton(tr("shares.share_settings"), QMessageBox.ButtonRole.AcceptRole),
                MessageButton(tr("action.close"), QMessageBox.ButtonRole.RejectRole),
            ],
            default_index=0,
        )
        msg.exec()
        if msg.clickedButton() is open_btn:
            self._open_shares(page=_SYNC_TAB_INDEX)


def _inventory_counts(meta: dict | None) -> tuple[int, int] | None:
    """The (published, expected) counts of an awaiting serving pass, or None.

    ``comparison_end`` carries the authoritative counts from the pass's own
    classification; a pass that reported none leaves the tooltip without a line.
    """
    expected = int((meta or {}).get("expected") or 0)
    if expected <= 0:
        return None
    return (int((meta or {}).get("published") or 0), expected)


def _device_state_label(device: DevicePresence) -> str:
    """Derive the display state from the orthogonal presence axes."""
    if device.connection is ConnectionState.OFFLINE:
        return tr("state.offline")
    if device.connection is not ConnectionState.CONNECTED:
        return tr("state.discovered")
    if device.activity is ActivityState.TRANSFERRING:
        return tr("state.syncing")
    if device.inventory is InventoryState.PENDING:
        return tr("state.indexing")
    backlog = device.backlog
    if backlog is not None and backlog.pending_here == 0 and backlog.pending_there == 0:
        return tr("state.up_to_date")
    return tr("state.connected")


def _comparison_matches(owner: EventsMixin, meta: dict | None, kind: str) -> bool:
    """Whether an end marker belongs to the active comparison."""
    if owner._comparison_kind != kind:
        return False
    if meta is None:
        return True
    active = owner._comparison_id
    return active is None or meta.get("comparison_id") == active
