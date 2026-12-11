# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Affirmative capability probe for the temporary-sharing client contract.

A temporary share needs more than a binary that starts: the shipped client must
advertise every option the session relies on and the UI-events schema that
carries ``temporary_host_ready``. The shared capability helpers treat a missing
document as permissive; this probe does the opposite and reports a reason, so
the Desktop can disable the feature instead of silently falling back to an open
or unprotected run.

Consumers: ``hsync_desktop.main_window.temporary_share`` (before a session is
created) and the File actions (reason shown when unsupported).
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache

__all__ = ["TemporaryShareCapabilities", "probe_temporary_capabilities"]

_REQUIRED_P2P_OPTIONS = (
    "--temporary-host",
    "--temporary-creator-cid",
    "--never-master",
    "--no-delta",
    "--no-serve-peer-blocks",
    "--no-fetch-from-peers",
    "--p2p-passphrase-fd",
    "--events-json-fd",
    "--sync-direction",
    "--deletion-policy",
    "--allow-deletions",
    "--allow-unauthenticated-p2p",
    "--allow-unauthenticated-writes",
)
_MIN_EVENTS_SCHEMA = 4


@dataclass(frozen=True, slots=True)
class TemporaryShareCapabilities:
    """The probe result; ``reason`` is a stable token for a localized message."""

    supported: bool
    reason: str = ""
    app_version: str = ""
    missing_options: tuple[str, ...] = field(default_factory=tuple)


def _probe(binary: str) -> TemporaryShareCapabilities:
    try:
        result = subprocess.run(
            [binary, "--capabilities-json"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return TemporaryShareCapabilities(False, "probe_failed")
    if result.returncode != 0:
        return TemporaryShareCapabilities(False, "probe_failed")
    try:
        document = json.loads(result.stdout)
    except ValueError:
        return TemporaryShareCapabilities(False, "invalid_document")
    if not isinstance(document, dict):
        return TemporaryShareCapabilities(False, "invalid_document")
    options = document.get("cli_options")
    p2p_options = options.get("p2p") if isinstance(options, dict) else None
    if not isinstance(p2p_options, list):
        return TemporaryShareCapabilities(False, "missing_options")
    available = {str(option) for option in p2p_options}
    missing = tuple(option for option in _REQUIRED_P2P_OPTIONS if option not in available)
    if missing:
        return TemporaryShareCapabilities(
            False,
            "missing_option",
            str(document.get("app_version") or ""),
            missing,
        )
    try:
        schema = int(document.get("events_schema_version") or 0)
    except (TypeError, ValueError):
        schema = 0
    if schema < _MIN_EVENTS_SCHEMA:
        return TemporaryShareCapabilities(
            False, "events_contract", str(document.get("app_version") or "")
        )
    return TemporaryShareCapabilities(True, app_version=str(document.get("app_version") or ""))


@lru_cache(maxsize=8)
def probe_temporary_capabilities(binary: str) -> TemporaryShareCapabilities:
    """Probe *binary* once per path; missing binary is unsupported, never allowed."""
    if not binary:
        return TemporaryShareCapabilities(False, "missing_binary")
    return _probe(binary)
