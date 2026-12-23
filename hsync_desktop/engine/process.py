# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
HSYNC Engine - subprocess bridge to hsync-client.

Manages the hsync-client binary as a child process and consumes the structured
JSON-Lines status events it publishes on a dedicated channel (``--events-json-fd``),
mapping each event to a Qt signal so the UI can react to state changes.
The stdout stream is captured purely as a diagnostic log feed.

Secret and event transport is POSIX pipe file descriptors, which Windows cannot
carry: ``CreateProcess`` inherits handles but not the C runtime fd table, so a
child cannot reopen an inherited fd, and QProcess offers no fd handoff. On
Windows the desktop therefore delivers secrets through the process environment
and the events channel through the child's stderr (fd 2), a standard handle that
is always inherited — including across the PyInstaller one-file bootloader.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar, Literal
from urllib.parse import urlparse

from hsync_common.exit_codes import ExitCode
from hsync_common.logger import LOG_LINE_RE
from hsync_common.protocol.events import (
    EVENTS_SCHEMA_VERSION,
    UiEventDict,
    UiEventName,
    parse_event_line,
)
from hsync_common.protocol.rdv_tokens import MIN_GROUP_KEY_CHARS
from PySide6.QtCore import (
    QObject,
    QProcess,
    QProcessEnvironment,
    QSettings,
    QSocketNotifier,
    QTimer,
    Signal,
    SignalInstance,
    Slot,
)

from hsync_desktop.ansi import strip_sgr
from hsync_desktop.app_settings import app_settings, is_p2p_enabled
from hsync_desktop.config import (
    DEFAULT_P2P_PEER_READ_CAP,
    DEFAULT_P2P_PEER_SOURCES_MAX,
    DEFAULT_P2P_RENDEZVOUS_TRUST,
    DEFAULT_SERVER_TRUST,
    normalize_trust_value,
)
from hsync_desktop.crypto import load_secret
from hsync_desktop.engine.cli import find_hsync_binary
from hsync_desktop.engine.launch import EngineLaunchProfile
from hsync_desktop.engine.launch_snapshot import LaunchSnapshot
from hsync_desktop.engine.secret_env import (
    API_KEY_ENV_VAR,
    P2P_KEY_ENV_VAR,
    P2P_PASSPHRASE_ENV_VAR,
)
from hsync_desktop.engine.transport import (
    API_KEY_FD_OPTION,
    EVENTS_JSON_FD_OPTION,
    P2P_KEY_FD_OPTION,
    P2P_PASSPHRASE_FD_OPTION,
)
from hsync_desktop.i18n import tr
from hsync_desktop.subprocess_utils import create_no_window, no_console_kwargs

# How many client output lines are kept during the startup phase, so a
# failure report can show the client's own diagnostic instead of a bare exit
# code. The tail is discarded as soon as the engine reports readiness.
_STARTUP_TAIL_LINES = 40

# ``sync_complete`` counters, typed as ``UiEventDict`` keys.
_SYNC_COUNTER_KEYS: tuple[
    Literal["downloaded", "uploaded", "deleted", "renamed", "skipped", "failed", "conflicts"],
    ...,
] = ("downloaded", "uploaded", "deleted", "renamed", "skipped", "failed", "conflicts")
# Present only on an upload-only p2p cycle.
_SEND_COUNTER_KEYS: tuple[Literal["send_accepted", "send_ignored"], ...] = (
    "send_accepted",
    "send_ignored",
)

# How many client ERROR/CRITICAL messages are retained for the *whole* run. The
# startup tail is gone at readiness, so it cannot explain a fatal exit that
# happens afterwards (a refusal to take the folder's instance lock, a failed
# trust/connectivity resolution, an unexpected exception).
_RECENT_ERROR_LINES = 5

# The client's documented exit-code contract lives in the shared
# ``hsync_common.exit_codes.ExitCode``: 1 is a fatal error — invalid
# configuration, unreachable server, authentication failure, directory lock held
# by another process, unexpected exception — while 2..6 are verdicts of a
# *completed* cycle and never a failure to report here.

# The shared log-line grammar (``hsync_common.logger.LOG_LINE_RE``) parses the
# client's ``[pid] [cid]`` lines; the same grammar covers the desktop's own
# ``[pid] [desktop]`` ones, so no consumer re-encodes the shape. The client
# colorizes its output (``--color=always``), so the escapes are stripped before
# matching.
_RECENT_ERROR_LEVELS = ("ERROR", "CRITICAL")

# Stop escalation timings (milliseconds). ``request_stop`` sends SIGTERM and
# returns at once, so the GUI stays responsive; the grace timer escalates to
# ``kill()`` and the safety timer declares the run stopped if the child still
# never reports ``finished`` (see ``HsyncEngine.stop_timeout``).
_STOP_GRACE_MS = 5000
_STOP_SAFETY_MS = 3000

# Windows cannot carry inherited pipe fds across QProcess + the PyInstaller
# one-file bootloader (see the module docstring), so the secret/event transport
# switches to the environment and stderr there.
_IS_WINDOWS = os.name == "nt"


def _read_process_parents() -> dict[int, int]:
    """Return the current ``pid -> ppid`` table (best-effort).

    Read from ``/proc`` on Linux; macOS/BSD have no ``/proc`` for other
    processes, so ``ps -eo pid=,ppid=`` is the fallback. Windows returns an
    empty table: there the tree is terminated atomically with ``taskkill /T``
    (``_taskkill_tree``) instead of per-PID signalling.
    """
    table: dict[int, int] = {}
    if _IS_WINDOWS:
        # Windows has no ``ps`` with this syntax; tree signalling stays off and
        # the engine stops only the QProcess child, as before.
        return table
    proc_dir = Path("/proc")
    if proc_dir.is_dir():
        for entry in os.listdir(proc_dir):
            if not entry.isdigit():
                continue
            try:
                stat = (proc_dir / entry / "stat").read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            # ``stat`` is ``pid (comm) state ppid ...``; ``comm`` may contain
            # spaces but never a closing paren, so everything after the last
            # ``)`` is the positional fields from ``state`` onward.
            try:
                rest = stat[stat.rfind(")") + 2 :].split()
                table[int(entry)] = int(rest[1])
            except (ValueError, IndexError):
                continue
        return table
    import subprocess

    try:
        out = subprocess.run(
            ["ps", "-eo", "pid=,ppid="],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2:
            try:
                table[int(parts[0])] = int(parts[1])
            except ValueError:
                continue
    return table


def list_process_descendants(pid: int) -> list[int]:
    """Return the live descendants of *pid*, deepest first (``[]`` when none).

    Bottom-up ordering lets a stop signal reach a leaf (the resource tracker
    or a worker) before its parent, so the payload that owns the instance lock
    shuts down cleanly before the bootloader waiting on it exits. ``pid``
    itself is never included.
    """
    children: dict[int, list[int]] = {}
    for child, parent in _read_process_parents().items():
        children.setdefault(parent, []).append(child)
    result: list[int] = []
    seen: set[int] = {pid}
    stack: list[tuple[int, bool]] = [(pid, False)]
    while stack:
        node, expanded = stack.pop()
        if expanded:
            if node != pid:
                result.append(node)
            continue
        stack.append((node, True))
        for child in children.get(node, ()):
            if child not in seen:
                seen.add(child)
                stack.append((child, False))
    return result


def _signal_process_tree(pid: int, signum: int) -> None:
    """Send *signum* to *pid* and every descendant, deepest first (best-effort).

    The QProcess child of a PyInstaller one-file binary is the bootloader; the
    real client (and the instance-lock holder) is a forked payload underneath
    it, invisible to ``QProcess``. A stop that touches only the bootloader
    leaves that payload running and the directory locked, so the next start is
    refused. A per-PID ``os.kill`` failure (the process already exited) leaves
    the rest of the tree untouched. Windows is handled by ``_taskkill_tree``.
    """
    for target in (*list_process_descendants(pid), pid):
        with contextlib.suppress(OSError, ValueError):
            os.kill(target, signum)


def _taskkill_tree(pid: int) -> None:
    """Force-end *pid* and its descendants with ``taskkill /T /F`` (Windows only).

    ``taskkill`` walks the real process tree, so the PyInstaller payload that
    owns the instance lock dies with the bootloader. ``/F`` is always required:
    without it ``taskkill`` only posts ``WM_CLOSE``, which the console-subsystem
    client never receives. The graceful step is the stdin ``STOP`` command sent
    by ``HsyncEngine._send_stop_signal``; this is the escalation. A non-zero
    exit (process already gone) is not an error here. ``CREATE_NO_WINDOW`` keeps
    the tool's own console hidden.
    """
    import subprocess

    cmd = ["taskkill", "/PID", str(pid), "/T", "/F"]
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            cmd,
            capture_output=True,
            check=False,
            timeout=5,
            **no_console_kwargs(),
        )


