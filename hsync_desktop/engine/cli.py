# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Synchronous hsync-client CLI helpers: binary rendezvous/version/capabilities
(with a QSettings-backed probe cache) and the trust-store subcommands.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from hsync_common.constants import HSYNC_VERSION as _EXPECTED_VERSION
from hsync_common.endpoint import format_authority
from hsync_common.fs import file_signature
from hsync_common.protocol.capabilities import (
    CapabilitiesDoc,
    parse_capabilities,
    supports_subcommand,
)
from hsync_common.runtime import platform_tag
from PySide6.QtCore import QObject, QProcess, QSettings, QTimer, Signal, Slot

from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG
from hsync_desktop.subprocess_utils import no_console_kwargs


def _platform_tag() -> str:
    """Platform tag used by both compile scripts (SSOT: hsync_common.runtime)."""
    return platform_tag()


def _run_hsync_capture(
    binary: str, args: list[str], timeout: float = 15.0
) -> subprocess.CompletedProcess[str] | None:
    """Run ``<binary> <args>`` and return the completed process, or None.

    The single subprocess entry point for the CLI helpers: callers decide how to
    treat a non-zero exit and how to read stdout/stderr.
    """
    try:
        return subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            **no_console_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _run_hsync_line(binary: str, args: list[str], timeout: float = 15.0) -> str | None:
    """Run ``<binary> <args>`` and return the last non-empty stdout line, or None."""
    result = _run_hsync_capture(binary, args, timeout)
    if result is None or result.returncode != 0:
        return None
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return lines[-1] if lines else None


def _endpoint_arg(host: str, port: int | None) -> str:
    """``HOST[:PORT]`` for a client trust subcommand (the port is part of it)."""
    return format_authority(host, port) if port else host


def fetch_rendezvous_fingerprint(binary: str, host: str, port: int | None = None) -> str | None:
    """Read a rendezvous-server certificate fingerprint without trusting it (ADR-0035).

    Runs ``hsync trust rendezvous-server fingerprint HOST[:PORT]`` with a bounded
    timeout and returns the canonical fingerprint, or ``None`` when the node cannot
    be reached. Used by the GUI pre-flight so the operator can confirm an unknown
    node before the client is started.
    """
    return _run_hsync_line(
        binary, ["trust", "rendezvous-server", "fingerprint", _endpoint_arg(host, port)]
    )


def fetch_server_fingerprint(binary: str, host: str, port: int | None = None) -> str | None:
    """Read a sync-server certificate fingerprint without trusting it (ADR-0036).

    Runs ``hsync trust server fingerprint HOST[:PORT]`` (raw TLS probe).
    """
    return _run_hsync_line(binary, ["trust", "server", "fingerprint", _endpoint_arg(host, port)])


def _run_hsync_success(binary: str, args: list[str], timeout: float = 15.0) -> bool:
    """Run ``<binary> <args>`` and return True only on a clean exit (code 0)."""
    result = _run_hsync_capture(binary, args, timeout)
    return result is not None and result.returncode == 0


def _run_hsync_json(binary: str, args: list[str], timeout: float = 15.0) -> object | None:
    """Run ``<binary> <args>`` and parse JSON from stdout; None on any failure."""
    result = _run_hsync_capture(binary, args, timeout)
    if result is None or result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout)
    except (ValueError, TypeError):
        return None


def _only_dict_entries(payload: object) -> list[dict] | None:
    """Return the list if *payload* is a list of dicts, else None."""
    if not isinstance(payload, list):
        return None
    return [entry for entry in payload if isinstance(entry, dict)]


def list_rendezvous_trust(binary: str) -> list[dict] | None:
    """Return the rendezvous-server entries (``hsync trust rendezvous-server list --json``)."""
    return _only_dict_entries(
        _run_hsync_json(binary, ["trust", "rendezvous-server", "list", "--json"])
    )


def add_rendezvous_trust(binary: str, host: str, fingerprint: str, port: int | None = None) -> bool:
    """Pin a rendezvous-server fingerprint; True on success."""
    return _run_hsync_success(
        binary, ["trust", "rendezvous-server", "add", _endpoint_arg(host, port), fingerprint]
    )


def remove_rendezvous_trust(binary: str, host: str, port: int | None = None) -> bool:
    """Forget a rendezvous-server pin; True on success."""
    return _run_hsync_success(
        binary, ["trust", "rendezvous-server", "remove", _endpoint_arg(host, port)]
    )


