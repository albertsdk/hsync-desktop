# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Ephemeral directories and crash recovery for temporary shares.

A share owns two roots: the synced folder under the user's home and a state
directory (device identity, pins, sync DB, locks, trash) beside it. Both are
created exclusively with mode ``0700`` and are deleted when the share ends.

The cache marker written under the desktop cache directory is the only durable
piece. It records the paths, the session id and the identity (``st_dev``/
``st_ino``) of both roots so a later launch can offer recovery without ever
guessing what to delete. Cleanup is fail-closed: it refuses a symlink, a mount
point, a path outside the home directory or a root whose identity changed, and
it never runs automatically at startup.

Consumers: ``hsync_desktop.main_window.temporary_share`` (create/end/recover).
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from hsync_desktop.temporary_share.model import TemporarySharePlan, TemporaryShareSession

__all__ = [
    "FOLDER_PREFIX",
    "STATE_PREFIX",
    "OrphanedShare",
    "SessionError",
    "UnsafeCleanup",
    "adopt_recovered_session",
    "cache_dir",
    "cleanup_orphan",
    "cleanup_session",
    "create_session",
    "discover_orphans",
    "update_marker_phase",
    "write_marker",
]

FOLDER_PREFIX = "hsync_"
STATE_PREFIX = ".hsync-desktop-share-"
MARKER_VERSION = 1
_MAX_MARKERS = 64


class SessionError(RuntimeError):
    """A temporary-share directory could not be created."""


class UnsafeCleanup(RuntimeError):
    """A recovery/cleanup target failed the ownership and identity checks."""


@dataclass(frozen=True, slots=True)
class OrphanedShare:
    """One marker left behind by a previous run that did not clean up."""

    session_id: str
    share_name: str
    folder: Path
    state_dir: Path
    marker_path: Path
    created_at: float
    folder_safe: bool
    state_safe: bool
    phase: str
    deletable: bool
    role: str
    direction: str
    open: bool
    continuable: bool


def cache_dir() -> Path:
    """The desktop cache directory that holds the recovery markers."""
    try:
        from PySide6.QtCore import QStandardPaths

        location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
    except Exception:  # pragma: no cover - headless fallback
        location = ""
    if not location:
        base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
        location = str(Path(base) / "hsync-desktop")
    return Path(location)


def _new_folder_name(reserved: set[str] | None = None) -> str:
    # ``hsync_`` plus 32 lowercase hex keeps the folder name a legal group name,
    # which is what the engine receives as ``--group``.
    while True:
        name = f"{FOLDER_PREFIX}{secrets.token_hex(16)}"
        if not reserved or name not in reserved:
            return name


def _mkdir_exclusive(parent: Path, name: str) -> Path:
    path = parent / name
    try:
        path.mkdir(mode=stat.S_IRWXU)
    except FileExistsError as exc:
        raise SessionError("destination already exists") from exc
    return path


def create_session(
    plan: TemporarySharePlan,
    *,
    share_name: str | None = None,
    creator_cid: str,
    creator_fingerprint: str,
    home: Path | None = None,
    cache_root: Path | None = None,
    reserved_names: set[str] | None = None,
) -> TemporaryShareSession:
    """Create the folder, state directory and marker for one share.

    For a creator the folder name is generated and becomes the share name; for a
    participant the name comes from the validated invite, while its own folder is
    still a random ``hsync_*`` directory (the same name on both devices would be
    harmless but needlessly identifies them).
    """
    base_home = (home or Path.home()).resolve()
    session_id = secrets.token_hex(8)
    folder_name = share_name if share_name is not None else _new_folder_name(reserved_names)
    if not folder_name.startswith(FOLDER_PREFIX):
        raise SessionError("share name is not a temporary-share name")

    folder = _mkdir_exclusive(base_home, folder_name)
    state_dir = base_home / f"{STATE_PREFIX}{session_id}"
    try:
        state_dir.mkdir(mode=stat.S_IRWXU)
        _restrict_windows_acl(folder)
        _restrict_windows_acl(state_dir)
    except OSError as exc:
        _remove_tree(folder)
        raise SessionError(f"could not create the share state directory: {exc}") from exc

    created_at = time.time()
    marker_dir = (cache_root or cache_dir()) / "temporary-shares"
    marker_path = marker_dir / f"{session_id}.json"
    session = TemporaryShareSession(
        session_id=session_id,
        plan=plan,
        share_name=folder_name,
        folder=folder,
        state_dir=state_dir,
        marker_path=marker_path,
        creator_cid=creator_cid,
        creator_fingerprint=creator_fingerprint,
        created_at=created_at,
    )
    try:
        write_marker(session, phase="allocated")
    except OSError:
        _remove_tree(state_dir)
        _remove_tree(folder)
        raise
    return session