def write_secret_pipe(secret: str) -> int:
    """Write *secret* into a pipe; return the inheritable read fd.

    The write end is closed before return so a reader sees EOF after the
    bytes. The read end is marked inheritable for QProcess fork+exec
    (Python 3.4+ file descriptors are close-on-exec by default). The
    parent must close the returned fd after the child has started.

    Consumers: ``HsyncEngine.start`` (``API_KEY_FD_OPTION`` /
    ``P2P_KEY_FD_OPTION``).
    """
    read_fd, write_fd = os.pipe()
    os.set_inheritable(read_fd, True)
    try:
        os.write(write_fd, secret.encode("utf-8"))
    finally:
        os.close(write_fd)
    return read_fd


def _close_fd_quietly(fd: int | None) -> None:
    """Close *fd* if set; an already-closed descriptor is not an error here."""
    if fd is None:
        return
    with contextlib.suppress(OSError):
        os.close(fd)


def _forward_secret(
    value: str,
    *,
    env_var: str,
    option: str,
    env: QProcessEnvironment,
    pipe_args: list[str],
    pipe_fds: list[int],
) -> None:
    """Deliver a secret via the environment (Windows) or an inherited pipe fd."""
    if _IS_WINDOWS:
        env.insert(env_var, value)
        return
    read_fd = write_secret_pipe(value)
    pipe_fds.append(read_fd)
    pipe_args.extend([option, str(read_fd)])


_TRANSFER_ARROWS = {"download": "↓", "upload": "↑"}


# ─── Stats dataclass ────────────────────────────────────────────────────────


@dataclass
class TransferStats:
    """Cumulative transfer statistics for the current engine session.

    ``files_sent`` / ``files_received`` count the *distinct* file paths moved
    (a repeated or renamed transfer of the same file stays one), derived from
    the path sets. ``bytes_sent`` / ``bytes_received`` sum every completed
    content transfer, repeats included.
    """

    bytes_sent: int = 0
    bytes_received: int = 0
    sent_paths: set[str] = field(default_factory=set)
    received_paths: set[str] = field(default_factory=set)

    @property
    def files_sent(self) -> int:
        return len(self.sent_paths)

    @property
    def files_received(self) -> int:
        return len(self.received_paths)

    def record_content(self, op: str, key: str, size: int) -> None:
        """Record one completed content transfer of *key*.

        *op* is ``"upload"`` or ``"download"``. Bytes are always summed; the
        path joins the distinct-file set (and the count) only when non-empty, so
        a malformed event without a path never inflates the file total.
        """
        if op == "download":
            self.bytes_received += size
            if key:
                self.received_paths.add(key)
        elif op == "upload":
            self.bytes_sent += size
            if key:
                self.sent_paths.add(key)

    def follow_rename(self, src_key: str, dst_key: str) -> None:
        """Move tracked identity from *src_key* to *dst_key* after a rename.

        Handles a file (exact key) and a directory (every ``src_key + "/"``
        descendant). An untracked source is a no-op, so a rename never invents a
        transferred file.
        """
        if not src_key or src_key == dst_key:
            return
        prefix = src_key + "/"
        for paths in (self.sent_paths, self.received_paths):
            moved = [p for p in paths if p == src_key or p.startswith(prefix)]
            for old in moved:
                paths.discard(old)
                paths.add(dst_key + old[len(src_key) :])

    def reset(self) -> None:
        self.bytes_sent = self.bytes_received = 0
        self.sent_paths.clear()
        self.received_paths.clear()


def p2p_secret_mode(secret: str, stored_mode: str) -> str:
    """Return the input mode to use for *secret*: ``"passphrase"`` or ``"raw"``.

    A raw group key must reach the client's floor
    (``hsync_common.protocol.rdv_tokens::MIN_GROUP_KEY_CHARS``, enforced on
    ``--p2p-key-fd``/``HSYNC_P2P_KEY``), so a secret shorter than that cannot be
    one: it is a shared password and must travel as ``--p2p-passphrase-fd`` so
    the client derives the group key from it. Legacy installs that stored a short
    secret with ``key_mode=raw`` (written before passphrases existed) therefore
    keep working instead of aborting at startup with the engine's
    "group key must be at least 32 characters" error.

    A secret that is neither long enough for a raw key nor an acceptable
    passphrase (``MIN_GROUP_PASSPHRASE_CHARS``, plus the weak-value rules) is
    still reported by the client, whose message is the actionable one.
    """
    if stored_mode == "passphrase":
        return "passphrase"
    return "raw" if len(secret) >= MIN_GROUP_KEY_CHARS else "passphrase"


def p2p_secret_option(key_mode: str) -> str:
    """Return the CLI fd flag matching the resolved secret input mode.

    ``passphrase`` sends the user password (the client derives the group key);
    ``raw`` sends the group key itself. Use
    :func:`p2p_secret_mode` to resolve the mode from the stored value.
    """
    return P2P_PASSPHRASE_FD_OPTION if key_mode == "passphrase" else P2P_KEY_FD_OPTION


def p2p_secret_env_var(key_mode: str) -> str:
    """Return the environment variable matching the resolved secret input mode.

    The Windows transport delivers the p2p secret through the environment
    instead of an fd; this mirrors :func:`p2p_secret_option` so the two
    transport mappings stay in lockstep.
    """
    return P2P_PASSPHRASE_ENV_VAR if key_mode == "passphrase" else P2P_KEY_ENV_VAR


# The client's explicit acknowledgement for a p2p run without a shared
# password. Shared with the portable command template so the two agree.
KEYLESS_P2P_FLAG = "--allow-unauthenticated-p2p"


def apply_settings_env(env: QProcessEnvironment, s: QSettings) -> None:
    """Insert the GUI-configured environment variables into *env*.

    Reads the QSettings values that hsync-client consumes from the process
    environment (no CLI flag exists for them) and inserts them when set:

    * ``HSYNC_SERVER_URL`` (``connection/server_url``) — the sync-server
      channel: the client CLI takes the bare host, so the full (validated)
      URL travels through the environment;
    * ``HSYNC_NTP_HOSTS`` (``p2p/ntp_hosts``, ADR-0023) — SNTP host list for
      the p2p-mode clock-offset probe.

    ``insert()`` overwrites any pre-existing value: the GUI setting is the
    user's explicit choice and wins over the ambient environment.
    """
    server_url = str(s.value("connection/server_url", "", str)).strip()
    if server_url:
        env.insert("HSYNC_SERVER_URL", server_url)
    # Server TLS trust policy (ADR-0036): env-driven like the rendezvous policy,
    # so the client's EnvSettings reads it and no CLI flag/gate is involved. The
    # pin itself lives in the shared server known-hosts store.
    env.insert(
        "HSYNC_SERVER_TRUST",
        normalize_trust_value(str(s.value("connection/server_trust", DEFAULT_SERVER_TRUST, str))),
    )
    # ADR-0023: SNTP host list for p2p-mode clock correction.
    ntp_hosts = str(s.value("p2p/ntp_hosts", "", str)).strip()
    if ntp_hosts:
        env.insert("HSYNC_NTP_HOSTS", ntp_hosts)
    # Cross-network rendezvous: the discovery servers travel through the
    # environment as an ordered, comma-separated HOST[:PORT] list (exactly the
    # grammar of the client's option, so no argument plumbing is needed). UPnP
    # is sent explicitly so the user's choice wins over the plan default.
    # Direct mode only: Settings keeps the field when the mode switches to
    # server, and the server run must not receive (and validate) a leftover.
    rendezvous_servers = str(s.value("p2p/rendezvous_server_endpoints", "", str)).strip()
    if rendezvous_servers and is_p2p_enabled(s):
        env.insert("HSYNC_RENDEZVOUS_SERVER_ENDPOINTS", rendezvous_servers)
        env.insert(
            "HSYNC_MAP_DATA_PORT",
            "true" if bool(s.value("p2p/upnp_enabled", True, bool)) else "false",
        )
        # Trust policy (ADR-0035): the GUI cannot answer the client's terminal
        # prompt, so it always sends an explicit policy. The pin itself lives in
        # the shared known-hosts store (managed by the client CLI / the GUI's
        # "Manage trusted keys" dialog), not in a GUI-only setting.
        env.insert(
            "HSYNC_RENDEZVOUS_SERVER_TRUST",
            normalize_trust_value(
                str(s.value("p2p/rendezvous_server_trust", DEFAULT_P2P_RENDEZVOUS_TRUST, str))
            ),
        )
    # The p2p serving caps are env-only (no CLI flag); the three role switches
    # travel as --no-serve-peer-blocks/--no-fetch-from-peers/
    # --no-publish-inventory. Only meaningful in p2p mode.
    if is_p2p_enabled(s):
        env.insert(
            "HSYNC_P2P_PEER_READ_CAP",
            str(s.value("p2p/peer_read_cap", DEFAULT_P2P_PEER_READ_CAP, int)),
        )
        env.insert(
            "HSYNC_P2P_PEER_SOURCES_MAX",
            str(s.value("p2p/peer_sources_max", DEFAULT_P2P_PEER_SOURCES_MAX, int)),
        )


