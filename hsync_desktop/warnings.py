# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Actionable remediation text for the engine warnings that need one.

A warning that only states *what broke* leaves the user stuck: a degraded file
watcher keeps synchronising (in polling mode) but the cause — a host-wide kernel
limit — outlives the run and will hit again on the next start. The client
reports the cause as a stable ``reason`` plus, where it measured them, the
numbers (``needed``/``limit``); this module turns that into localized text.

Keys are the ``reason`` values emitted by the client
(``hsync_client.watcher.WatcherLimit`` members, plus ``"polling_fallback"`` for a
downgrade whose cause could not be classified): they are host facts, so only the
ones a user can act on carry a remedy.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from hsync_desktop.i18n import tr

_WATCHER_REMEDY_KEYS: dict[str, str] = {
    "inotify_watches": "notif.remedy_inotify_watches",
    "inotify_instances": "notif.remedy_inotify_instances",
    "fd_exhaustion": "notif.remedy_fd_exhaustion",
}

# A protected rendezvous refused the group token. The token is not typed by
# the user: it is derived from the p2p shared password (Settings → p2p), so
# the remedy points at that setting — the only thing that can unblock it.
_RENDEZVOUS_TOKEN_REMEDY_KEY = "notif.remedy_rdv_token_required"

# The rendezvous could not relay the data plane between two peers that no
# inbound NAT mapping reaches. The user-facing fix spans both ends: a public
# endpoint on the device that serves as primary (UPnP) or the node's relay.
_RELAY_UNAVAILABLE_REMEDY_KEY = "notif.remedy_relay_unavailable"

# The "Automatic" policy accepted an unknown endpoint's identity on first use.
# The connection is legitimate for now; the remedy points at the audit list so
# the user can verify the fingerprint out of band (a later change is refused).
_TOFU_REMEDY_KEY = "notif.remedy_tofu"

# An IGD was found and refused the mapping (or a reboot dropped it and it would
# not take it back). The port must be forwarded by hand for the primary device
# to be reachable from another network.
_UPNP_REFUSED_REMEDY_KEY = "notif.remedy_upnp_unavailable"

# The group has no clock anchor: no reference vouched for the time behind the
# corrected timestamps, so conflicts resolve by content. The fix is operational
# (give the serving device a time source), never a client setting that would
# silently override the group reference.
_CLOCK_UNANCHORED_REMEDY_KEY = "notif.remedy_clock_unanchored"

# This host has no network at all: no route exists, so discovery and sync are
# paused. The device itself is the only thing the user can check.
_NETWORK_OFFLINE_REMEDY_KEY = "notif.remedy_network_offline"

# The discovery server presented a different identity than the one trusted
# before (a reinstall, or an impostor). The user must verify the fingerprint
# before it may be trusted again — never silently continue.
_RENDEZVOUS_UNTRUSTED_REMEDY_KEY = "notif.remedy_rendezvous_untrusted"

# Conditions the client reports as facts about the path a session took. They are
# case classes, not problems: a front-end shows them as an auto-hiding toast,
# never in the problems badge, because the session works and for a group behind
# carrier-grade NAT the condition is permanent.
_QUIET_NOTICE_KEYS: dict[tuple[str, str], str] = {
    ("p2p_quic", "direct_unavailable"): "notif.direct_unavailable_msg",
    # No IGD on the network at all (a phone hotspot, a guest network, UPnP
    # switched off): there is no router the user could forward the port on, so
    # the missing mapping is a property of the network, not a setting to fix.
    ("upnp", "no_gateway"): "notif.upnp_no_gateway_msg",
}


def remedy_text(source: str, details: Mapping[str, Any] | None) -> str:
    """Return the localized remedy for a warning, or ``""`` when there is none.

    ``details`` carries the ``reason`` (case class) and the optional measured
    numbers. The numbers are appended only when both are present: a remedy with
    a wrong or partial figure is worse than one without.
    """
    if source == "rendezvous" and str((details or {}).get("reason")) == "token_required":
        return tr(_RENDEZVOUS_TOKEN_REMEDY_KEY)
    if source == "rendezvous" and str((details or {}).get("reason")) == "untrusted":
        return tr(_RENDEZVOUS_UNTRUSTED_REMEDY_KEY)
    if source == "network" and str((details or {}).get("reason")) == "offline":
        return tr(_NETWORK_OFFLINE_REMEDY_KEY)
    if source == "clock":
        return tr(_CLOCK_UNANCHORED_REMEDY_KEY)
    if source == "relay" and str((details or {}).get("reason")) == "relay_unavailable":
        return tr(_RELAY_UNAVAILABLE_REMEDY_KEY)
    if source == "upnp" and str((details or {}).get("reason")) == "refused":
        return tr(_UPNP_REFUSED_REMEDY_KEY)
    if str((details or {}).get("reason")) == "tofu_first_use":
        return tr(_TOFU_REMEDY_KEY)
    # A tracked folder whose .hsyncfolder marker vanished: the client stops it
    # whole (ADR-0025), so the remedy is remount-or-reset, never a retry.
    if source == "path" and str((details or {}).get("reason")) == "marker_missing":
        return tr("notif.remedy_folder_marker_missing")
    if source != "watcher":
        return ""
    reason = str((details or {}).get("reason") or "")
    key = _WATCHER_REMEDY_KEYS.get(reason)
    if key is None:
        return ""
    remedy = tr(key)
    needed = (details or {}).get("needed")
    limit = (details or {}).get("limit")
    if isinstance(needed, int) and isinstance(limit, int):
        remedy = f"{remedy} {tr('notif.remedy_numbers').format(needed=needed, limit=limit)}"
    return remedy


def notice_text(source: str, details: Mapping[str, Any] | None) -> str:
    """Return the localized text of a quiet notice, or ``""`` when there is none.

    A quiet notice describes how the session is running, not a condition that
    keeps it from running: the window shows it as an auto-hiding toast and never
    as a problem, so a permanent network characteristic (two peers behind
    carrier-grade NAT, every session relayed) cannot park a warning on screen
    that the user has no way to clear.
    """
    key = _QUIET_NOTICE_KEYS.get((source, str((details or {}).get("reason") or "")))
    return tr(key) if key else ""
