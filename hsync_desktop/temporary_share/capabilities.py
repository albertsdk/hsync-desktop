# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Affirmative capability probe for the temporary-sharing client contract.

A temporary share needs more than a binary that starts: the shipped client must
advertise every option the session relies on and the UI-events schema that
carries ``temporary_host_ready``. The shared capability helpers treat a missing
document as permissive; this probe does the opposite and reports a reason, so
the Desktop can disable the feature instead of silently starting an
unsupported run.

Consumers: ``hsync_desktop.main_window.temporary_share`` (before a session is
created) and the File actions (reason shown when unsupported).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from hsync_common.protocol.capabilities import supports_cli_option

from hsync_desktop.engine.cli import get_binary_capabilities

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
    "--device-name",
    "--deletion-policy",
    "--allow-deletions",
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
    document = get_binary_capabilities(binary)
    if document is None:
        return TemporaryShareCapabilities(False, "probe_failed")
    app_version = document["app_version"]
    missing = tuple(
        option
        for option in _REQUIRED_P2P_OPTIONS
        if not supports_cli_option(document, option, "p2p")
    )
    if missing:
        return TemporaryShareCapabilities(False, "missing_option", app_version, missing)
    if document["events_schema_version"] < _MIN_EVENTS_SCHEMA:
        return TemporaryShareCapabilities(False, "events_contract", app_version)
    return TemporaryShareCapabilities(True, app_version=app_version)


@lru_cache(maxsize=8)
def probe_temporary_capabilities(binary: str) -> TemporaryShareCapabilities:
    """Probe *binary* once per path; missing binary is unsupported, never allowed."""
    if not binary:
        return TemporaryShareCapabilities(False, "missing_binary")
    return _probe(binary)