def write_marker(
    session: TemporaryShareSession,
    *,
    cache_root: Path | None = None,
    phase: str | None = None,
) -> Path:
    """Persist the non-secret recovery record for *session* atomically (0600).

    ``phase`` is the launch/ownership phase: ``allocated`` (empty roots, no
    writer yet), ``prepared`` (a writer is about to start), ``client_started``
    (spawned, exit unverified), ``stopped`` (verified exited), ``ending``.
    """
    marker_dir = cache_root or session.marker_path.parent
    marker_dir.mkdir(parents=True, exist_ok=True, mode=stat.S_IRWXU)
    marker = marker_dir / f"{session.session_id}.json"
    payload = {
        "version": MARKER_VERSION,
        "session_id": session.session_id,
        "share_name": session.share_name,
        "folder": str(session.folder),
        "state_dir": str(session.state_dir),
        "created_at": session.created_at,
        "creator_cid": session.creator_cid,
        "creator_fingerprint": session.creator_fingerprint,
        "role": session.plan.role,
        "direction": session.plan.direction,
        "open": session.plan.is_open,
        "launch_phase": phase or _read_phase(session.marker_path) or "allocated",
        "folder_identity": _identity(session.folder),
        "state_identity": _identity(session.state_dir),
    }
    tmp = marker_dir / f".{session.session_id}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=True, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, marker)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return marker


def update_marker_phase(session: TemporaryShareSession, phase: str) -> None:
    """Record the writer phase before a process that can write the roots starts."""
    write_marker(session, phase=phase)


def _read_phase(marker_path: Path) -> str | None:
    record = _read_marker(marker_path)
    phase = record.get("launch_phase") if record else None
    return phase if isinstance(phase, str) else None


def _lock_is_free(state_dir: Path, folder: Path) -> bool:
    """Whether the session's client instance lock is currently unheld.

    Uses the client's own canonical lock naming and OS primitive from
    ``hsync_common.filelock``; a free lock does not prove a process never
    started, so callers combine it with the recorded phase.
    """
    from hsync_common.filelock import lock_path_for, try_lock, unlock

    lock_path = lock_path_for(state_dir / "locks", str(folder))
    if not lock_path.exists():
        return False
    try:
        fd = os.open(lock_path, os.O_RDWR)
    except OSError:
        return False
    try:
        if not try_lock(fd):
            return False
        unlock(fd)
        return True
    finally:
        os.close(fd)