def list_peer_pins(binary: str) -> list[dict] | None:
    """Return the known-peers pins (``hsync trust peer list --json``)."""
    return _only_dict_entries(_run_hsync_json(binary, ["trust", "peer", "list", "--json"]))


def add_peer_pin(binary: str, cid: str, bucket: str, fingerprint: str) -> bool:
    """Pin a P2P peer fingerprint (``hsync trust peer add``); True on success."""
    return _run_hsync_success(
        binary, ["trust", "peer", "add", "--bucket", bucket, cid, fingerprint]
    )


def remove_peer_pin(binary: str, cid: str, bucket: str) -> bool:
    """Forget a P2P peer pin (``hsync trust peer remove``); True on success."""
    return _run_hsync_success(binary, ["trust", "peer", "remove", "--bucket", bucket, cid])


def list_server_trust(binary: str) -> list[dict] | None:
    """Return the sync-server known-hosts entries (``hsync trust server list --json``)."""
    return _only_dict_entries(_run_hsync_json(binary, ["trust", "server", "list", "--json"]))


def add_server_trust(binary: str, host: str, fingerprint: str, port: int | None = None) -> bool:
    """Pin a sync-server fingerprint; True on success."""
    return _run_hsync_success(
        binary, ["trust", "server", "add", _endpoint_arg(host, port), fingerprint]
    )


def remove_server_trust(binary: str, host: str, port: int | None = None) -> bool:
    """Forget a sync-server pin; True on success."""
    return _run_hsync_success(binary, ["trust", "server", "remove", _endpoint_arg(host, port)])


def supports_peer_trust(binary: str | None = None) -> bool:
    """Return True when the binary offers the ``trust`` subcommand.

    An unknown capabilities document (missing/older binary) is treated
    permissively, mirroring the settings-dialog capability gate.
    """
    doc = get_binary_capabilities_cached(binary)
    if doc is None:
        return True
    return supports_subcommand(doc, "trust")


@dataclass(frozen=True)
class ResetStateResult:
    """Outcome of ``hsync state reset`` for one folder.

    ``found`` is False when the folder had no state yet (a successful no-op);
    ``quarantined`` means an unreadable DB was moved aside instead of deleted.
    ``message`` carries the client's own error text (e.g. the lock holder).
    """

    ok: bool
    found: bool = False
    versions: int = 0
    tombstones: int = 0
    quarantined: bool = False
    message: str = ""


def reset_sync_state(binary: str, folder: str, timeout: float = 60.0) -> ResetStateResult:
    """Forget *folder*'s client-side sync state (``hsync state reset --json``).

    Runs with ``--quarantine`` so an unreadable state DB is moved aside instead
    of failing (``quarantined`` then carries the new path). A longer timeout
    than the trust helpers: the command takes the folder's instance lock and
    rewrites a SQLite file, so a large state DB can take a moment. Every
    non-zero exit carries the client's explanation in ``message`` (notably
    "another hsync process is already syncing").
    """
    args = ["state", "reset", "--folder", folder, "--quarantine", "--json"]
    result = _run_hsync_capture(binary, args, timeout)
    if result is None:
        return ResetStateResult(ok=False)
    if result.returncode != 0:
        return ResetStateResult(ok=False, message=_result_message(result))
    try:
        payload = json.loads(result.stdout)
        if not isinstance(payload, dict):
            return ResetStateResult(ok=False)
        return ResetStateResult(
            ok=True,
            found=bool(payload.get("found", False)),
            versions=int(payload.get("versions_deleted", 0) or 0),
            tombstones=int(payload.get("tombstones_deleted", 0) or 0),
            quarantined=bool(str(payload.get("quarantined", "") or "").strip()),
        )
    except (ValueError, TypeError):
        return ResetStateResult(ok=False)


@dataclass(frozen=True)
class TrashEntrySummary:
    """One restorable file, as ``hsync trash list --json`` reports it.

    ``payload_present`` is False when the store kept the record but not the
    bytes (a crash or a hand-edit): the row is listed and cannot be restored.
    """

    path: str
    size: int = 0
    deleted_at: int = 0
    origin: str = "sync"
    entry_id: str = ""
    payload_present: bool = True


