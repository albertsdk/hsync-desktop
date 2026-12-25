# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Localized text for the warnings the engine reports.

The client publishes every non-fatal condition as a stable ``source``/``reason``
pair (`hsync_common/protocol/events.py::WarningSource` /
`hsync_common/protocol/events.py::WarningReason`) plus the structured facts the
sentence needs (a folder, a count, a port, a fingerprint, a measured resource). Its
own ``message`` is the English diagnostic sentence, which this window logs and
never shows as UI text: the wording a user reads is built here, in their language,
from the vocabulary.

Two texts belong to one warning and they answer different questions:

* :func:`warning_text` — *what happened* (the condition, with the facts it
  measured);
* :func:`remedy_text` — *what the user can do*, only for the causes they can act
  on: a degraded file watcher keeps synchronising (in polling mode) but the
  host-wide limit outlives the run and will hit again on the next start.

Both are shown one under the other (``_on_engine_warning`` composes
``f"{text}\\n{remedy}"``), so a remedy names only the action: it never restates
the condition, and a cause the user cannot act on (a clock step already re-anchored
the run) has none.

An unknown pair returns ``""`` and the caller falls back to the client's
sentence: a cause the desktop does not know yet is a gap to close here (the parity
test, `tests/test_warning_catalogue.py`, guards the coverage), never a reason to
print a placeholder.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from hsync_desktop.device_labels import device_identity
from hsync_desktop.i18n import tr

# ``(source, reason)`` → the locale key that says what happened. One entry per
# cause the client can publish; when two causes share a sentence they still get
# their own member there, so the two stay distinguishable.
_WARNING_KEYS: dict[tuple[str, str], str] = {
    # ── File watcher ────────────────────────────────────────────────────
    ("watcher", "polling_fallback"): "notif.warn_watcher_polling",
    ("watcher", "inotify_watches_exceeded"): "notif.warn_inotify_watches_exceeded",
    ("watcher", "inotify_watches_near"): "notif.warn_inotify_watches_near",
    ("watcher", "inotify_instances"): "notif.warn_inotify_instances",
    ("watcher", "fd_exhaustion"): "notif.warn_fd_exhaustion",
    # ── Clock ───────────────────────────────────────────────────────────
    ("clock", "clock_unanchored"): "notif.warn_clock_unanchored",
    ("clock", "clock_mismatch"): "notif.warn_clock_mismatch",
    ("clock", "clock_skew"): "notif.warn_clock_skew",
    # ── Rendezvous ──────────────────────────────────────────────────────
    ("rendezvous", "rendezvous_unreachable"): "notif.warn_rendezvous_unreachable",
    ("rendezvous", "rendezvous_untrusted"): "notif.warn_rendezvous_untrusted",
    ("rendezvous", "rendezvous_token_required"): "notif.warn_rendezvous_token_required",
    # ── Trust (one wording per endpoint: the source says which one) ──────
    ("rendezvous", "tofu_first_use"): "notif.warn_tofu_rendezvous",
    ("server", "tofu_first_use"): "notif.warn_tofu_server",
    ("peer", "tofu_first_use"): "notif.warn_tofu_peer",
    # ── NAT traversal ───────────────────────────────────────────────────
    ("upnp", "upnp_no_gateway"): "notif.upnp_no_gateway_msg",
    ("upnp", "upnp_refused"): "notif.warn_upnp_refused",
    ("relay", "relay_unavailable"): "notif.warn_relay_unavailable",
    ("p2p_quic", "direct_unavailable"): "notif.direct_unavailable_msg",
    # ── Network / shared folder ─────────────────────────────────────────
    ("network", "network_offline"): "notif.warn_network_offline",
    ("path", "folder_missing"): "notif.warn_folder_missing",
    ("path", "folder_marker_missing"): "notif.warn_folder_marker_missing",
    # ── Names ───────────────────────────────────────────────────────────
    ("names", "invalid_names"): "notif.warn_invalid_names",
    ("case-conflict", "case-conflict"): "notif.warn_case_conflict",
    # ── Resources / engine ──────────────────────────────────────────────
    ("storage", "disk_reserve"): "notif.warn_disk_reserve",
    ("sync", "safety_net_stalled"): "notif.warn_safety_net_stalled",
    # ── Transient ───────────────────────────────────────────────────────
    ("scan", "scan_unreadable"): "notif.warn_scan_unreadable",
    ("events", "events_dropped"): "notif.warn_events_dropped",
    ("upload", "upload_changing"): "notif.warn_upload_changing",
}

_WATCHER_REMEDY_KEYS: dict[str, str] = {
    "inotify_watches_exceeded": "notif.remedy_inotify_watches",
    "inotify_watches_near": "notif.remedy_inotify_watches",
    "inotify_instances": "notif.remedy_inotify_instances",
    "fd_exhaustion": "notif.remedy_fd_exhaustion",
}

# The placeholders a sentence may interpolate (the payload fields `_facts`
# maps). Only these are checked for a missing value.
_PLACEHOLDERS = (
    "folder",
    "bucket",
    "host",
    "device",
    "fingerprint",
    "needed",
    "limit",
    "count",
    "port",
)
_PLACEHOLDER = re.compile("{(" + "|".join(_PLACEHOLDERS) + ")}")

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
# silently override the group reference. Only this cause has a remedy: a clock
# step (`clock_skew`) re-anchored the run by itself, so it has nothing to fix.
_CLOCK_UNANCHORED_REMEDY_KEY = "notif.remedy_clock_unanchored"