class HsyncEngine(QObject):
    """
    Manages the hsync-client subprocess.

    Start/stop the binary, capture log output in real-time, parse
    status information and expose it via Qt signals.
    """

    # ── Signals ──────────────────────────────────────────────────────────
    log_received = Signal(str)  # raw log line
    # A structured event whose payload could not be dispatched (malformed
    # JSON types). The payload is not a log line: the window renders it as its
    # own ``[EVENT ERROR]`` line, because only the UI layer owns presentation.
    event_error = Signal(str)  # truncated event payload
    status_changed = Signal(str)  # link state: disconnected|connecting|connected|waiting|error
    activity_changed = Signal(str)  # data-movement phase: syncing|idle
    peers_changed = Signal(int, int)  # connected clients, total clients (self included)
    master_changed = Signal(bool)  # True ⇒ this client is master
    bucket_detected = Signal(str)  # bucket name
    group_detected = Signal(str)  # p2p group name
    rendezvous_changed = Signal(
        str, str
    )  # plan ("mdns"|"mdns+rendezvous"), rendezvous host ("" without one)
    file_transferred = Signal(
        str, str, int, str
    )  # direction ("↓"|"↑"|"✕"), bucket-relative path, size, transfer id
    file_renamed = Signal(str, str)  # old bucket-relative path, new bucket-relative path
    directory_created = Signal(str)  # bucket-relative directory path
    # An empty directory is synchronised as its internal ``.hsynckeep`` sentinel,
    # which never becomes a file row: this carries the directory's own verdict
    # (path, state) so the window settles the folder row it belongs to.
    directory_status = Signal(str, str, str)  # directory path, state, comparison_id
    # filepath, transferred, total, op ("download"|"upload") — a download has
    # no local row yet, so the panel needs the direction to create one.
    file_progress = Signal(
        str, int, int, str, str, str
    )  # path, transferred, total, op, peer_cid, transfer_id
    sync_completed = Signal(dict)  # a full sync cycle finished, with its counters
    folder_size_changed = Signal(int, int)  # (local_bytes, total_bytes)
    transfer_failed = Signal(
        str, str, str, str
    )  # op ("download"|"upload"), bucket-relative path, message, transfer id
    # A transfer attempt that ended because the source no longer holds the
    # version its listing described: op, bucket-relative path, how many
    # deferrals the path is in a row, and the window (seconds) it is parked for.
    # Not a failure: the row is closed as waiting and retried once the writer
    # settles.
    transfer_deferred = Signal(str, str, int, float, str)
    sync_paused = Signal(str, int, int, str)  # reason, deletes, population, side
    # error message + reason + transport code: reason "" (generic), "connection"
    # (network failure in preview/sync), "process" (QProcess error), "start"
    # (engine launch failure). code is the client's stable ConnectionErrorCode
    # value when reason is "connection", "" otherwise.
    error_occurred = Signal(str, str, str, str)  # message, reason, code, comparison_id
    # A non-fatal condition the engine keeps running through (a degraded file
    # watcher, an unreachable rendezvous): message, the stable ``source``
    # identifier the client reported and whether it heals itself (the event's
    # explicit ``transient`` flag). The client already deduplicates them per
    # (source, message) window, so this signal is never a flood. The last argument
    # carries the machine-readable detail the UI renders from: ``reason`` (a
    # WarningReason case class) plus the facts its sentence interpolates
    # (``needed``/``limit``, ``path``, ``count``, ``port``, ``url``,
    # ``fingerprint``, ``peer_cid``).
    warning_occurred = Signal(str, str, bool, dict)
    warning_cleared = Signal(str)  # the condition a warning reported no longer holds
    auth_error_occurred = Signal(str, str)  # message, comparison_id ("" when unscoped)
    auth_required_occurred = Signal(str)  # a shared key is required but missing
    security_rejected = Signal(str, str, str)  # unsafe remote path rejected (op, path, message)
    path_not_found = Signal(str)  # shared path does not exist
    process_finished = Signal(int, str)  # exit code, exit status description
    # The child never reported ``finished`` after the stop escalation reached
    # ``kill()``: the engine declared the run stopped itself. The window restores
    # its stopped UI and warns instead of staying on "Stopping…" forever.
    stop_timeout = Signal()
    # ``is_running`` changed: emitted wherever the run state flips (start, the
    # process end, the stop timeout), so a view can follow it live.
    running_changed = Signal(bool)
    # The process exited before it reported readiness (exit code, captured
    # stdout/stderr tail). A config error exits *normally* with a non-zero code,
    # so ``process_finished`` alone cannot tell it apart from a clean stop.
    startup_failed = Signal(int, str)
    # The process exited with the documented FATAL code *after* readiness, with
    # nothing else reported: exit code, last client ERROR/CRITICAL message ("" if
    # it logged none). The startup safety net only covers exits before the
    # ``ready`` marker, and a normal exit with code 1 would otherwise look like a
    # clean stop — leaving the reason in the log only.
    fatal_exit = Signal(int, str)
    master_conflict = Signal(str, str, str)  # conflict_type, peer_cid, peer_address
    no_master_warning = Signal(str, str)  # detail, reason (no_peers|no_eligible)
    no_peers_warning = Signal(str)  # a p2p one-shot found no peer to sync with
    conflict_resolved = Signal(str, str)  # filepath, conflict_copy path
    duplicate_identity = Signal(str, str)  # peer_cid, peer_address (cloned device ID)
    # Trust refusal events (SSH-style): the GUI must answer instead of the
    # terminal. Scope is "master" (P2P pin), "rendezvous" or "server" (known-hosts).
    pairing_needed = Signal(str, str, str, str)  # scope, peer_cid, peer_address, fingerprint
    fingerprint_changed = Signal(str, str, str, str)  # scope, peer_cid, peer_address, fingerprint

    # Comparison signals. The client tags each burst with a comparison id and a
    # producer; a front-end routes preview and serving bursts through these two
    # signals so an obsolete burst can never settle another one.
    preview_started = Signal(dict)
    preview_ended = Signal(dict)
    status_pass_started = Signal(dict)
    status_pass_ended = Signal(dict)
    # Authoritative p2p roster snapshot (server mode keeps peers_changed) and the
    # local observer's sidebar CID, so the window can mark "this device".
    group_presence = Signal(dict, str)
    # A temporary-share creator finished starting: the advertised coordinates
    # (CID, serving certificate fingerprint) are live. Only this event may
    # publish an invite.
    temporary_host_ready = Signal(str, str)
    # The client reported startup validation passed, which is emitted after it
    # acquired its instance lock: the recovery record may now say client_started.
    client_ready = Signal()
    # The exact argv (redacted) about to be handed to the child, for the Help →
    # "Engine command…" view and the DEBUG log line.
    command_prepared = Signal(str)
    # The transfer queue of an applied cycle (periodic resync, reconnect catch-up,
    # one-shot): bracketed like the two pairs above, so the table lists the whole
    # queue at plan time instead of one row per first progress sample. It never
    # confirms a sync.
    sync_plan_started = Signal(str)  # applied-cycle queue started (plan id)
    sync_plan_ended = Signal(str)  # applied-cycle queue ended (plan id)
    # Preview plan facts only the client knows: deletions the policy dropped
    # (reason "deletion_policy", count, size) and a plan the mass-deletion guard
    # will pause (reason "mass_delete_guard", deletes, local).
    preview_skipped = Signal(str, int, int, str)
    preview_warning = Signal(str, int, int, str, str)
    # One row per live device inside a serving pass: cid, its identities the
    # share lacks (pending_here), the share identities it lacks (pending_there),
    # how many identities it published (held), and the producing comparison id.
    device_status = Signal(str, int, int, int, str)
    # status, filepath, size, live devices holding it, live devices compared
    # (-1/-1 when the pass has no per-device view, e.g. a requester-side preview),
    # and the moment this device last agreed on the shared version (epoch s, 0 =
    # no agreement recorded). The engine owns that stamp: a row is never dated
    # with the front-end's own clock.
    file_status = Signal(str, str, int, int, int, int, str, str)
    # status can be: "synced", "to_download", "to_upload", "to_delete"
    file_rename_status = Signal(str, str, int, str, str)  # old, new, size, comparison_id, plan_id

    # ── Lifecycle ────────────────────────────────────────────────────────

    def __init__(self, binary_path: str | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._binary = binary_path or find_hsync_binary()
        self._process: QProcess | None = None
        # Keeps the Windows CreateProcess modifier reachable while the child runs.
        self._create_process_modifier: Callable[..., None] | None = None
        self._running = False
        self._stopping = False  # True when stop() was called programmatically
        self._is_master = False
        self._peers = 0
        self._peers_total = 0
        self._status = "disconnected"
        self._cid = ""
        self._server_ip = ""
        # Root the distinct-file identity keys are made relative to; fed by the
        # window from the selected local path (empty in unit tests, where event
        # paths are already treated as keys).
        self.local_root = ""
        # ``_relative_key`` normalizes ``local_root`` once per value, not once
        # per event: (raw value, normalized root, normalized root + "/").
        self._root_norm: tuple[str, str, str] = ("", "", "/")
        # The Time-servers list this run was launched with (empty when none): the
        # settings dialog compares against it to say a change needs a restart.
        self.ntp_hosts_applied = ""
        # The final argv/environment of the last launch, captured before the
        # spawn so a failed start can still be inspected (Help → Engine command…).
        self.last_launch: LaunchSnapshot | None = None
        self.stats = TransferStats()
        # Structured-event channel: parent end of the events pipe plus the
        # notifier/buffer used to turn inbound JSON-Lines into Qt signals.
        self._events_read_fd: int | None = None
        self._events_notifier: QSocketNotifier | None = None
        self._events_buf = ""
        # Startup phase: False until the client reports readiness (``ready``, or
        # any ``status`` for clients that predate the explicit marker). The tail
        # is the merged output captured before readiness, used by
        # ``startup_failed``.
        self._ready = False
        self._startup_error_event = False
        self._startup_tail: deque[str] = deque(maxlen=_STARTUP_TAIL_LINES)
        # Last ERROR/CRITICAL messages of the run, kept past readiness: a fatal
        # exit that happens while the run is live must still be explainable.
        self._recent_errors: deque[str] = deque(maxlen=_RECENT_ERROR_LINES)
        # Stop escalation: SIGTERM, then kill() after the grace, then declare the
        # run stopped if the child still never reports ``finished``.
        self._stop_grace_timer = QTimer(self)
        self._stop_grace_timer.setSingleShot(True)
        self._stop_grace_timer.setInterval(_STOP_GRACE_MS)
        self._stop_grace_timer.timeout.connect(self._on_stop_grace_elapsed)
        self._stop_safety_timer = QTimer(self)
        self._stop_safety_timer.setSingleShot(True)
        self._stop_safety_timer.setInterval(_STOP_SAFETY_MS)
        self._stop_safety_timer.timeout.connect(self._on_stop_safety_elapsed)

    # ── Properties ───────────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        return self._running

    def _set_running(self, running: bool) -> None:
        if running == self._running:
            return
        self._running = running
        self.running_changed.emit(running)

    @property
    def is_master(self) -> bool:
        return self._is_master

    @property
    def status(self) -> str:
        return self._status

    @property
    def cid(self) -> str:
        return self._cid

    @property
    def server_ip(self) -> str:
        return self._server_ip

    @property
    def binary_path(self) -> str | None:
        return self._binary

    @binary_path.setter
    def binary_path(self, path: str) -> None:
        self._binary = path

    # ── Start / Stop ─────────────────────────────────────────────────────

    def _configure_no_console(self, proc: QProcess) -> None:
        """Keep the client child from opening its own console window on Windows.

        A ``--windowed`` parent has no console, so Qt would give the
        console-subsystem client a new one (visible for the whole sync).
        ``setCreateProcessArgumentsModifier`` is Windows-only; the attribute is
        absent on other wheels, so it is probed rather than assumed. The
        callback is held on the engine because Qt keeps only a weak view of the
        Python callable.
        """
        set_modifier = getattr(proc, "setCreateProcessArgumentsModifier", None)
        if set_modifier is None:
            return
        flag = create_no_window()

        def _no_console(args: object) -> None:
            args.flags |= flag  # type: ignore[attr-defined]

        set_modifier(_no_console)
        self._create_process_modifier = _no_console

    def _inject_secrets(
        self,
        env: QProcessEnvironment,
        pipe_args: list[str],
        pipe_fds: list[int],
        mode: str,
        settings: QSettings,
    ) -> None:
        """Inject the API/p2p secret through an inherited pipe fd (POSIX) or env.

        The secret transport is subcommand-specific: the server reads the API key
        and the p2p subcommand the p2p key. On POSIX the values travel through an
        inherited pipe fd (never in argv or the environment); Windows cannot
        inherit those fds, so the value goes through the environment instead.
        """
        if mode == "server":
            api_key = load_secret("connection/api_key", settings=settings)
            if api_key:
                _forward_secret(
                    api_key,
                    env_var=API_KEY_ENV_VAR,
                    option=API_KEY_FD_OPTION,
                    env=env,
                    pipe_args=pipe_args,
                    pipe_fds=pipe_fds,
                )
        elif mode == "p2p":
            p2p_key = load_secret("p2p/key", settings=settings)
            if not p2p_key:
                # Keyless P2P: the desktop already confirmed via its own pre-flight
                # dialog, so acknowledge the posture for the CLI subprocess.
                pipe_args.append(KEYLESS_P2P_FLAG)
                return
            p2p_key_mode = str(settings.value("p2p/key_mode", "raw", str)) or "raw"
            secret_mode = p2p_secret_mode(p2p_key, p2p_key_mode)
            _forward_secret(
                p2p_key,
                env_var=p2p_secret_env_var(secret_mode),
                option=p2p_secret_option(secret_mode),
                env=env,
                pipe_args=pipe_args,
                pipe_fds=pipe_fds,
            )

    def start(self, args: list[str], *, profile: EngineLaunchProfile | None = None) -> bool:
        """Start the hsync-client with the given CLI arguments.

        ``profile`` replaces the QSettings-derived environment and secret with
        one run's isolated inputs (temporary sharing). ``None`` keeps the normal
        persistent-settings path. Returns True if the process was launched
        successfully.
        """
        if self._running:
            return False
        if not self._binary:
            self.error_occurred.emit(tr("notif.engine_binary_missing"), "start", "", "")
            return False

        self.stats.reset()
        self._is_master = False
        self._peers = 0
        self._peers_total = 0
        self._stopping = False
        # Fresh startup phase for this run.
        self._ready = False
        self._startup_error_event = False
        self._startup_tail.clear()
        self._recent_errors.clear()
        self._set_status("connecting")

        proc = QProcess(self)
        self._configure_no_console(proc)
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)

        # The secret transport is subcommand-specific: the server subcommand
        # reads the API key and the p2p subcommand the p2p key.
        mode = args[0] if args else ""

        pipe_fds: list[int] = []
        pipe_args: list[str] = []

        if profile is None:
            # Inject environment variables from QSettings so that hsync-client
            # picks up values configured in the desktop GUI.
            env = QProcessEnvironment.systemEnvironment()
            s = app_settings()
            apply_settings_env(env, s)
            self.ntp_hosts_applied = env.value("HSYNC_NTP_HOSTS", "")
            # The GUI value wins: never let an exported variable conflict with
            # the selected mode (the client rejects both forms being set).
            env.remove(P2P_KEY_ENV_VAR)
            env.remove(P2P_PASSPHRASE_ENV_VAR)
            # See ``_inject_secrets``.
            self._inject_secrets(env, pipe_args, pipe_fds, mode, s)
        else:
            # Temporary sharing: no QSettings read at all. Inherited HSYNC_*
            # variables are sanitized so an exported value cannot alter the
            # session, then only the session's own inputs are inserted.
            env = QProcessEnvironment.systemEnvironment()
            inherited_keys = env.keys()
            for key in inherited_keys:
                if key.startswith("HSYNC_"):
                    env.remove(key)
            for key, value in profile.env.items():
                env.insert(key, value)
            self.ntp_hosts_applied = ""
            if profile.p2p_passphrase is not None:
                if _IS_WINDOWS:
                    env.insert(P2P_PASSPHRASE_ENV_VAR, profile.p2p_passphrase)
                else:
                    read_fd = write_secret_pipe(profile.p2p_passphrase)
                    pipe_fds.append(read_fd)
                    pipe_args.extend([P2P_PASSPHRASE_FD_OPTION, str(read_fd)])

        proc.setProcessEnvironment(env)

        # Structured-event channel. On POSIX the child writes JSON-Lines status
        # events to the write end of a pipe it inherits across exec (same
        # inheritable requirement as the secret read fds). On Windows that fd is
        # not usable, so the events go to the child's stderr (fd 2, an always
        # inherited std handle): the desktop reads stderr for events and keeps
        # stdout as the diagnostic log feed.
        events_read_fd: int | None = None
        events_write_fd: int | None = None
        if _IS_WINDOWS:
            proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
            proc.readyReadStandardError.connect(self._on_events_channel_stderr)
            pipe_args.extend([EVENTS_JSON_FD_OPTION, "2"])
        else:
            proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
            events_read_fd, events_write_fd = os.pipe()
            os.set_inheritable(events_write_fd, True)
            pipe_args.extend([EVENTS_JSON_FD_OPTION, str(events_write_fd)])

        # Build final args with the transport flags at the end.
        args = [*args, *pipe_args]

        env_keys = env.keys()
        self.last_launch = LaunchSnapshot.capture(
            self._binary, args, {key: env.value(key) for key in env_keys}
        )
        self.command_prepared.emit(self.last_launch.one_line())

        proc.start(self._binary, args)
        if not proc.waitForStarted(5000):
            # Failed to start - close every parent-side fd we opened.
            for fd in (*pipe_fds, events_read_fd, events_write_fd):
                _close_fd_quietly(fd)
            self.error_occurred.emit(tr("notif.engine_spawn_failed"), "start", "", "")
            self._set_status("error")
            return False

        # Close parent's copy of the secret read fds - the child has inherited
        # them. We close after waitForStarted to ensure the child has forked and
        # has access to the inherited file descriptors.
        for fd in pipe_fds:
            _close_fd_quietly(fd)

        if events_read_fd is not None and events_write_fd is not None:
            # The child now owns the events write end; close the parent's copy so
            # a child exit surfaces as EOF, then watch the read end for events.
            _close_fd_quietly(events_write_fd)
            self._open_events_channel(events_read_fd)

        self._process = proc
        self._set_running(True)
        return True

    def request_stop(self) -> None:
        """Ask the running child and its process tree to stop without blocking.

        Sends SIGTERM to the whole tree (``terminate()`` on Windows) and returns
        immediately, so a GUI action never freezes on the child. The grace timer
        escalates to a tree-wide ``SIGKILL`` if the child ignores it and, if the
        child still never reports ``finished``, ``stop_timeout`` is emitted with
        the engine state reset. Callers that must have the process gone before
        they continue use ``stop_and_wait`` instead.
        """
        if self._process is None or not self._running or self._stopping:
            return
        self._stopping = True
        self._send_stop_signal()
        self._stop_grace_timer.start()

    def stop_and_wait(self) -> None:
        """Gracefully stop the running process (SIGTERM, then SIGKILL).

        Blocking variant for the callers that need the child gone before they
        continue: quitting the app, restarting after an auth error, and the setup
        wizard. The user-facing Stop uses ``request_stop`` so the window stays
        responsive.
        """
        if self._process is None or not self._running:
            return
        self.request_stop()
        # Wait synchronously here: the escalation timers must not fire while the
        # caller is already blocked on the child.
        self._stop_grace_timer.stop()
        if not self._process.waitForFinished(_STOP_GRACE_MS):
            self._kill_process_tree()
            self._process.waitForFinished(_STOP_SAFETY_MS)
        self._stop_safety_timer.stop()

    def _send_stop_signal(self) -> None:
        """Ask the child process tree to exit: SIGTERM (stdin ``STOP`` on Windows)."""
        if self._process is None:
            return
        pid = self._process.processId()
        if not pid:
            self._process.terminate()
            return
        if _IS_WINDOWS:
            # No console control event reaches the child from here, so ask it on
            # its stdin command channel; the grace timer forces the tree with
            # taskkill if it does not exit (e.g. no reader in the current phase).
            self._send_command({"cmd": "STOP"})
            return
        if hasattr(signal, "SIGTERM"):
            _signal_process_tree(pid, signal.SIGTERM)
            return
        self._process.terminate()

    def _kill_process_tree(self) -> None:
        """SIGKILL the QProcess child and every descendant; ``kill()`` as fallback.

        The grace timer escalates here when SIGTERM was ignored; the safety
        timer repeats it, because a descendant that survived the first pass
        (e.g. one forked during the enumeration) would otherwise keep the
        instance lock. On Windows this is ``taskkill /PID <pid> /T /F``.
        """
        if self._process is None:
            return
        pid = self._process.processId()
        if not pid:
            self._process.kill()
            return
        if _IS_WINDOWS:
            _taskkill_tree(pid)
            return
        if hasattr(signal, "SIGKILL"):
            _signal_process_tree(pid, signal.SIGKILL)
            return
        self._process.kill()

    @Slot()
    def _on_stop_grace_elapsed(self) -> None:
        """The child ignored SIGTERM: force the whole tree down and watch for the safety."""
        if not self._running:
            return
        self._kill_process_tree()
        self._stop_safety_timer.start()

    @Slot()
    def _on_stop_safety_elapsed(self) -> None:
        """The child never reported ``finished`` after kill(): declare it stopped.

        This is the only path that ends a run without ``finished``; it keeps the
        app usable (the next Start must be possible) instead of leaving a
        permanent "Stopping…".
        """
        if not self._running:
            return
        self._stop_grace_timer.stop()
        self._stop_safety_timer.stop()
        # Final escalation: whatever descendant survived the grace-pass kill
        # (or was forked meanwhile) must not keep the instance lock after the
        # window lets the user start again.
        self._kill_process_tree()
        self._close_events_channel()
        abandoned = self._process
        self._process = None
        self._detach_abandoned_process(abandoned)
        self._set_running(False)
        self._stopping = False
        self._set_status("disconnected")
        self.stop_timeout.emit()

    @staticmethod
    def _detach_abandoned_process(proc: QProcess | None) -> None:
        """Stop listening to a handle whose exit was never reported.

        A late ``finished`` from the abandoned process must not settle a later run:
        after ``stop_timeout`` the window lets the user start again, and a stale
        handle would otherwise flip the new run's state.
        """
        if proc is None:
            return
        for name in (
            "finished",
            "readyReadStandardOutput",
            "readyReadStandardError",
            "errorOccurred",
        ):
            signal = getattr(proc, name, None)
            if signal is None:
                continue
            with contextlib.suppress(RuntimeError, TypeError):
                signal.disconnect()

    def sync(self) -> None:
        """Send SYNC command to the running process.

        In dry-run mode this switches the process to real sync mode
        and performs the synchronisation.  In normal mode it triggers
        an additional full sync cycle.
        """
        self._send_command({"cmd": "SYNC"})

    def preview(self) -> None:
        """Trigger a preview (dry-run) by sending a PREVIEW command via stdin."""
        self._send_command({"cmd": "PREVIEW"})

    def allow_empty_folder_deletion(self) -> None:
        """Confirm, once, the deletion of a folder that emptied itself.

        The client refuses to propagate an offline removal when every tracked
        file vanished (an unmounted drive looks identical, ADR-0015) and cannot
        be unlocked by thresholds. This command supplies the one fact the disk
        cannot — the operator's intent — for the next pass only, so a second
        incident asks again.
        """
        self._send_command({"cmd": "ALLOW_EMPTY_FOLDER_DELETION"})

    def set_bandwidth(self, upload: int | None, download: int | None) -> None:
        """Change bandwidth limits at runtime via stdin command.

        Args:
            upload: Maximum upload bandwidth in bytes per second, or None for unlimited.
            download: Maximum download bandwidth in bytes per second, or None for unlimited.
        """
        cmd: dict = {"cmd": "SET_BANDWIDTH"}
        # Send 0 for unlimited so the handler clears previous limits;
        # omitting the field would leave old limits in place.
        cmd["upload"] = upload if upload is not None else 0
        cmd["download"] = download if download is not None else 0
        self._send_command(cmd)

    # ── Stdin command channel ────────────────────────────────────────

    def _send_command(self, cmd: dict) -> None:
        """Send a JSON command to the hsync-client process via stdin.

        The hsync-client reads one JSON object per line from stdin and
        dispatches it to the matching handler.
        """
        if not self._process or not self._running:
            return
        data = json.dumps(cmd, separators=(",", ":")) + "\n"
        self._process.write(data.encode("utf-8"))

    # ── Internal slots ───────────────────────────────────────────────────

    @Slot()
    def _on_stdout(self) -> None:
        # The client's stdout is purely a diagnostic log feed; all UI state
        # transitions arrive on the structured events channel (the events pipe
        # on POSIX, the child's stderr on Windows — see ``_on_events_available``
        # / ``_on_events_channel_stderr`` / ``_handle_event``). POSIX merges
        # stderr into this stream; Windows keeps them separate.
        if not self._process:
            return
        data = bytes(self._process.readAllStandardOutput().data()).decode("utf-8", errors="replace")
        lines = [line for line in (raw.rstrip() for raw in data.splitlines()) if line]
        # One signal for the whole read, not one per line: a burst (a preview
        # over thousands of files) would otherwise cost one document edit per
        # line on the UI thread. The window splits the payload back and inserts
        # the batch in a single edit block, so the layout, the block eviction and
        # the scrollbar settle once.
        if lines:
            self.log_received.emit("\n".join(lines))
        for line in lines:
            self._capture_output_line(line)

    def _capture_output_line(self, line: str) -> None:
        """Capture one client output line for failure reporting.

        Level-bearing lines are kept for the whole run (the startup tail is
        discarded at readiness and cannot explain a later fatal exit); pre-ready
        lines are kept as the startup tail so a failure can show the client's own
        reason instead of only the exit code. The substring test avoids stripping
        the escapes on every line of a burst. Fed by both transports — stdout and
        the Windows stderr events channel.
        """
        if "ERROR" in line or "CRITICAL" in line:
            parsed = LOG_LINE_RE.match(strip_sgr(line))
            if parsed is not None and parsed.group("level") in _RECENT_ERROR_LEVELS:
                self._recent_errors.append(parsed.group("message").strip())
        if not self._ready:
            self._startup_tail.append(line)

    @Slot(int, QProcess.ExitStatus)
    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._set_running(False)
        self._stop_grace_timer.stop()
        self._stop_safety_timer.stop()
        self._close_events_channel()
        # An operator-initiated stop is "stopped" however the child exited: a
        # graceful SIGTERM unwinds normally (exit 0), and only a child that
        # ignores it and is killed reports an abnormal exit.
        if self._stopping:
            desc = "stopped"
        elif exit_status == QProcess.ExitStatus.NormalExit:
            desc = "normal"
        else:
            desc = "crashed"
        # A process that died before readiness without reporting a structured
        # startup error is a startup failure: ``process_finished`` alone would
        # look like a clean stop (a config error exits normally with code 1).
        startup_failed = not self._ready and not self._stopping and not self._startup_error_event
        # A fatal exit *after* readiness with nothing reported: the client can
        # still refuse mid-startup (the folder's instance lock, the trust and
        # connectivity gates) or die on an unexpected exception, and a normal
        # exit with code 1 is otherwise indistinguishable from a clean stop. A
        # crash (signal) keeps its own reporting path.
        fatal_after_start = (
            self._ready
            and not self._stopping
            and not self._startup_error_event
            and exit_status == QProcess.ExitStatus.NormalExit
            and exit_code == int(ExitCode.FATAL)
        )
        tail = "\n".join(self._startup_tail)
        self._stopping = False
        self._set_status("disconnected")
        if startup_failed:
            # Emitted first so the window can mark the failure as surfaced
            # before its generic ``process_finished`` handling runs.
            self.startup_failed.emit(exit_code, tail)
        elif fatal_after_start:
            # Same ordering: the window presents it once, and its generic
            # ``process_finished`` handling must not report it again.
            detail = self._recent_errors[-1] if self._recent_errors else ""
            self.fatal_exit.emit(exit_code, detail)
        self.process_finished.emit(exit_code, desc)

    @Slot(QProcess.ProcessError)
    def _on_error(self, error: QProcess.ProcessError) -> None:
        # Suppress "Crashed" errors when the stop was initiated by us
        # (user stop, auth error handling, force sync, app quit, etc.)
        if error == QProcess.ProcessError.Crashed and self._stopping:
            return
        mapping = {
            QProcess.ProcessError.FailedToStart: tr("notif.engine_err_failed_to_start"),
            QProcess.ProcessError.Crashed: tr("notif.engine_err_crashed"),
            QProcess.ProcessError.Timedout: tr("notif.engine_err_timedout"),
            QProcess.ProcessError.WriteError: tr("notif.engine_err_write"),
            QProcess.ProcessError.ReadError: tr("notif.engine_err_read"),
            QProcess.ProcessError.UnknownError: tr("notif.engine_err_unknown"),
        }
        self.error_occurred.emit(
            mapping.get(error, tr("notif.engine_err_unknown")), "process", "", ""
        )
        self._set_status("error")

    # ── Status helper ─────────────────────────────────────────────────────

    def _set_status(self, status: str) -> None:
        if status != self._status:
            self._status = status
            self.status_changed.emit(status)

    def _mark_ready(self) -> None:
        """Leave the startup phase: the engine reached its run loop."""
        self._ready = True
        self._startup_tail.clear()

    # ── Structured events channel ─────────────────────────────────────────

    def _open_events_channel(self, read_fd: int) -> None:
        """Start watching the parent end of the events pipe for JSON-Lines."""
        self._events_read_fd = read_fd
        self._events_buf = ""
        self._schema_mismatch_reported = False
        notifier = QSocketNotifier(read_fd, QSocketNotifier.Type.Read, self)
        notifier.activated.connect(self._on_events_available)
        notifier.setEnabled(True)
        self._events_notifier = notifier

    def _close_events_channel(self) -> None:
        """Tear down the events notifier and close the read fd (idempotent)."""
        if self._events_notifier is not None:
            self._events_notifier.setEnabled(False)
            self._events_notifier.deleteLater()
            self._events_notifier = None
        if self._events_read_fd is not None:
            _close_fd_quietly(self._events_read_fd)
            self._events_read_fd = None
        self._events_buf = ""

    @Slot()
    def _on_events_available(self) -> None:
        """Drain the events pipe and dispatch each complete JSON-Lines record."""
        fd = self._events_read_fd
        if fd is None:
            return
        try:
            chunk = os.read(fd, 65536)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            self._close_events_channel()
            return
        if not chunk:
            # EOF: the child closed its write end (it exited or finished).
            self._close_events_channel()
            return
        self._consume_event_lines(chunk.decode("utf-8", errors="replace"))

    @Slot()
    def _on_events_channel_stderr(self) -> None:
        """Consume JSON-Lines events from the child's stderr (Windows transport).

        Only wired on Windows, where the events travel on stderr instead of a
        pipe fd (see the module docstring). A non-JSON line (the client's rare
        pre-logging fatal prints and crash tracebacks) is forwarded to the log
        feed rather than dropped.
        """
        if not self._process:
            return
        data = bytes(self._process.readAllStandardError().data())
        self._consume_event_lines(data.decode("utf-8", errors="replace"), log_non_events=True)

    def _consume_event_lines(self, chunk: str, *, log_non_events: bool = False) -> None:
        """Buffer *chunk* and dispatch every complete JSON-Lines record.

        With *log_non_events*, a line that is not an event is forwarded to the
        log feed: the Windows stderr transport also carries the client's rare
        non-JSON output (crash tracebacks, pre-logging fatal prints), which must
        not vanish from the panel.
        """
        if "\n" not in chunk:
            # No record completes: re-splitting the whole pending buffer would
            # only hand it back (and grows quadratic with a long partial line).
            self._events_buf += chunk
            return
        self._events_buf += chunk
        *lines, self._events_buf = self._events_buf.split("\n")
        for line in lines:
            event = parse_event_line(line)
            if event is not None:
                self._handle_event(event)
            elif self._report_schema_mismatch(line):
                continue
            elif log_non_events and line.strip():
                # The Windows stderr transport also carries the client's rare
                # non-JSON output (crash tracebacks, pre-logging fatal prints);
                # surface it in the log feed and the failure capture.
                self._capture_output_line(line)
                self.log_received.emit(line)

    def _report_schema_mismatch(self, line: str) -> bool:
        """Surface a client/desktop event-version mismatch instead of silence."""
        if getattr(self, "_schema_mismatch_reported", False) or not line.strip().startswith("{"):
            return False
        try:
            data = json.loads(line)
        except (ValueError, TypeError):
            return False
        if not isinstance(data, dict) or "event" not in data:
            return False
        found = data.get("schema_version")
        if found == EVENTS_SCHEMA_VERSION:
            return False
        self._schema_mismatch_reported = True
        self.error_occurred.emit(
            f"Incompatible client events schema {found!r}; this desktop expects "
            f"{EVENTS_SCHEMA_VERSION}. Update the bundled client.",
            "process",
            "schema_mismatch",
            "",
        )
        return True

    def _handle_event(self, event: UiEventDict) -> None:
        """Translate one structured client event into Qt signal(s).

        Each event name maps to the signal/payload the window consumes. A
        malformed event is logged but never crashes the engine.
        """
        name = event.get("event")
        # Readiness phase: the client emits ``ready`` once every fatal startup
        # validation passed; a ``status`` event is the fallback for clients that
        # predate the explicit marker.
        if name == UiEventName.ready:
            self.client_ready.emit()
        if name in (UiEventName.ready, UiEventName.status):
            self._mark_ready()
        elif name == UiEventName.error and event.get("reason") == "startup":
            # The window presents this structured reason; the exit-time safety
            # net must not report the same failure again.
            self._startup_error_event = True
        # The kwargs dict is built by the call expression; skip it entirely when
        # the diagnostic capture is disabled (the production default).
        try:
            self._dispatch_event(name, event)
        except Exception:
            # A malformed payload must never take down the engine.
            self.event_error.emit(str(event)[:100])

    def _dispatch_event(self, name: str | None, event: UiEventDict) -> None:
        handler = self._EVENT_HANDLERS.get(name) if name is not None else None
        if handler is not None:
            handler(self, event)

    def _on_status_event(self, event: UiEventDict) -> None:
        self._set_status(str(event.get("status", "")))

    @staticmethod
    def _emit_strs(sig: SignalInstance, event: UiEventDict, *keys: str) -> None:
        """Emit *sig* with each *keys* value of *event* as a string (missing or null → "")."""
        sig.emit(*(str(event.get(key) or "") for key in keys))

    def _on_activity_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.activity_changed, event, "activity")

    def _on_progress_event(self, event: UiEventDict) -> None:
        self.file_progress.emit(
            self._relative_key(str(event.get("file", ""))),
            int(event.get("transferred", 0)),
            int(event.get("total", 0)),
            str(event.get("op", "")),
            str(event.get("peer_cid") or ""),
            str(event.get("transfer_id") or ""),
        )

    def _on_transfer_event(self, event: UiEventDict) -> None:
        self._handle_transfer(event)

    def _on_file_status_event(self, event: UiEventDict) -> None:
        self.file_status.emit(
            str(event.get("state", "")),
            str(event.get("file", "")),
            int(event.get("size", 0)),
            int(event.get("holders", -1)),
            int(event.get("devices", -1)),
            int(event.get("synced_at", 0)),
            str(event.get("comparison_id") or ""),
            str(event.get("plan_id") or ""),
        )

    def _on_preview_skipped_event(self, event: UiEventDict) -> None:
        self.preview_skipped.emit(
            str(event.get("reason", "")),
            int(event.get("count", 0)),
            int(event.get("size", 0)),
            str(event.get("comparison_id") or ""),
        )

    def _on_preview_warning_event(self, event: UiEventDict) -> None:
        self.preview_warning.emit(
            str(event.get("reason", "")),
            int(event.get("deletes", 0)),
            int(event.get("local", 0)),
            str(event.get("side", "local")),
            str(event.get("comparison_id") or ""),
        )

    def _on_device_status_event(self, event: UiEventDict) -> None:
        self.device_status.emit(
            str(event.get("peer_cid", "")),
            int(event.get("pending_here", 0)),
            int(event.get("pending_there", 0)),
            int(event.get("held", 0)),
            str(event.get("comparison_id") or ""),
        )

    def _on_rename_status_event(self, event: UiEventDict) -> None:
        self.file_rename_status.emit(
            str(event.get("src", "")),
            str(event.get("dst", "")),
            int(event.get("size", 0)),
            str(event.get("comparison_id") or ""),
            str(event.get("plan_id") or ""),
        )

    def _on_rename_event(self, event: UiEventDict) -> None:
        src = self._relative_key(str(event.get("src", "")))
        dst = self._relative_key(str(event.get("dst", "")))
        self.stats.follow_rename(src, dst)
        self.file_renamed.emit(src, dst)

    def _on_dir_created_event(self, event: UiEventDict) -> None:
        path = self._relative_key(str(event.get("path", "")))
        if path:
            self.directory_created.emit(path)

    def _on_dir_status_event(self, event: UiEventDict) -> None:
        """Report a directory's own verdict (an empty directory's folder row)."""
        path = str(event.get("path", ""))
        state = str(event.get("state", ""))
        if path and state:
            self.directory_status.emit(path, state, str(event.get("comparison_id") or ""))

    def _on_sync_complete_event(self, event: UiEventDict) -> None:
        counters: dict[str, int] = {
            key: max(int(event.get(key, 0) or 0), 0) for key in _SYNC_COUNTER_KEYS
        }
        # An upload-only p2p cycle also reports how many devices will receive the
        # files and how many ignore them; absent otherwise, so the window never
        # sees a fake zero.
        for key in _SEND_COUNTER_KEYS:
            if key in event:
                counters[key] = max(int(event.get(key, 0) or 0), 0)
        self.sync_completed.emit(counters)

    def _on_folder_size_event(self, event: UiEventDict) -> None:
        self.folder_size_changed.emit(
            max(int(event.get("local_bytes", 0)), 0),
            max(int(event.get("total_bytes", 0)), 0),
        )

    def _on_transfer_failed_event(self, event: UiEventDict) -> None:
        self.transfer_failed.emit(
            str(event.get("op", "")),
            self._relative_key(str(event.get("file", ""))),
            str(event.get("message", "")),
            str(event.get("transfer_id") or ""),
        )

    def _on_transfer_deferred_event(self, event: UiEventDict) -> None:
        self.transfer_deferred.emit(
            str(event.get("op", "")),
            self._relative_key(str(event.get("file", ""))),
            int(event.get("attempts", 0) or 0),
            float(event.get("retry_in", 0.0) or 0.0),
            str(event.get("transfer_id") or ""),
        )

    def _on_conflict_resolved_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.conflict_resolved, event, "file", "conflict_copy")

    def _on_error_event(self, event: UiEventDict) -> None:
        self.error_occurred.emit(
            str(event.get("message", "")),
            str(event.get("reason", "")),
            str(event.get("code", "")),
            str(event.get("comparison_id") or ""),
        )

    def _on_warning_event(self, event: UiEventDict) -> None:
        reason = str(event.get("reason", ""))
        details: dict[str, object] = {"reason": reason}
        for key in ("needed", "limit", "count", "port"):
            value = event.get(key)
            if isinstance(value, int):
                details[key] = value
        for key in ("path", "url", "fingerprint", "peer_cid"):
            text = event.get(key)
            if isinstance(text, str) and text:
                details[key] = text
        # ``transient`` is a property of the condition, published beside the
        # cause: the front-end decides how long to show it, never from ``reason``.
        self.warning_occurred.emit(
            str(event.get("message", "")),
            str(event.get("source", "")),
            bool(event.get("transient", False)),
            details,
        )

    def _on_warning_cleared_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.warning_cleared, event, "source")

    def _on_sync_paused_event(self, event: UiEventDict) -> None:
        self.sync_paused.emit(
            str(event.get("reason", "")),
            int(event.get("deletes", 0)),
            int(event.get("local", 0)),
            str(event.get("side", "local")),
        )

    def _on_security_rejected_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.security_rejected, event, "op", "path", "message")

    def _on_peers_event(self, event: UiEventDict) -> None:
        connected = int(event.get("connected", 0))
        total = int(event.get("total", 0))
        if (connected, total) != (self._peers, self._peers_total):
            self._peers = connected
            self._peers_total = total
            self.peers_changed.emit(connected, total)

    def _on_role_event(self, event: UiEventDict) -> None:
        is_master = bool(event.get("is_master", False))
        if is_master != self._is_master:
            self._is_master = is_master
            self.master_changed.emit(is_master)

    def _on_bucket_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.bucket_detected, event, "bucket")

    def _on_group_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.group_detected, event, "group")

    def _on_rendezvous_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.rendezvous_changed, event, "plan", "rendezvous")

    def _on_session_event(self, event: UiEventDict) -> None:
        self._cid = str(event.get("cid", ""))

    def _on_server_event(self, event: UiEventDict) -> None:
        self._server_ip = urlparse(str(event.get("url", ""))).hostname or ""

    def _on_auth_error_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.auth_error_occurred, event, "message", "comparison_id")
        self._set_status("error")

    def _on_auth_required_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.auth_required_occurred, event, "message")
        self._set_status("error")

    def _on_path_not_found_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.path_not_found, event, "path")
        self._set_status("error")

    def _on_master_conflict_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.master_conflict, event, "conflict_type", "peer_cid", "peer_address")

    def _on_no_master_event(self, event: UiEventDict) -> None:
        # ``reason`` names the cause the client diagnosed: no other device
        # (``no_peers``) or no device allowed to serve (``no_eligible``). The two
        # need different wording and different advice.
        self._emit_strs(self.no_master_warning, event, "message", "reason")

    def _on_no_peers_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.no_peers_warning, event, "message")

    def _on_duplicate_identity_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.duplicate_identity, event, "peer_cid", "peer_address")

    def _on_pairing_needed_event(self, event: UiEventDict) -> None:
        self._emit_pairing(self.pairing_needed, event)

    def _on_fingerprint_changed_event(self, event: UiEventDict) -> None:
        self._emit_pairing(self.fingerprint_changed, event)

    def _emit_pairing(self, sig: SignalInstance, event: UiEventDict) -> None:
        self._emit_strs(sig, event, "scope", "peer_cid", "peer_address", "fingerprint")

    def _on_temporary_host_ready_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.temporary_host_ready, event, "cid", "fingerprint")

    def _on_group_presence_event(self, event: UiEventDict) -> None:
        presence = event.get("presence")
        if isinstance(presence, dict):
            self.group_presence.emit(presence, str(event.get("self_cid") or ""))

    def _on_comparison_start_event(self, event: UiEventDict) -> None:
        producer = str(event.get("producer", ""))
        if producer == "preview":
            self.preview_started.emit(dict(event))
        else:
            self.status_pass_started.emit(dict(event))

    def _on_comparison_end_event(self, event: UiEventDict) -> None:
        producer = str(event.get("producer", ""))
        if producer == "preview":
            self.preview_ended.emit(dict(event))
        else:
            self.status_pass_ended.emit(dict(event))

    def _on_sync_plan_start_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.sync_plan_started, event, "plan_id")

    def _on_sync_plan_end_event(self, event: UiEventDict) -> None:
        self._emit_strs(self.sync_plan_ended, event, "plan_id")

    _EVENT_HANDLERS: ClassVar[dict[str, Callable[[HsyncEngine, UiEventDict], None]]] = {
        UiEventName.status: _on_status_event,
        UiEventName.activity: _on_activity_event,
        UiEventName.progress: _on_progress_event,
        UiEventName.transfer: _on_transfer_event,
        UiEventName.file_status: _on_file_status_event,
        UiEventName.device_status: _on_device_status_event,
        UiEventName.preview_skipped: _on_preview_skipped_event,
        UiEventName.preview_warning: _on_preview_warning_event,
        UiEventName.rename_status: _on_rename_status_event,
        UiEventName.rename: _on_rename_event,
        UiEventName.dir_created: _on_dir_created_event,
        UiEventName.dir_status: _on_dir_status_event,
        UiEventName.sync_complete: _on_sync_complete_event,
        UiEventName.folder_size: _on_folder_size_event,
        UiEventName.transfer_failed: _on_transfer_failed_event,
        UiEventName.transfer_deferred: _on_transfer_deferred_event,
        UiEventName.conflict_resolved: _on_conflict_resolved_event,
        UiEventName.error: _on_error_event,
        UiEventName.warning: _on_warning_event,
        UiEventName.warning_cleared: _on_warning_cleared_event,
        UiEventName.sync_paused: _on_sync_paused_event,
        UiEventName.security_rejected: _on_security_rejected_event,
        UiEventName.peers: _on_peers_event,
        UiEventName.role: _on_role_event,
        UiEventName.bucket: _on_bucket_event,
        UiEventName.group: _on_group_event,
        UiEventName.rendezvous: _on_rendezvous_event,
        UiEventName.session: _on_session_event,
        UiEventName.server: _on_server_event,
        UiEventName.auth_error: _on_auth_error_event,
        UiEventName.auth_required: _on_auth_required_event,
        UiEventName.path_not_found: _on_path_not_found_event,
        UiEventName.master_conflict: _on_master_conflict_event,
        UiEventName.no_master: _on_no_master_event,
        UiEventName.no_peers: _on_no_peers_event,
        UiEventName.duplicate_identity: _on_duplicate_identity_event,
        UiEventName.pairing_needed: _on_pairing_needed_event,
        UiEventName.fingerprint_changed: _on_fingerprint_changed_event,
        UiEventName.group_presence: _on_group_presence_event,
        UiEventName.temporary_host_ready: _on_temporary_host_ready_event,
        UiEventName.comparison_start: _on_comparison_start_event,
        UiEventName.comparison_end: _on_comparison_end_event,
        UiEventName.sync_plan_start: _on_sync_plan_start_event,
        UiEventName.sync_plan_end: _on_sync_plan_end_event,
    }

    def _relative_key(self, path: str) -> str:
        """Normalize an event path to a bucket-relative identity key.

        Separators are unified and a ``local_root`` prefix (or its ``./`` form)
        is stripped, so the absolute download path and the relative upload path
        for the same file collapse to one key. Every path-bearing UI signal
        (progress, completion, failure, rename, directory) is emitted through
        this, so the file panel sees the same relative key the status events
        carry even when the client reported an absolute local path (the Windows
        form differs in separator/case). An empty root keeps the path as given,
        which is what unit tests rely on.
        """
        key = path.replace("\\", "/")
        raw_root, root, root_dir = self._root_norm
        if raw_root != self.local_root:
            raw_root = self.local_root
            root = raw_root.replace("\\", "/").rstrip("/")
            root_dir = root + "/"
            self._root_norm = (raw_root, root, root_dir)
        if root and (key == root or key.startswith(root_dir)):
            key = key[len(root) :]
        while key.startswith("./"):
            key = key[2:]
        return key.lstrip("/")

    def _handle_transfer(self, event: UiEventDict) -> None:
        """Update transfer stats and emit ``file_transferred`` for a transfer."""
        file = str(event.get("file", ""))
        rel = self._relative_key(file)
        op = str(event.get("op", ""))
        size = int(event.get("size", 0))
        transfer_id = str(event.get("transfer_id") or "")
        if op in _TRANSFER_ARROWS:
            self.stats.record_content(op, rel, size)
            self.file_transferred.emit(_TRANSFER_ARROWS[op], rel, size, transfer_id)
        elif op == "delete":
            self.file_transferred.emit("✕", rel, 0, transfer_id)
