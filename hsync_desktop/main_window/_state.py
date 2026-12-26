# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Typing contract for the state the main-window mixins share.

``MainWindow`` is composed of mixins that read and write the same attributes, all
initialised in ``MainWindow.__init__`` (or by the reset helpers of
``EventsMixin``). Declaring each one in the mixin that happens to use it repeated
the annotations and let the copies drift, so the cross-mixin ones live here, once.
This class holds annotations only: it creates no attribute at runtime.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hsync_desktop.group_roster import GroupRosterView
    from hsync_desktop.preferences import PreferencesDialog
    from hsync_desktop.shares import ShareStore
    from hsync_desktop.shares.dialog import SharesDialog
    from hsync_desktop.sync_stamp import SyncStamp
    from hsync_desktop.wizard import SetupWizard

__all__ = ["MainWindowState"]


class MainWindowState:
    """Annotations of the attributes more than one mixin touches."""

    # p2p role state: unknown until the election event of a run.
    _role_known: bool
    _is_master: bool | None
    _connected: bool
    _peers_total: int
    _peers_connected: int
    # Last engine link status (``connected``/``waiting``/…) and whether the engine
    # reported a connection failure (the link is down until the client says
    # otherwise).
    _link_status: str
    _link_down: bool
    # Comparison window and its outcome (see ``EventsMixin._reset_comparison_state``).
    _comparison_in_flight: bool
    _comparison_errored: bool
    # When the last sync ran and whether it worked, plus the last comparison that
    # answered: one value for the status bar, the details card and the tray tooltip.
    _sync_stamp: SyncStamp
    # Size of the sync set as the engine reported it (-1 unknown): it belongs to
    # the engine session, the local scan is kept apart.
    _share_total_bytes: int
    # Per-device backlog of the last serving pass (cid -> (here, there, held)).
    _device_stats: dict[str, tuple[int, int, int]]
    _send_only_devices: set[str]
    # Authoritative roster keyed by CID, the local observer's sidebar CID, its view
    # and the CID that won the election.
    _group_devices: dict[str, dict]
    _group_roster: GroupRosterView | None
    _self_cid: str
    _presence_authority_cid: str
    # The folder the share syncs and the store of saved shares.
    _local_path: str
    _share_store: ShareStore
    # Scoped Send/Receive target ``(subdir, direction)``; None when idle.
    _pending_selection_sync: tuple[str, str] | None
    # The modeless windows and the modal wizard the window owns, if open.
    _preferences_dialog: PreferencesDialog | None = None
    _shares_dialog: SharesDialog | None = None
    _setup_wizard: SetupWizard | None = None