@dataclass(frozen=True)
class TrashListResult:
    """Outcome of ``hsync trash list`` (ADR-0056)."""

    ok: bool
    entries: tuple[TrashEntrySummary, ...] = ()
    message: str = ""


@dataclass(frozen=True)
class TrashAddResult:
    """Outcome of ``hsync trash add`` for a batch of paths (ADR-0056).

    The client attempts every path on its own, so one refusal never hides the
    entries that did move: ``added`` is exactly the rows the table may drop, and
    ``failed`` carries the client's own wording per path. ``ok`` is False only
    when the call itself could not run (no binary, timeout, an unparsable
    report); a batch where every path refused is still a completed call.
    """

    ok: bool
    added: tuple[str, ...] = ()
    failed: tuple[tuple[str, str], ...] = ()
    message: str = ""


@dataclass(frozen=True)
class TrashActionResult:
    """Outcome of ``hsync trash restore`` / ``hsync trash empty``.

    ``message`` carries the client's own text, so a refusal (the destination
    exists, the folder is download-only, the copy is corrupt) is shown verbatim
    instead of being re-worded here. ``empty`` also reports how many entries it
    removed and how many bytes it freed, so the caller can word the result in the
    user's own language instead of echoing the client's English stdout.
    """

    ok: bool
    message: str = ""
    removed: int = 0
    freed: int = 0


@dataclass(frozen=True)
class TrashRestoreAllResult:
    """Outcome of ``hsync trash restore --all`` (ADR-0056).

    ``ok`` is False when the batch could not run and when an entry's stored copy
    was unusable (the client keeps a non-zero exit code for that); entries that
    merely stayed behind — a path that exists again, a ``download-only`` folder —
    count in ``skipped`` and leave the run a success. ``restored + skipped +
    failed`` is how many entries the batch covered.
    """

    ok: bool
    restored: int = 0
    skipped: int = 0
    failed: int = 0
    message: str = ""


def _trash_command(command: str, folder: str, trash_dir: str | None) -> list[str]:
    """Build ``hsync trash <command> --folder DIR [--trash-dir DIR]``."""
    args = ["trash", command, "--folder", folder]
    if trash_dir:
        args += ["--trash-dir", trash_dir]
    return args


def _result_message(result: subprocess.CompletedProcess[str] | None) -> str:
    """Last non-empty line of the client's output, for a failed command."""
    if result is None:
        return ""
    lines = [line.strip() for line in (result.stderr or result.stdout).splitlines() if line.strip()]
    return lines[-1] if lines else ""


def list_trash(
    binary: str,
    folder: str,
    *,
    trash_dir: str | None = None,
    timeout: float = 30.0,
) -> TrashListResult:
    """List the files this device deleted and can still restore.

    The store is client-owned, so the GUI never reads it itself: the listing is
    the ``hsync trash list --json`` contract (ADR-0056), which works while a sync
    runs because the command takes no folder lock.
    """
    args = [*_trash_command("list", folder, trash_dir), "--json"]
    result = _run_hsync_capture(binary, args, timeout)
    if result is None or result.returncode != 0:
        return TrashListResult(ok=False, message=_result_message(result))
    try:
        payload = json.loads(result.stdout)
    except (ValueError, TypeError):
        return TrashListResult(ok=False)
    if not isinstance(payload, list):
        return TrashListResult(ok=False)
    entries: list[TrashEntrySummary] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        entries.append(
            TrashEntrySummary(
                path=path,
                size=int(item.get("size") or 0),
                deleted_at=int(item.get("deleted_at") or 0),
                origin=str(item.get("origin") or "sync"),
                entry_id=str(item.get("entry_id") or ""),
                # Absent in a client that predates the field: assume the bytes are
                # there, and let the restore itself report a missing copy.
                payload_present=bool(item.get("payload_present", True)),
            )
        )
    return TrashListResult(ok=True, entries=tuple(entries))


def restore_from_trash(
    binary: str,
    folder: str,
    relpath: str,
    *,
    direction: str = "bidirectional",
    trash_dir: str | None = None,
    timeout: float = 60.0,
) -> TrashActionResult:
    """Put one trashed file back into *folder* (``hsync trash restore``).

    The direction is forwarded because a ``download-only`` folder refuses the
    restore: the mirror rule would delete the file again.
    """
    args = [*_trash_command("restore", folder, trash_dir), relpath, "--direction", direction]
    result = _run_hsync_capture(binary, args, timeout)
    if result is None:
        return TrashActionResult(ok=False)
    if result.returncode != 0:
        return TrashActionResult(ok=False, message=_result_message(result))
    return TrashActionResult(ok=True, message=(result.stdout or "").strip())