# The serving device declared its local basis, but this host's round trip put
# the two clocks outside the conflict-resolution tolerance. The group keeps one
# basis, so this host publishes no corrected timestamps until they agree. The
# fix is operational: give the serving device a time source, or fix this clock.
_CLOCK_MISMATCH_REMEDY_KEY = "notif.remedy_clock_mismatch"

# This host has no network at all: no route exists, so discovery and sync are
# paused. The device itself is the only thing the user can check.
_NETWORK_OFFLINE_REMEDY_KEY = "notif.remedy_network_offline"

# The discovery server presented a different identity than the one trusted
# before (a reinstall, or an impostor). The user must verify the fingerprint
# before it may be trusted again — never silently continue.
_RENDEZVOUS_UNTRUSTED_REMEDY_KEY = "notif.remedy_rendezvous_untrusted"

# ``(source, reason)`` → remedy key. ``"*"`` matches any source: trust-on-first-
# use is the same action whichever endpoint presented the identity.
_REMEDY_KEYS: dict[tuple[str, str], str] = {
    ("rendezvous", "rendezvous_token_required"): _RENDEZVOUS_TOKEN_REMEDY_KEY,
    ("rendezvous", "rendezvous_untrusted"): _RENDEZVOUS_UNTRUSTED_REMEDY_KEY,
    ("network", "network_offline"): _NETWORK_OFFLINE_REMEDY_KEY,
    ("clock", "clock_mismatch"): _CLOCK_MISMATCH_REMEDY_KEY,
    ("clock", "clock_unanchored"): _CLOCK_UNANCHORED_REMEDY_KEY,
    ("relay", "relay_unavailable"): _RELAY_UNAVAILABLE_REMEDY_KEY,
    ("upnp", "upnp_refused"): _UPNP_REFUSED_REMEDY_KEY,
    ("*", "tofu_first_use"): _TOFU_REMEDY_KEY,
    ("path", "folder_marker_missing"): "notif.remedy_folder_marker_missing",
}


def _facts(details: Mapping[str, Any] | None) -> dict[str, str]:
    """The placeholder values a sentence interpolates, from the event payload.

    ``path`` is the folder a watcher watches or the share that vanished, ``url``
    the endpoint an identity belongs to, ``peer_cid`` the peer that presented it
    and ``peer_name`` its last known name: the same field names the client
    publishes.
    """
    payload = details or {}
    names = {
        "folder": "path",
        "bucket": "path",
        "host": "url",
        "fingerprint": "fingerprint",
    }
    facts: dict[str, str] = {}
    for placeholder, field in names.items():
        value = payload.get(field)
        if isinstance(value, str) and value:
            facts[placeholder] = value
    peer_cid = payload.get("peer_cid")
    if isinstance(peer_cid, str) and peer_cid:
        facts["device"] = device_identity(peer_cid, payload.get("peer_name"))
    for placeholder in ("needed", "limit", "count", "port"):
        value = payload.get(placeholder)
        if isinstance(value, int):
            facts[placeholder] = str(value)
    return facts


def _fill(template: str, facts: Mapping[str, str]) -> str:
    """Substitute the placeholders *facts* provides; ``""`` when one is missing.

    A sentence with an unfilled placeholder would read as a template to the user,
    so an incomplete payload returns no text and the caller keeps the client's
    diagnostic sentence instead of a broken one. One pass over the template: a
    value that contains a placeholder (a folder or device name) stays as it is.
    """
    if any(name not in facts for name in _PLACEHOLDER.findall(template)):
        return ""
    return _PLACEHOLDER.sub(lambda match: facts[match[1]], template)


def warning_text(source: str, reason: str, details: Mapping[str, Any] | None = None) -> str:
    """The localized sentence for a warning, or ``""`` when the cause is unknown.

    ``details`` carries the facts the sentence interpolates (a folder, a count, a
    port, a measured resource); a payload that misses one yields ``""`` rather
    than a half-filled sentence.
    """
    key = _WARNING_KEYS.get((source, reason))
    if key is None:
        return ""
    count = (details or {}).get("count")
    return _fill(tr(key, count) if isinstance(count, int) else tr(key), _facts(details))


def remedy_text(source: str, details: Mapping[str, Any] | None) -> str:
    """Return the localized remedy for a warning, or ``""`` when there is none.

    ``details`` carries the ``reason`` (case class) and the optional measured
    numbers. The numbers are appended only when both are present: a remedy with
    a wrong or partial figure is worse than one without.
    """
    reason = str((details or {}).get("reason") or "")
    key = _REMEDY_KEYS.get((source, reason)) or _REMEDY_KEYS.get(("*", reason))
    if key is not None:
        return tr(key)
    if source != "watcher":
        return ""
    key = _WATCHER_REMEDY_KEYS.get(reason)
    if key is None:
        return ""
    remedy = tr(key)
    needed = (details or {}).get("needed")
    limit = (details or {}).get("limit")
    if isinstance(needed, int) and isinstance(limit, int):
        remedy = f"{remedy} {tr('notif.remedy_numbers').format(needed=needed, limit=limit)}"
    return remedy
