# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Session folders, ownership and crash recovery for temporary sharing.

Temporary sessions have two kinds of file root:

- a **user-owned folder** chosen for in-place sharing or as a receive/Exchange
  destination; the app never deletes it;
- an **app-owned snapshot** for selected files directly under
  ``~/HSYNC Sessions/<date time>``; End removes that snapshot.

Every session also owns a hidden state directory beside the home
(``.hsync-desktop-share-<id>``) and a marker in the desktop cache. Cleanup is
fail-closed and removes only verified app-owned roots plus the state/marker;
user folders are display/recovery metadata and are never removed.

Consumers: ``hsync_desktop.main_window.temporary_share``.
"""

from __future__ import annotations

import codecs
import contextlib
import json
import os
import re
import secrets
import shutil
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from hsync_common.constants import (
    HSYNCFOLDER_FILENAME,
    HSYNCKEEP_FILENAME,
    PARTIAL_DOWNLOAD_SUFFIX,
)
from hsync_common.fs import atomic_write_text, read_json_record
from hsync_common.models.folder import is_folder_id
from hsync_common.protocol.pairing import SYNC_DIRECTIONS
from PySide6.QtCore import QObject

from hsync_desktop.engine.async_probe import AsyncCall
from hsync_desktop.engine.endpoints import normalize_rendezvous_server_endpoints
from hsync_desktop.fs_ops import copy_file
from hsync_desktop.temporary_share.model import (
    MAX_ENDPOINT_CHARS,
    MAX_ENDPOINTS,
    TemporarySharePlan,
    TemporaryShareSession,
)

__all__ = [
    "FOLDER_PREFIX",
    "SESSIONS_DIRNAME",
    "SESSIONS_SENTINEL",
    "STATE_PREFIX",
    "OrphanedShare",
    "SessionError",
    "UnsafeCleanup",
    "adopt_recovered_session",
    "cache_dir",
    "cleanup_orphan",
    "cleanup_session",
    "create_file_session",
    "create_receive_session",
    "create_session_in_place",
    "default_downloads_dir",
    "discover_orphans",
    "has_user_content",
    "import_staging_dir",
    "measure_share_bytes",
    "remove_created_receive_folder",
    "start_folder_sweep",
    "suggested_receive_folder",
    "sweep_empty_session_folders",
    "update_marker_phase",
    "write_marker",
]

FOLDER_PREFIX = "hsync_"
STATE_PREFIX = ".hsync-desktop-share-"
SESSIONS_DIRNAME = "HSYNC Sessions"
MARKER_VERSION = 3
# Ownership stamp written inside the state root. A directory that is removed and
# recreated at the same path can come back with the *same* (st_dev, st_ino) —
# inode numbers are reused — so the token file, which a replacement cannot carry,
# is the only reliable proof that the root is still the one this session made.
STATE_OWNER_FILENAME = ".hsync-desktop-owner"
_MAX_MARKERS = 64
# A creator measures what it offers so the invite can carry a size. The scan is
# a best-effort lower bound; past this budget it is abandoned and the invite
# simply omits the size, so starting a share never freezes the UI on a huge or
# slow tree.
_SIZE_SCAN_BUDGET_S = 2.0
SESSIONS_SENTINEL = HSYNCFOLDER_FILENAME
# The two engine markers the client writes into a bucket root: .hsyncfolder
# names the bucket, .hsynckeep keeps an otherwise empty directory synchronized.
# Nested .hsynckeep files belong to real subdirectories and are user-visible
# structure, so only these root files are ignored for emptiness.
_ROOT_SENTINELS = frozenset({HSYNCFOLDER_FILENAME, HSYNCKEEP_FILENAME})

# The app-generated placeholder names: ``HSYNC YYYY-MM-DD HH-MM`` (receive) with
# optional seconds/collision suffix (``HSYNC 2026-12-15 10-00-SS (2)``). Only
# empty directories with this exact shape may be swept outside HSYNC Sessions.
_GENERATED_SESSION_FOLDER_RE = re.compile(
    r"^HSYNC \d{4}-\d{2}-\d{2} \d{2}-\d{2}(?:-\d{2})?(?: \(\d+\))?$"
)


class SessionError(RuntimeError):
    """A temporary-share folder could not be created or validated."""


class UnsafeCleanup(RuntimeError):
    """A recovery/cleanup target failed the ownership and identity checks."""


@dataclass(frozen=True, slots=True)
class OrphanedShare:
    """One v3 marker left behind by a previous run that did not clean up."""

    session_id: str
    share_name: str
    folder: Path
    owned_root: Path | None
    state_dir: Path
    marker_path: Path
    created_at: float
    folder_owned: bool
    folder_created: bool
    folder_safe: bool
    owned_safe: bool
    state_safe: bool
    phase: str
    deletable: bool
    role: str
    direction: str
    endpoints: tuple[str, ...]
    selection_mode: str
    auto_end_after_sync: bool
    display_label: str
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


def default_downloads_dir() -> Path:
    """The system Downloads folder, as the desktop defines it (localized).

    ``QStandardPaths::DownloadLocation`` resolves the XDG user dirs on Linux, so
    an Italian Ubuntu answers ``~/Scaricati`` (Qt reads ``user-dirs.dirs``; the
    localized name is what the user sees in their file manager) and macOS/Windows
    answer their own system folder. Never replace it with a hardcoded
    ``~/Downloads``: that name does not exist on a localized desktop. The home
    fallback only covers a broken Qt install that cannot answer at all.
    """
    try:
        from PySide6.QtCore import QStandardPaths

        location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    except Exception:  # pragma: no cover - headless fallback
        location = ""
    if not location:
        location = str(Path.home() / "Downloads")
    return Path(location)


def _new_bucket() -> str:
    return f"{FOLDER_PREFIX}{secrets.token_hex(16)}"


def _safe_directory_stat(path: Path) -> os.stat_result | None:
    """Return the lstat of a real, resolved directory; None for a refused path.

    Rejects missing paths, symlinks, non-directories, Windows reparse points and
    paths that ``resolve()`` would change. Both temporary-share roots share
    these checks so they cannot drift.
    """
    try:
        info = path.lstat()
    except OSError:
        return None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        return None
    if os.name == "nt" and int(getattr(info, "st_file_attributes", 0)) & 0x400:
        return None
    try:
        if path.resolve() != path:
            return None
    except OSError:
        return None
    return info


def _safe_state_root(path: Path, *, home: Path) -> bool:
    if _safe_directory_stat(path) is None:
        return False
    if ".." in path.parts or path.parent != home or not path.name.startswith(STATE_PREFIX):
        return False
    if os.path.ismount(path):
        return False
    for current, _dirs, _files in os.walk(path, followlinks=False):
        if current != str(path) and os.path.ismount(current):
            return False
    return True


def _safe_owned_snapshot_root(path: Path, *, home: Path) -> bool:
    """A direct child of the app-owned ``~/HSYNC Sessions`` directory."""
    sessions_parent = (home / SESSIONS_DIRNAME).resolve()
    if _safe_directory_stat(path) is None:
        return False
    if path.parent != sessions_parent or not path.name.startswith("HSYNC "):
        return False
    return not os.path.ismount(path)


def _identity(path: Path) -> list[int | None]:
    try:
        info = path.lstat()
    except OSError:
        return [None, None]
    return [info.st_dev, info.st_ino]


def _write_state_token(state_dir: Path) -> None:
    """Stamp a fresh ownership token inside *state_dir* (0600)."""
    atomic_write_text(state_dir / STATE_OWNER_FILENAME, secrets.token_hex(16), mode=0o600)


def _read_state_token(state_dir: Path) -> str | None:
    try:
        token = (state_dir / STATE_OWNER_FILENAME).read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return token or None


def _state_root_is_ours(path: Path, expected: object) -> bool:
    """True when *path* still carries the ownership token the marker recorded."""
    return isinstance(expected, str) and expected != "" and _read_state_token(path) == expected


def _same_identity(path: Path, expected: object) -> bool:
    if not isinstance(expected, list) or len(expected) != 2:
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    return [info.st_dev, info.st_ino] == expected


def _root_intact(path: Path, expected: object, *, state: bool) -> bool:
    """True when *path* still matches the ownership proof recorded in the marker.

    The state root is proven by its token (see ``STATE_OWNER_FILENAME``: inode
    numbers cannot distinguish a recreated directory from the original); the
    user-visible snapshot root, which cannot carry a stamp, keeps the
    ``(st_dev, st_ino)`` identity.
    """
    if state:
        return _state_root_is_ours(path, expected)
    return _same_identity(path, expected)


def _restrict_windows_acl(path: Path) -> None:
    """Give only the current user full access to an app-owned root on Windows."""
    if os.name != "nt":
        return
    import subprocess
    from getpass import getuser

    from hsync_desktop.subprocess_utils import no_console_kwargs

    # Domain-qualified: a bare name can resolve to a same-named account of
    # another authority, and with inheritance removed the user would then be
    # locked out of their own session folder.
    domain = os.environ.get("USERDOMAIN", "")
    account = f"{domain}\\{getuser()}" if domain else getuser()
    result = subprocess.run(
        [
            "icacls",
            str(path),
            "/inheritance:r",
            "/grant:r",
            f"{account}:(OI)(CI)F",
            "/T",
            "/C",
            "/Q",
        ],
        capture_output=True,
        timeout=30,
        check=False,
        # The packaged app has no console: without this every session start
        # flashed a console window.
        **no_console_kwargs(),
    )
    if result.returncode != 0:
        detail = _console_text(result.stderr or result.stdout)
        raise OSError(f"could not restrict the temporary-share ACL: {detail}")


def _console_text(raw: bytes) -> str:
    """Decode a Windows console tool's output (the OEM code page, not ANSI).

    ``text=True`` decoded with the ANSI page and strict errors: a localized
    message ("è", "ì") came out garbled or raised UnicodeDecodeError instead
    of the OSError the callers handle.
    """
    try:
        codecs.lookup("oem")
        encoding = "oem"
    except LookupError:  # not Windows
        encoding = "utf-8"
    return raw.decode(encoding, errors="replace").strip()


def _remove_tree(path: Path) -> None:
    if path.is_symlink():
        path.unlink()
        return
    shutil.rmtree(path)


def _new_state_dir(home: Path) -> Path:
    path = home / f"{STATE_PREFIX}{secrets.token_hex(8)}"
    path.mkdir(mode=stat.S_IRWXU)
    _restrict_windows_acl(path)
    _write_state_token(path)
    return path


def _new_snapshot_root(home: Path, label: str) -> Path:
    parent = home / SESSIONS_DIRNAME
    parent.mkdir(mode=stat.S_IRWXU, exist_ok=True)
    _restrict_windows_acl(parent)
    candidate = parent / label
    suffix = 2
    while candidate.exists():
        candidate = parent / f"{label} ({suffix})"
        suffix += 1
    candidate.mkdir(mode=stat.S_IRWXU)
    _restrict_windows_acl(candidate)
    return candidate


def _sum_selected_files(paths: tuple[Path, ...], deadline: float) -> int | None:
    total = 0
    for source in paths:
        if time.monotonic() > deadline:
            return None
        try:
            total += source.stat().st_size
        except OSError:
            return None
    return total


def _sum_tree(root: Path, deadline: float) -> int | None:
    total = 0
    pending = [root]
    while pending:
        if time.monotonic() > deadline:
            return None
        try:
            with os.scandir(pending.pop()) as iterator:
                for entry in iterator:
                    if time.monotonic() > deadline:
                        return None
                    if entry.name == SESSIONS_SENTINEL:
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        return None
        except OSError:
            return None
    return total


def measure_share_bytes(
    plan: TemporarySharePlan,
    folder: Path | None = None,
    *,
    budget_s: float = _SIZE_SCAN_BUDGET_S,
) -> int | None:
    """Best-effort bytes a host offers, for the invite and the join pre-check.

    Only a host that sends something is measured; a ``download-only`` host (or a
    joiner) returns ``None``. Files mode sums the selected files; folder mode
    walks the folder without following symlinks, skipping the engine sentinel.
    The result is a snapshot for an advisory pre-check. Returns ``None`` when
    the size cannot be established (missing folder, an unreadable entry, or the
    *budget_s* exceeded), so the join flow never blocks on a guess.
    """
    if plan.role != "host" or plan.direction == "download-only":
        return None
    deadline = time.monotonic() + budget_s
    if plan.selection_mode == "files":
        return _sum_selected_files(plan.source_paths, deadline)
    root = folder or plan.receive_folder
    if root is None or not root.exists():
        return None
    return _sum_tree(root, deadline)


def _new_session(
    plan: TemporarySharePlan,
    *,
    folder: Path,
    owned_root: Path | None,
    folder_owned: bool,
    display_label: str,
    share_name: str,
    creator_cid: str,
    creator_fingerprint: str,
    home: Path,
    cache_root: Path | None,
    folder_created: bool,
) -> TemporaryShareSession:
    session_id = secrets.token_hex(8)
    state_dir = _new_state_dir(home)
    marker_dir = (cache_root or cache_dir()) / "temporary-shares"
    marker_path = marker_dir / f"{session_id}.json"
    session = TemporaryShareSession(
        session_id=session_id,
        plan=plan,
        share_name=share_name,
        folder=folder,
        state_dir=state_dir,
        marker_path=marker_path,
        creator_cid=creator_cid,
        creator_fingerprint=creator_fingerprint,
        created_at=time.time(),
        folder_owned=folder_owned,
        owned_root=owned_root,
        display_label=display_label,
        folder_created=folder_created,
    )
    try:
        write_marker(session, phase="allocated")
    except OSError:
        _remove_tree(state_dir)
        if owned_root is not None and owned_root.exists():
            _remove_tree(owned_root)
        if folder_created and folder.exists():
            with contextlib.suppress(OSError):
                folder.rmdir()
        raise
    return session


def _validate_user_folder(folder: Path, *, home: Path, writable: bool) -> Path:
    try:
        resolved = folder.resolve(strict=True)
    except OSError as exc:
        raise SessionError("the chosen folder does not exist") from exc
    if not resolved.is_dir():
        raise SessionError("the chosen path is not a folder")
    if resolved == Path(resolved.anchor) or resolved == home:
        raise SessionError("this folder cannot be used as a temporary-share root")
    app_root = home / SESSIONS_DIRNAME
    if resolved == app_root or app_root in resolved.parents:
        raise SessionError("the app-managed sessions folder cannot be shared")
    if resolved.parent == home and resolved.name.startswith(STATE_PREFIX):
        raise SessionError("the session state folder cannot be shared")
    if writable and not os.access(resolved, os.W_OK | os.X_OK):
        raise SessionError("the chosen folder is not writable")
    return resolved


def create_session_in_place(
    plan: TemporarySharePlan,
    folder: Path,
    *,
    creator_cid: str,
    creator_fingerprint: str,
    home: Path | None = None,
    cache_root: Path | None = None,
    share_name: str | None = None,
) -> TemporaryShareSession:
    """Share an existing folder in place; the folder is never app-owned."""
    base_home = (home or Path.home()).resolve()
    resolved = _validate_user_folder(folder, home=base_home, writable=True)
    if plan.role == "host":
        plan = replace(plan, required_bytes=measure_share_bytes(plan, resolved))
    return _new_session(
        plan,
        folder=resolved,
        owned_root=None,
        folder_owned=False,
        display_label=resolved.name,
        share_name=share_name or _new_bucket(),
        creator_cid=creator_cid,
        creator_fingerprint=creator_fingerprint,
        home=base_home,
        cache_root=cache_root,
        folder_created=False,
    )


def create_receive_session(
    plan: TemporarySharePlan,
    folder: Path,
    *,
    creator_cid: str,
    creator_fingerprint: str,
    home: Path | None = None,
    cache_root: Path | None = None,
    share_name: str | None = None,
    create: bool = False,
) -> TemporaryShareSession:
    """Receive into a user-owned folder (created on request, never deleted by End)."""
    base_home = (home or Path.home()).resolve()
    folder = Path(folder)
    candidate = folder.expanduser().resolve(strict=False)
    app_root = (base_home / SESSIONS_DIRNAME).resolve()
    if candidate == Path(candidate.anchor) or candidate == base_home:
        raise SessionError("this folder cannot be used as a temporary-share root")
    if candidate == app_root or app_root in candidate.parents:
        raise SessionError("the app-managed sessions folder cannot be shared")
    if candidate.parent == base_home and candidate.name.startswith(STATE_PREFIX):
        raise SessionError("the session state folder cannot be shared")
    created = False
    if not folder.exists():
        if not create:
            raise SessionError("the receive folder does not exist")
        folder.parent.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
        folder.mkdir(mode=stat.S_IRWXU, parents=False)
        created = True
    resolved = _validate_user_folder(folder, home=base_home, writable=True)
    if plan.role == "host":
        plan = replace(plan, required_bytes=measure_share_bytes(plan, resolved))
    return _new_session(
        plan,
        folder=resolved,
        owned_root=None,
        folder_owned=False,
        display_label=resolved.name,
        share_name=share_name or _new_bucket(),
        creator_cid=creator_cid,
        creator_fingerprint=creator_fingerprint,
        home=base_home,
        cache_root=cache_root,
        folder_created=created,
    )


def _snapshot_name() -> str:
    return "HSYNC " + time.strftime("%Y-%m-%d %H-%M-%S")


def _copy_snapshot(
    sources: tuple[Path, ...],
    destination: Path,
    progress: Callable[[int, int, Path], bool] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> None:
    total = 0
    for source in sources:
        try:
            info = source.lstat()
        except OSError as exc:
            raise SessionError(f"a selected file is unavailable: {source.name}") from exc
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise SessionError(f"a selected item is not a regular file: {source.name}")
        if not os.access(source, os.R_OK):
            raise SessionError(f"a selected file is unreadable: {source.name}")
        total += int(info.st_size)
    free = shutil.disk_usage(destination).free
    if total > free:
        raise SessionError("not enough free space for the selected files")
    used: set[str] = set()
    for index, source in enumerate(sources, start=1):
        if progress is not None:
            keep_going = progress(index, len(sources), source)
            if keep_going is False:
                raise SessionError("cancelled")
        name = source.name
        stem, suffix = os.path.splitext(name)
        candidate = name
        suffix_index = 2
        while candidate.casefold() in used or (destination / candidate).exists():
            candidate = f"{stem} ({suffix_index}){suffix}"
            suffix_index += 1
        used.add(candidate.casefold())
        try:
            copied = copy_file(
                str(source), str(destination / candidate), should_cancel=should_cancel
            )
        except OSError as exc:
            raise SessionError(f"could not copy {source.name}: {exc}") from exc
        if not copied:
            raise SessionError("cancelled")


def create_file_session(
    plan: TemporarySharePlan,
    *,
    creator_cid: str,
    creator_fingerprint: str,
    home: Path | None = None,
    cache_root: Path | None = None,
    share_name: str | None = None,
    label: str | None = None,
    progress: Callable[[int, int, Path], bool] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> TemporaryShareSession:
    """Copy the selected files into a removable, app-owned snapshot folder."""
    if not plan.source_paths:
        raise SessionError("no files were selected")
    base_home = (home or Path.home()).resolve()
    if plan.role == "host":
        plan = replace(plan, required_bytes=measure_share_bytes(plan))
    owned_root = _new_snapshot_root(base_home, label or _snapshot_name())
    # The snapshot root is both the engine folder and the copy destination: the
    # shared files sit directly in it, with no extra "files" level.
    session = _new_session(
        plan,
        folder=owned_root,
        owned_root=owned_root,
        folder_owned=True,
        display_label=owned_root.name,
        share_name=share_name or _new_bucket(),
        creator_cid=creator_cid,
        creator_fingerprint=creator_fingerprint,
        home=base_home,
        cache_root=cache_root,
        folder_created=False,
    )
    try:
        update_marker_phase(session, "copying")
        _copy_snapshot(plan.source_paths, owned_root, progress, should_cancel)
        update_marker_phase(session, "allocated")
    except BaseException:
        cleanup_session(session)
        raise
    return session


def suggested_receive_folder(
    *, parent: Path | None = None, now: time.struct_time | None = None
) -> Path:
    """A new per-session receive folder in the system Downloads folder.

    The parent comes from :func:`default_downloads_dir` (localized), never from a
    hardcoded name, and the folder is not created here. Consumers:
    ``temporary_share/wizard.py`` (both wizard flows) and
    ``temporary_share/dialog.py``.
    """
    base = parent or default_downloads_dir()
    stamp = time.strftime("%Y-%m-%d %H-%M", now or time.localtime())
    candidate = base / f"HSYNC {stamp}"
    if candidate.exists():
        candidate = base / f"HSYNC {time.strftime('%Y-%m-%d %H-%M-%S', now or time.localtime())}"
    index = 2
    while candidate.exists():
        candidate = base / f"HSYNC {stamp} ({index})"
        index += 1
    return candidate


def live_snapshot_roots(
    cache_root: Path | None = None, *, home: Path | None = None
) -> tuple[set[Path], set[Path]]:
    """Snapshot roots a recovery marker still claims, and its current session folders.

    The root set is walked; the folder may be nested inside it or be its only
    file. A marker whose root no longer matches the ownership checks is not a
    claim: nothing would clean it up either.
    """
    roots: set[Path] = set()
    folders: set[Path] = set()
    for orphan in discover_orphans(cache_root, home=home):
        folders.add(orphan.folder)
        if not orphan.owned_root or not orphan.owned_safe:
            continue
        if orphan.folder_owned or (orphan.owned_root / SESSIONS_SENTINEL).exists():
            roots.add(orphan.owned_root)
    return roots, folders


def _inspect_session_folder(folder: Path) -> tuple[bool, list[Path]] | None:
    """Inspect *folder* once for the root-sentinel cleanup rule.

    Returns ``None`` when the folder is not a safe target (missing, symlink,
    reparse point, unreadable) or a root marker is malformed. Otherwise returns
    ``(True, [])`` when the folder holds user content (a nested directory or
    ``.hsynckeep`` included), or ``(False, sentinels)`` when only valid root
    sentinel files are present. All sentinels are validated before any unlink.
    """
    try:
        info = folder.lstat()
    except OSError:
        return None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        return None
    if _safe_directory_stat(folder) is None:
        return None
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return None
    sentinels: list[Path] = []
    for entry in sorted(entries, key=lambda item: item.name):
        if entry.name not in _ROOT_SENTINELS:
            return True, []
        try:
            entry_info = entry.stat(follow_symlinks=False)
        except OSError:
            return None
        if not stat.S_ISREG(entry_info.st_mode):
            return True, []
        sentinel = Path(entry.path)
        if entry.name == HSYNCFOLDER_FILENAME:
            try:
                marker = sentinel.read_text(encoding="ascii", errors="strict").strip()
            except (OSError, UnicodeDecodeError):
                return True, []
            if not is_folder_id(marker):
                return True, []
        sentinels.append(sentinel)
    return False, sentinels


def _sweep_generated_downloads(downloads: Path, claimed_folders: set[Path]) -> int:
    """Remove empty app-generated ``HSYNC <date time>`` placeholders in *downloads*.

    Only the exact generated name shape is eligible, so arbitrary user folders
    are never touched; a live marker still claims its folder and a folder with
    user content (anything but the engine sentinel) is kept. Never raises.
    """
    try:
        if not downloads.is_dir() or downloads.is_symlink():
            return 0
        candidates = sorted(downloads.iterdir())
    except OSError:
        return 0
    claimed = {path.resolve() for path in claimed_folders}
    removed = 0
    for candidate in candidates:
        if _GENERATED_SESSION_FOLDER_RE.fullmatch(candidate.name) is None:
            continue
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved in claimed:
            continue
        _remove_created_folder(candidate, created=True, owned=False)
        if not candidate.exists():
            removed += 1
    return removed


def sweep_empty_session_folders(
    *, home: Path | None = None, downloads: Path | None = None, cache_root: Path | None = None
) -> int:
    """Remove empty per-session folders under ``~/HSYNC Sessions`` and *downloads*.

    A folder this app creates for a session (Exchange, or a suggested receive
    destination) is empty until its first file arrives, so one abandoned before
    that leaves a bare placeholder behind. Only a real, empty directory with no
    live recovery marker is removed: a folder inside a snapshot root, a folder a
    marker still claims, a symlink and a non-empty folder are all kept. The
    optional *downloads* root is swept for exact generated ``HSYNC <date time>``
    names only; the startup worker passes the localized Downloads folder.
    """
    base_home = (home or Path.home()).resolve()
    sessions_root = base_home / SESSIONS_DIRNAME
    claimed_roots, claimed_folders = live_snapshot_roots(cache_root, home=base_home)
    removed = 0
    try:
        sessions_is_dir = sessions_root.is_dir() and not sessions_root.is_symlink()
    except OSError:
        sessions_is_dir = False
    if sessions_is_dir:
        try:
            candidates = sorted(sessions_root.iterdir())
        except OSError:
            candidates = []
        for candidate in candidates:
            if any(candidate == root or root in candidate.parents for root in claimed_roots):
                continue
            if candidate in claimed_folders:
                continue
            _remove_created_folder(candidate, created=True, owned=False)
            if not candidate.exists():
                removed += 1
    if downloads is not None:
        removed += _sweep_generated_downloads(downloads, claimed_folders)
    return removed


def has_user_content(folder: Path | None) -> bool | None:
    """Whether *folder* holds anything besides the engine's root sentinels.

    The client writes ``.hsyncfolder`` and/or ``.hsynckeep`` into the bucket root
    at session start, so a receive/exchange folder that transferred nothing still
    contains them and would otherwise read as occupied forever. Only root files
    are ignored: a nested ``.hsynckeep`` marks a real empty subdirectory and
    keeps the whole folder as content. ``False`` is an empty or root-sentinel-only
    real directory, ``True`` is user content, and ``None`` means the state cannot
    be established (missing folder, symlink, unreadable entry, unknown path):
    every caller treats ``None`` as "keep". Consumers: the Exchange and Receive
    non-empty warnings (`temporary_share/wizard.py`) and
    :func:`remove_created_receive_folder`.
    """
    if folder is None:
        return None
    inspected = _inspect_session_folder(folder)
    if inspected is None:
        return None
    has_content, _sentinels = inspected
    return has_content


def remove_created_receive_folder(session: TemporaryShareSession) -> None:
    """Remove the receive/exchange folder this session created, once it is empty.

    Only a folder the app created (`folder_created`, never a snapshot and never
    a folder the user picked) and only while it holds nothing but the engine's
    root sentinels: the markers are written at start, so a share that transferred
    nothing would otherwise leave a bare empty folder in the user's Downloads
    behind forever. Root sentinels are unlinked only when they are regular files
    in their expected shape (.hsyncfolder carries a folder identity, .hsynckeep
    is any regular file), then the directory is removed non-recursively; any
    other content, a nested empty directory, a symlink or an unreadable entry
    keeps the folder. Never raises.
    """
    _remove_created_folder(
        session.folder, created=session.folder_created, owned=session.folder_owned
    )


def _remove_created_folder(folder: Path, *, created: bool, owned: bool) -> None:
    if owned or not created:
        return
    inspected = _inspect_session_folder(folder)
    if inspected is None or inspected[0]:
        return
    for sentinel in inspected[1]:
        try:
            sentinel.unlink()
        except OSError:
            return
    with contextlib.suppress(OSError):
        folder.rmdir()


def write_marker(
    session: TemporaryShareSession,
    *,
    cache_root: Path | None = None,
    phase: str | None = None,
) -> Path:
    """Persist the v3 recovery record atomically (0600); no secrets."""
    marker_dir = cache_root or session.marker_path.parent
    marker = marker_dir / f"{session.session_id}.json"
    payload = {
        "version": MARKER_VERSION,
        "session_id": session.session_id,
        "share_name": session.share_name,
        "folder": str(session.folder),
        "owned_root": str(session.owned_root) if session.owned_root else None,
        "folder_owned": session.folder_owned,
        "folder_created": session.folder_created,
        "state_dir": str(session.state_dir),
        "display_label": session.display_label,
        "selection_mode": session.plan.selection_mode,
        "auto_end_after_sync": session.plan.auto_end_after_sync,
        "created_at": session.created_at,
        "role": session.plan.role,
        "direction": session.plan.direction,
        # The reach the session was started with, so Continue does not quietly
        # downgrade a cross-network share to mDNS-only.
        "endpoints": list(session.plan.endpoints),
        "launch_phase": phase or _read_phase(session.marker_path) or "allocated",
        "owned_identity": _identity(session.owned_root) if session.owned_root else None,
        "state_token": _read_state_token(session.state_dir),
    }
    atomic_write_text(
        marker,
        json.dumps(payload, ensure_ascii=True, sort_keys=True),
        mode=0o600,
    )
    return marker


def update_marker_phase(session: TemporaryShareSession, phase: str) -> None:
    write_marker(session, phase=phase)


def _read_phase(marker_path: Path) -> str | None:
    record = _read_marker(marker_path)
    phase = record.get("launch_phase") if record else None
    return phase if isinstance(phase, str) else None


def _lock_is_free(state_dir: Path, folder: Path) -> bool:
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
    except OSError:
        # The filesystem cannot tell: treat the session as still in use.
        return False
    finally:
        os.close(fd)


def import_staging_dir(folder: Path, session_id: str) -> Path:
    """Where drops into a user-owned session folder are staged (never synced)."""
    return folder / f".hsync-import-{session_id}{PARTIAL_DOWNLOAD_SUFFIX}"


def cleanup_session(session: TemporaryShareSession, *, home: Path | None = None) -> None:
    """Remove app-owned roots, state and marker, then a created folder left empty.

    A folder the user picked is never touched: only a receive/exchange folder
    this session created itself, and only while it holds nothing the user put
    there (see :func:`remove_created_receive_folder`).
    """
    marker = _read_marker(session.marker_path)
    base_home = (home or session.state_dir.parent).resolve()
    expected = marker or {}
    roots: list[tuple[Path, str, bool]] = [(session.state_dir, "state_token", True)]
    if session.folder_owned:
        owned = session.owned_root or session.folder.parent
        roots.insert(0, (owned, "owned_identity", False))
    for path, key, is_state in roots:
        if not path.exists():
            continue
        if is_state:
            safe = _safe_state_root(path, home=base_home)
        else:
            safe = _safe_owned_snapshot_root(path, home=base_home)
        if not safe:
            raise UnsafeCleanup(f"refusing to delete an unsafe path: {path}")
        if expected and not _root_intact(path, expected.get(key), state=is_state):
            raise UnsafeCleanup(f"refusing to delete a path that changed identity: {path}")
        _remove_tree(path)
    staging = import_staging_dir(session.folder, session.session_id)
    if staging.exists() and not staging.is_symlink():
        _remove_tree(staging)
    session.marker_path.unlink(missing_ok=True)
    # Last, once the staging artifact is gone: judge the folder by what is left.
    remove_created_receive_folder(session)


def adopt_recovered_session(
    orphan: OrphanedShare,
    *,
    cache_root: Path | None = None,
) -> TemporaryShareSession:
    """Rebuild a host session over a recovered folder/state with a fresh invite."""
    if not orphan.continuable:
        raise UnsafeCleanup("the recovered share cannot be continued safely")
    from secrets import token_urlsafe

    from hsync_desktop.temporary_share.model import TemporarySharePlan

    plan = TemporarySharePlan(
        role="host",
        direction=orphan.direction,  # type: ignore[arg-type]
        password=token_urlsafe(18),
        share_name=orphan.share_name,
        selection_mode=orphan.selection_mode,  # type: ignore[arg-type]
        receive_folder=orphan.folder if not orphan.folder_owned else None,
        auto_end_after_sync=orphan.auto_end_after_sync,
        endpoints=orphan.endpoints,
    )
    if orphan.folder_owned:
        # A selected-files snapshot no longer knows the original sources; the
        # snapshot itself is what the peers download.
        required = _sum_tree(orphan.folder, time.monotonic() + _SIZE_SCAN_BUDGET_S)
    else:
        required = measure_share_bytes(plan)
    plan = replace(plan, required_bytes=required)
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
        folder_owned=orphan.folder_owned,
        owned_root=orphan.owned_root,
        display_label=orphan.display_label,
        folder_created=orphan.folder_created,
    )
    write_marker(session, phase="allocated")
    orphan.marker_path.unlink(missing_ok=True)
    return session


def cleanup_orphan(orphan: OrphanedShare, *, home: Path | None = None) -> None:
    """Remove verified app-owned roots, state and marker, then an empty created folder.

    A folder the user picked is never removed; only a receive/exchange folder the
    record itself created and nothing was written into.
    """
    if not orphan.deletable:
        raise UnsafeCleanup("the recovered share cannot prove that no writer is alive")
    base_home = (home or Path.home()).resolve()
    unsafe = False
    if orphan.folder_owned:
        owned = orphan.owned_root or orphan.folder.parent
        if owned.exists():
            if not orphan.owned_safe or not _safe_owned_snapshot_root(owned, home=base_home):
                unsafe = True
            else:
                _remove_tree(owned)
    if orphan.state_dir.exists():
        if not orphan.state_safe or not _safe_state_root(orphan.state_dir, home=base_home):
            unsafe = True
        else:
            _remove_tree(orphan.state_dir)
    staging = import_staging_dir(orphan.folder, orphan.session_id)
    if staging.exists() and not staging.is_symlink():
        _remove_tree(staging)
    if unsafe:
        return
    orphan.marker_path.unlink(missing_ok=True)
    # A receiving folder this record created goes away with the record while
    # nothing was received into it; a folder the user picked stays.
    _remove_created_folder(orphan.folder, created=orphan.folder_created, owned=orphan.folder_owned)


def discover_orphans(
    cache_root: Path | None = None, *, home: Path | None = None
) -> list[OrphanedShare]:
    """Read v3 recovery records; never deletes or guesses ownership."""
    root = (cache_root or cache_dir()) / "temporary-shares"
    try:
        candidates = sorted(root.glob("*.json"))[:_MAX_MARKERS]
    except OSError:
        return []
    base_home = (home or Path.home()).resolve()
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
            folder_owned = record.get("folder_owned") is True
            folder_created = record.get("folder_created") is True
            owned_raw = record.get("owned_root")
            owned_root = Path(str(owned_raw)) if owned_raw else None
            role = str(record.get("role") or "")
            direction = str(record.get("direction") or "")
            endpoints = _marker_endpoints(record.get("endpoints"))
            selection_mode = str(record.get("selection_mode") or "folder")
            auto_end_after_sync = record.get("auto_end_after_sync") is True
            display_label = str(record.get("display_label") or folder.name)
            if selection_mode not in ("folder", "files"):
                continue
        except (KeyError, TypeError, ValueError):
            continue
        if not session_id or marker_path.stem != session_id:
            continue
        state_safe = _safe_state_root(state_dir, home=base_home) and _root_intact(
            state_dir, record.get("state_token"), state=True
        )
        owned_safe = bool(
            owned_root
            and _safe_owned_snapshot_root(owned_root, home=base_home)
            and _same_identity(owned_root, record.get("owned_identity"))
        )
        folder_safe = folder.is_dir()
        phase = str(record.get("launch_phase") or "")
        lock_free = _lock_is_free(state_dir, folder)
        roots_safe = state_safe and (not folder_owned or owned_safe)
        # ``allocated`` and ``copying`` have no client writer yet; a free lock after
        # ``client_started``/``stopped`` proves the writer exited. ``prepared``
        # remains uncertain (spawn may be in flight) and is kept for inspection.
        if phase in ("allocated", "copying"):
            deletable = roots_safe
        elif phase in ("client_started", "stopped"):
            deletable = roots_safe and lock_free
        else:
            deletable = False
        continuable = (
            state_safe
            and folder_safe
            and (not folder_owned or owned_safe)
            and lock_free
            and role == "host"
            and direction in SYNC_DIRECTIONS
        )
        orphans.append(
            OrphanedShare(
                session_id=session_id,
                share_name=share_name,
                folder=folder,
                owned_root=owned_root,
                state_dir=state_dir,
                marker_path=marker_path,
                created_at=created_at,
                folder_owned=folder_owned,
                folder_created=folder_created,
                folder_safe=folder_safe,
                owned_safe=owned_safe,
                state_safe=state_safe,
                phase=phase,
                deletable=deletable,
                role=role,
                direction=direction,
                endpoints=endpoints,
                selection_mode=selection_mode,
                auto_end_after_sync=auto_end_after_sync,
                display_label=display_label,
                continuable=continuable,
            )
        )
    orphans.sort(key=lambda orphan: orphan.created_at, reverse=True)
    return orphans


def start_folder_sweep(parent: QObject) -> None:
    """Sweep abandoned empty session folders off the UI thread.

    Removing empty directories is cheap, but the sessions root can live on a
    slow or network volume, so the walk stays off the UI thread. ``AsyncCall``
    keeps the worker referenced until the sweep returns; a worker held only by
    a local is collected before it runs, leaving its thread alive to abort the
    app at exit.
    """
    home = Path.home().resolve()
    downloads = default_downloads_dir()
    AsyncCall(parent).start(lambda: sweep_empty_session_folders(home=home, downloads=downloads))


def _read_marker(marker_path: Path) -> dict | None:
    return read_json_record(
        marker_path.parent,
        marker_path.name,
        lambda payload: payload if isinstance(payload, dict) else None,
    )


def _marker_endpoints(value: object) -> tuple[str, ...]:
    """Canonical discovery-server endpoints from a marker field.

    The marker stores what the plan carried, so the same bound and grammar the
    invite enforces are re-applied here: a hand-edited or truncated record
    degrades to an mDNS-only session instead of failing the recovery.
    """
    if not isinstance(value, list) or not value or len(value) > MAX_ENDPOINTS:
        return ()
    if not all(isinstance(entry, str) and 0 < len(entry) <= MAX_ENDPOINT_CHARS for entry in value):
        return ()
    try:
        normalized = normalize_rendezvous_server_endpoints(",".join(value))
    except ValueError:
        return ()
    return tuple(normalized.split(",")) if normalized else ()