def restore_all_from_trash(
    binary: str,
    folder: str,
    *,
    direction: str = "bidirectional",
    trash_dir: str | None = None,
    prefix: str | None = None,
    timeout: float = 900.0,
) -> TrashRestoreAllResult:
    """Put every trashed file of *folder* back (``hsync trash restore``).

    ``--all`` restores the whole store; *prefix* narrows it to one deleted
    folder's subtree (``restore --prefix``). One subprocess for the whole batch:
    after a bulk deletion the store holds hundreds of entries, and each one would
    otherwise cost a process. The wider timeout is the batch. The client answers
    in JSON even when it exits non-zero, so the counts survive a refusal.
    """
    scope = ["--prefix", prefix] if prefix is not None else ["--all"]
    args = [
        *_trash_command("restore", folder, trash_dir),
        *scope,
        "--direction",
        direction,
        "--json",
    ]
    result = _run_hsync_capture(binary, args, timeout)
    if result is None:
        return TrashRestoreAllResult(ok=False)
    try:
        payload = json.loads(result.stdout)
    except (ValueError, TypeError):
        return TrashRestoreAllResult(ok=False, message=_result_message(result))
    if not isinstance(payload, dict):
        return TrashRestoreAllResult(ok=False)
    try:
        return TrashRestoreAllResult(
            ok=result.returncode == 0,
            restored=int(payload.get("restored") or 0),
            skipped=int(payload.get("skipped") or 0),
            failed=int(payload.get("failed") or 0),
        )
    except (TypeError, ValueError):
        return TrashRestoreAllResult(ok=False)


def trash_add(
    binary: str,
    folder: str,
    paths: Sequence[str],
    *,
    trash_dir: str | None = None,
    timeout: float = 900.0,
) -> TrashAddResult:
    """Move files or folders into the device-local trash (``hsync trash add``).

    This is the front-end's delete path (ADR-0056): the client parks the bytes
    and the removal still propagates as a normal deletion, so a path the user
    removed stays restorable from the trash view. A folder is parked file by file
    and then removed. Every path travels as one argv element — no shell, no
    platform helper — so spaces, quotes and non-ASCII names are safe on every
    platform.

    One subprocess for the whole batch: a selection of hundreds of entries would
    otherwise pay the client's start-up once per file. ``--json`` reports which
    paths moved and why the others did not, so the caller drops exactly the rows
    that are gone.
    """
    if not paths:
        return TrashAddResult(ok=True)
    args = [*_trash_command("add", folder, trash_dir), *paths, "--json"]
    result = _run_hsync_capture(binary, args, timeout)
    if result is None:
        return TrashAddResult(ok=False)
    try:
        payload = json.loads(result.stdout)
    except (ValueError, TypeError):
        return TrashAddResult(ok=False, message=_result_message(result))
    if not isinstance(payload, dict):
        return TrashAddResult(ok=False, message=_result_message(result))
    added = tuple(str(item) for item in payload.get("added") or () if str(item))
    failed = [
        (str(item.get("path") or ""), str(item.get("message") or ""))
        for item in payload.get("failed") or ()
        if isinstance(item, dict)
    ]
    return TrashAddResult(ok=True, added=added, failed=tuple(failed))


def empty_trash(
    binary: str,
    folder: str,
    *,
    trash_dir: str | None = None,
    timeout: float = 900.0,
) -> TrashActionResult:
    """Delete this folder's trashed files for good (``hsync trash empty``).

    ``--yes`` because the GUI asked for its own confirmation: the command must
    not prompt a second time on a pipe with no terminal. ``--json`` so the caller
    gets the counts (``removed``/``freed``) instead of the client's English
    summary line. The timeout is the batch: a large store deletes hundreds of
    payloads, and the caller runs the call off the UI thread.
    """
    args = [*_trash_command("empty", folder, trash_dir), "--yes", "--json"]
    result = _run_hsync_capture(binary, args, timeout)
    if result is None:
        return TrashActionResult(ok=False)
    if result.returncode != 0:
        return TrashActionResult(ok=False, message=_result_message(result))
    try:
        payload = json.loads(result.stdout)
    except (ValueError, TypeError):
        return TrashActionResult(ok=True)
    if not isinstance(payload, dict):
        return TrashActionResult(ok=True)
    return TrashActionResult(
        ok=True,
        removed=int(payload.get("removed") or 0),
        freed=int(payload.get("freed") or 0),
    )


