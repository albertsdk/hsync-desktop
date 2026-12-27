# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Localized text for a server-probe reason code.

The probe layer reports machine codes (``hsync_desktop/engine/probes.py``); this
module turns them into the sentence the user reads, so the setup wizard and the
share editor phrase the same server answer identically.
"""

from __future__ import annotations

from hsync_desktop.engine.async_probe import ProbeOutcome
from hsync_desktop.engine.server_trust_probe import REASON_CA_CERT_UNREADABLE
from hsync_desktop.i18n import tr

__all__ = ["creation_refusal_text", "probe_reason_text"]

_REASON_KEYS = {
    "unauthorized": "wizard.probe.401",
    "bad_share": "wizard.probe.400",
    "server_error": "wizard.probe.5xx",
    "share_missing": "wizard.probe.404_team",
    REASON_CA_CERT_UNREADABLE: "settings.ca_cert_unreadable",
}


def probe_reason_text(reason: str) -> str:
    """The localized sentence for *reason* (unreachable when the code is unknown)."""
    return tr(_REASON_KEYS.get(reason, "wizard.probe.unreachable"))


def creation_refusal_text(outcome: ProbeOutcome) -> str | None:
    """The localized sentence for a refused share creation, or ``None`` for another outcome.

    Each refusal asks the user for something different (another name, deleting
    a share, patience), so the setup wizard, the Settings dialog and the share
    manager phrase them alike.
    """
    if outcome.reason == "create_quota":
        return tr("settings.bucket_probe.quota").replace("{max}", str(outcome.limit or ""))
    if outcome.reason == "create_name_taken":
        return tr("settings.bucket_probe.name_taken")
    if outcome.reason == "create_try_later":
        if outcome.retry_after_s is None:
            return tr("settings.bucket_probe.try_later")
        minutes = max(1, -(-outcome.retry_after_s // 60))
        return tr("settings.bucket_probe.try_later_minutes").replace("{minutes}", str(minutes))
    if outcome.reason == "create_failed":
        return tr("settings.bucket_probe.create_failed")
    return None
