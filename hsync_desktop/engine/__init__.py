# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""HSYNC engine package: synchronous CLI helpers and the subprocess bridge.

Re-exports the engine's public surface: ``from hsync_desktop.engine import ...``
is the single import path.
"""

from hsync_desktop.engine.async_probe import AsyncCall, AsyncProbe, ProbeOutcome
from hsync_desktop.engine.cli import (
    BinaryVersionProbe,
    ResetStateResult,
    TrashActionResult,
    TrashAddResult,
    TrashListResult,
    TrashRestoreAllResult,
    add_peer_pin,
    add_rendezvous_trust,
    add_server_trust,
    empty_trash,
    fetch_rendezvous_fingerprint,
    fetch_server_fingerprint,
    find_hsync_binary,
    get_binary_capabilities,
    get_binary_capabilities_cached,
    is_binary_version_compatible,
    list_peer_pins,
    list_rendezvous_trust,
    list_server_trust,
    list_trash,
    remove_peer_pin,
    remove_rendezvous_trust,
    remove_server_trust,
    reset_sync_state,
    restore_all_from_trash,
    restore_from_trash,
    supports_peer_trust,
    trash_add,
)
from hsync_desktop.engine.device import DeviceInfo, rename_device, show_device
from hsync_desktop.engine.endpoints import (
    SERVER_DEFAULT_PORT,
    build_probe_ssl_context,
    normalize_rendezvous_server_endpoints,
    normalize_server_endpoint,
)
from hsync_desktop.engine.launch import EngineLaunchProfile
from hsync_desktop.engine.launch_snapshot import LaunchSnapshot
from hsync_desktop.engine.manual_command import ManualCommand, build_manual_command
from hsync_desktop.engine.probes import (
    REASON_NAME_TAKEN,
    REASON_QUOTA,
    REASON_TRY_LATER,
    REASON_UNREACHABLE,
    ServerProbeResult,
    create_server_bucket,
    fetch_server_certificate,
    probe_server_bucket,
    probe_server_bucket_access,
    probe_server_health,
    rendezvous_probe_outcome,
    server_failure_reason,
)
from hsync_desktop.engine.process import (
    HsyncEngine,
    TransferStats,
    apply_settings_env,
    write_secret_pipe,
)
from hsync_desktop.engine.share_access import (
    ShareTrust,
    check_share_access,
    provision_share_bucket,
)

__all__ = [
    "REASON_NAME_TAKEN",
    "REASON_QUOTA",
    "REASON_TRY_LATER",
    "REASON_UNREACHABLE",
    "SERVER_DEFAULT_PORT",
    "AsyncCall",
    "AsyncProbe",
    "BinaryVersionProbe",
    "DeviceInfo",
    "EngineLaunchProfile",
    "HsyncEngine",
    "LaunchSnapshot",
    "ManualCommand",
    "ProbeOutcome",
    "ResetStateResult",
    "ServerProbeResult",
    "ShareTrust",
    "TransferStats",
    "TrashActionResult",
    "TrashAddResult",
    "TrashListResult",
    "TrashRestoreAllResult",
    "add_peer_pin",
    "add_rendezvous_trust",
    "add_server_trust",
    "apply_settings_env",
    "build_manual_command",
    "build_probe_ssl_context",
    "check_share_access",
    "create_server_bucket",
    "empty_trash",
    "fetch_rendezvous_fingerprint",
    "fetch_server_certificate",
    "fetch_server_fingerprint",
    "find_hsync_binary",
    "get_binary_capabilities",
    "get_binary_capabilities_cached",
    "is_binary_version_compatible",
    "list_peer_pins",
    "list_rendezvous_trust",
    "list_server_trust",
    "list_trash",
    "normalize_rendezvous_server_endpoints",
    "normalize_server_endpoint",
    "probe_server_bucket",
    "probe_server_bucket_access",
    "probe_server_health",
    "provision_share_bucket",
    "remove_peer_pin",
    "remove_rendezvous_trust",
    "remove_server_trust",
    "rename_device",
    "rendezvous_probe_outcome",
    "reset_sync_state",
    "restore_all_from_trash",
    "restore_from_trash",
    "server_failure_reason",
    "show_device",
    "supports_peer_trust",
    "trash_add",
    "write_secret_pipe",
]