def find_hsync_binary() -> str | None:
    """Locate the hsync binary: bundled → PATH → sibling project dist (platform-aware)."""
    bin_name = "hsync.exe" if sys.platform == "win32" else "hsync"

    # 1. Bundled alongside this package
    pkg_root = Path(__file__).resolve().parent.parent
    bundled = pkg_root / "bin" / bin_name
    if bundled.is_file() and os.access(bundled, os.X_OK):
        return str(bundled)

    # 2. On PATH
    on_path = shutil.which("hsync")
    if on_path:
        return on_path

    # 3. Sibling project dist/<os>-<arch>/hsync (development / source tree)
    platform_tag = _platform_tag()
    client_root = pkg_root.parent.parent / "hsync-client"
    sibling = client_root / "dist" / platform_tag / bin_name
    if sibling.is_file() and os.access(sibling, os.X_OK):
        return str(sibling)

    return None


def _parse_version(output: str) -> str | None:
    """Extract the full SemVer from ``--version`` output, or None.

    The prerelease/build suffix is part of the version an installation actually
    reports: ``hsync 1.1.0-beta.1`` must display ``1.1.0-beta.1``, not the bare
    core, or the About window shows an engine version that differs from the app
    version it was built and shipped with.
    """
    match = re.search(r"(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)", output)
    return match.group(1) if match else None