def _restrict_windows_acl(path: Path) -> None:
    """Give only the current user full access to a session root on Windows.

    POSIX ``0700`` is the private mode; on Windows the mode bits are not an ACL,
    so the inherited access is removed and only the current account is granted.
    A failure is fatal (the caller rolls the allocation back) rather than
    leaving a session root readable by other local users.
    """
    if os.name != "nt":
        return
    import subprocess
    from getpass import getuser

    result = subprocess.run(
        [
            "icacls",
            str(path),
            "/inheritance:r",
            "/grant:r",
            f"{getuser()}:(OI)(CI)F",
            "/T",
            "/C",
            "/Q",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        raise OSError(f"could not restrict the temporary-share ACL: {result.stderr.strip()}")


def _identity(path: Path) -> list[int | None]:
    try:
        info = path.lstat()
    except OSError:
        return [None, None]
    return [info.st_dev, info.st_ino]


def _same_identity(path: Path, expected: object) -> bool:
    if not isinstance(expected, list) or len(expected) != 2:
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    return [info.st_dev, info.st_ino] == expected


def _safe_temp_root(path: Path, *, home: Path) -> bool:
    """A direct, non-symlink, non-mount child of the user's home directory."""
    try:
        info = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        return False
    # Windows junctions/reparse points are symlink-like redirections.
    if os.name == "nt" and int(getattr(info, "st_file_attributes", 0)) & 0x400:
        return False
    if ".." in path.parts or path.parent != home:
        return False
    if not path.name.startswith((FOLDER_PREFIX, STATE_PREFIX)):
        return False
    try:
        if path.resolve() != path:
            return False
    except OSError:
        return False
    if os.path.ismount(path):
        return False
    # A bind/remote mount inside the generated tree must not be removed by the
    # cleanup; scanning is only done for this small, app-owned folder.
    for current, _dirs, _files in os.walk(path, followlinks=False):
        if current != str(path) and os.path.ismount(current):
            return False
    return True


def cleanup_session(
    session: TemporaryShareSession,
    *,
    home: Path | None = None,
    keep_folder: bool = False,
) -> None:
    """Delete the session's roots after verifying they are still its own.

    ``keep_folder`` removes only the ephemeral state directory (identity, pins,
    sync DB, locks, trash) and leaves the synced files for the user. Missing
    roots are already clean. Anything that no longer matches the marker's
    identity, or is not a plain direct child of the home directory, raises
    :class:`UnsafeCleanup` and is left untouched for the user to inspect.
    """
    marker = _read_marker(session.marker_path)
    base_home = (home or Path.home()).resolve()
    expected = marker or {}
    roots = []
    if not keep_folder:
        roots.append((session.folder, "folder_identity"))
    roots.append((session.state_dir, "state_identity"))
    for path, key in roots:
        if not path.exists():
            continue
        if not _safe_temp_root(path, home=base_home):
            raise UnsafeCleanup(f"refusing to delete an unsafe path: {path}")
        if expected and not _same_identity(path, expected.get(key)):
            raise UnsafeCleanup(f"refusing to delete a path that changed identity: {path}")
        _remove_tree(path)
    try:
        session.marker_path.unlink()
    except FileNotFoundError:
        pass


def adopt_recovered_session(
    orphan: OrphanedShare,
    *,
    home: Path | None = None,
    cache_root: Path | None = None,
) -> TemporaryShareSession:
    """Rebuild a host session over a recovered folder/state with a fresh invite.

    Only the non-secret shape is recovered: the folder, the isolated identity
    state and the creator direction. A protected share gets a new password (the
    old one was never stored), so participants need the new invite; an open
    share stays open. The caller must have verified ``orphan.continuable``.
    """
    del home
    if not orphan.continuable:
        raise UnsafeCleanup("the recovered share cannot be continued safely")
    from secrets import token_urlsafe

    from hsync_desktop.temporary_share.model import TemporarySharePlan

    plan = TemporarySharePlan(
        role="host",
        direction=orphan.direction,  # type: ignore[arg-type]
        password="" if orphan.open else token_urlsafe(18),
    )
    session_id = secrets.token_hex(8)
    marker_dir = (cache_root or cache_dir()) / "temporary-shares"
    marker_dir.mkdir(parents=True, exist_ok=True, mode=stat.S_IRWXU)
    session = TemporaryShareSession(
        session_id=session_id,
        plan=plan,
        share_name=orphan.share_name,
        folder=orphan.folder,
        state_dir=orphan.state_dir,
        marker_path=marker_dir / f"{session_id}.json",
        creator_cid="",
        creator_fingerprint="",
        created_at=time.time(),
    )
    write_marker(session, phase="allocated")
    try:
        orphan.marker_path.unlink()
    except FileNotFoundError:
        pass
    return session


def cleanup_orphan(orphan: OrphanedShare, *, home: Path | None = None) -> None:
    """Delete a recovered marker's safe roots and the marker itself.

    Only a record whose phase and free lock exclude a possible writer and whose
    roots passed the identity checks is removed; anything uncertain is kept for
    the user, with its marker, so recovery never deletes under a live client.
    """
    if not orphan.deletable:
        raise UnsafeCleanup("the recovered share cannot prove that no writer is alive")
    base_home = (home or Path.home()).resolve()
    unsafe = False
    for path, safe in (
        (orphan.state_dir, orphan.state_safe),
        (orphan.folder, orphan.folder_safe),
    ):
        if not path.exists():
            continue
        if not safe or not _safe_temp_root(path, home=base_home):
            unsafe = True
            continue
        _remove_tree(path)
    if unsafe:
        return
    try:
        orphan.marker_path.unlink()
    except FileNotFoundError:
        pass


def _remove_tree(path: Path) -> None:
    if path.is_symlink():
        path.unlink()
        return
    shutil.rmtree(path)


def discover_orphans(
    cache_root: Path | None = None, *, home: Path | None = None
) -> list[OrphanedShare]:
    """Return the recovery records left by previous runs, newest first.

    Discovery only reads and validates; it never deletes. A record whose fields
    do not resolve to two safe roots is still returned, with the unsafe side
    flagged so the UI can offer inspection rather than deletion.
    """
    root = (cache_root or cache_dir()) / "temporary-shares"
    try:
        candidates = sorted(root.glob("*.json"))[:_MAX_MARKERS]
    except OSError:
        return []
    orphans: list[OrphanedShare] = []
    for marker_path in candidates:
        record = _read_marker(marker_path)
        if record is None or record.get("version") != MARKER_VERSION:
            continue
        try:
            folder = Path(str(record["folder"]))
            state_dir = Path(str(record["state_dir"]))
            session_id = str(record["session_id"])
            share_name = str(record["share_name"])
            created_at = float(record.get("created_at", 0.0))
        except (KeyError, TypeError, ValueError):
            continue
        if not session_id or marker_path.stem != session_id:
            continue
        base_home = (home or Path.home()).resolve()
        folder_safe = _safe_temp_root(folder, home=base_home) and _same_identity(
            folder, record.get("folder_identity")
        )
        state_safe = _safe_temp_root(state_dir, home=base_home) and _same_identity(
            state_dir, record.get("state_identity")
        )
        phase = str(record.get("launch_phase") or "")
        role = str(record.get("role") or "")
        direction = str(record.get("direction") or "")
        is_open = record.get("open") is True
        lock_free = _lock_is_free(state_dir, folder)
        # Only a phase that excludes a possible writer (or a verified stop) and a
        # free client lock make deletion safe; a crash record stays for recovery.
        deletable = folder_safe and state_safe and phase in ("allocated", "stopped") and lock_free
        continuable = (
            folder_safe
            and state_safe
            and lock_free
            and role == "host"
            and direction in ("upload-only", "download-only", "bidirectional")
        )
        orphans.append(
            OrphanedShare(
                session_id=session_id,
                share_name=share_name,
                folder=folder,
                state_dir=state_dir,
                marker_path=marker_path,
                created_at=created_at,
                folder_safe=folder_safe,
                state_safe=state_safe,
                phase=phase,
                deletable=deletable,
                role=role,
                direction=direction,
                open=is_open,
                continuable=continuable,
            )
        )
    orphans.sort(key=lambda orphan: orphan.created_at, reverse=True)
    return orphans


def _read_marker(marker_path: Path) -> dict | None:
    try:
        with open(marker_path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None