def get_binary_version(binary_path: str) -> str | None:
    """Return the semantic version reported by the hsync binary, or None.

    Runs ``<binary> --version`` and parses the ``hsync X.Y.Z`` output. Returns
    None when the binary cannot be executed or its output cannot be parsed.
    """
    try:
        result = subprocess.run(
            [binary_path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            **no_console_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return _parse_version(f"{result.stdout}\n{result.stderr}")


def get_binary_capabilities(binary_path: str | None = None) -> CapabilitiesDoc | None:
    """Return the capabilities document advertised by the hsync binary, or None.

    Runs ``<binary> --capabilities-json`` and validates its output against the
    shared schema. Returns None when the binary is missing, cannot be executed,
    or emits an unparseable/unsupported document — the UI then degrades to a
    best-effort, fully-enabled state.
    """
    path = binary_path or find_hsync_binary()
    if not path:
        return None
    raw = _get_binary_capabilities_raw(path)
    if raw is None:
        return None
    return parse_capabilities(raw)


def _get_binary_capabilities_raw(path: str) -> str | None:
    """Run ``<path> --capabilities-json`` and return the raw stdout, or None."""
    try:
        result = subprocess.run(
            [path, "--capabilities-json"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
            **no_console_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout


def is_binary_version_compatible(binary_version: str) -> bool:
    """Return True when *binary_version* shares the desktop's major version."""
    return binary_version.split(".", maxsplit=1)[0] == _EXPECTED_VERSION.split(".")[0]


# ─── Binary-probe cache (QSettings) ──────────────────────────────────────────

_VERSION_CACHE_KEY = "binary/version_cache"
_CAPABILITIES_CACHE_KEY = "binary/capabilities_cache"
# Payload generation of the probe cache. A cached entry from an older generation
# is ignored (and rewritten on the next probe) instead of being trusted: the
# value's meaning can change with the parser, and a same-binary entry would
# otherwise keep serving the old meaning forever.
_PROBE_CACHE_SCHEMA = 2


def _probe_settings() -> QSettings:
    """Return the QSettings used for binary-probe caching (patchable in tests)."""
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


def _read_probe_cache(key: str, path: str) -> str | None:
    """Return the cached raw value for *key* if it still matches *path*.

    The entry is considered fresh only while the on-disk binary's
    ``(size, mtime_ns)`` match the values captured at caching time, so a
    replaced bundled binary can never be served a stale probe result; an entry
    written by an older cache generation is ignored as well.
    """
    stat = file_signature(path)
    if stat is None:
        return None
    size, mtime_ns = stat
    raw_value = _probe_settings().value(key, "")
    raw = raw_value if isinstance(raw_value, str) else ""
    try:
        payload = json.loads(raw) if raw else None
    except (ValueError, TypeError):
        return None
    if (
        isinstance(payload, dict)
        and payload.get("schema") == _PROBE_CACHE_SCHEMA
        and payload.get("path") == path
        and payload.get("size") == size
        and payload.get("mtime_ns") == mtime_ns
    ):
        value = payload.get("value")
        return value if isinstance(value, str) else None
    return None


def _write_probe_cache(key: str, path: str, value: str) -> None:
    """Persist *value* for *key* together with the current ``(size, mtime_ns)``."""
    stat = file_signature(path)
    if stat is None:
        return
    size, mtime_ns = stat
    _probe_settings().setValue(
        key,
        json.dumps(
            {
                "schema": _PROBE_CACHE_SCHEMA,
                "path": path,
                "size": size,
                "mtime_ns": mtime_ns,
                "value": value,
            }
        ),
    )


def get_binary_version_cached(binary_path: str) -> str | None:
    """Return ``get_binary_version(binary_path)`` with a QSettings-backed cache."""
    cached = _read_probe_cache(_VERSION_CACHE_KEY, binary_path)
    if cached is not None:
        return cached
    version = get_binary_version(binary_path)
    if version is not None:
        _write_probe_cache(_VERSION_CACHE_KEY, binary_path, version)
    return version


def get_binary_capabilities_cached(binary_path: str | None = None) -> CapabilitiesDoc | None:
    """Return ``get_binary_capabilities`` with a QSettings-backed cache.

    Only a successfully parsed document is cached; a cache hit that no longer
    parses falls through to a fresh probe (never serving a corrupt value).
    """
    path = binary_path or find_hsync_binary()
    if not path:
        return None
    raw = _read_probe_cache(_CAPABILITIES_CACHE_KEY, path)
    if raw is not None:
        doc = parse_capabilities(raw)
        if doc is not None:
            return doc
    raw = _get_binary_capabilities_raw(path)
    if raw is None:
        return None
    doc = parse_capabilities(raw)
    if doc is not None:
        _write_probe_cache(_CAPABILITIES_CACHE_KEY, path, raw)
    return doc


class BinaryVersionProbe(QObject):
    """Resolve the bundled binary's version without blocking the event loop.

    On a cache hit the result is emitted immediately (synchronously); on a miss a
    ``QProcess`` runs ``--version`` in the background and emits when it finishes,
    persisting the result so subsequent launches are instant. A hung binary is
    killed after ``_VERSION_PROBE_TIMEOUT_MS`` and the result degrades to ``""``
    (treated as compatible), mirroring the synchronous probe's 5 s timeout.
    """

    finished = Signal(str)  # the version string, or "" when undeterminable

    _VERSION_PROBE_TIMEOUT_MS = 5000

    def __init__(self, binary_path: str | None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._binary_path = binary_path
        self._path: str | None = None
        self._process: QProcess | None = None
        self._done = False
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.setInterval(self._VERSION_PROBE_TIMEOUT_MS)
        self._timeout.timeout.connect(self._on_timeout)

    def start(self) -> None:
        path = self._binary_path or find_hsync_binary()
        if not path:
            self._done = True
            self.finished.emit("")
            return
        self._path = path
        cached = _read_probe_cache(_VERSION_CACHE_KEY, path)
        if cached is not None:
            self._done = True
            self.finished.emit(cached)
            return
        process = QProcess(self)
        self._process = process
        process.setProgram(path)
        process.setArguments(["--version"])
        process.finished.connect(self._on_finished)
        process.start()
        self._timeout.start()

    @Slot()
    def _finish(self, version: str) -> None:
        if self._done:
            return
        self._done = True
        self._timeout.stop()
        self.finished.emit(version)

    @Slot()
    def _on_finished(self) -> None:
        process = self._process
        if process is None:
            return
        stdout = cast(bytes, process.readAllStandardOutput().data()).decode(errors="replace")
        stderr = cast(bytes, process.readAllStandardError().data()).decode(errors="replace")
        version = _parse_version(f"{stdout}\n{stderr}") or ""
        if version and self._path:
            _write_probe_cache(_VERSION_CACHE_KEY, self._path, version)
        self._finish(version)

    @Slot()
    def _on_timeout(self) -> None:
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
        self._finish("")
