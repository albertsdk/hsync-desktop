# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Filesystem operations that never destroy data they did not replace.

Qt-free. Consumers: ``hsync_desktop.file_panel`` (copy, import, rename) and
``hsync_desktop.temporary_share.session`` (the selected-files snapshot).
"""

from __future__ import annotations

import ctypes
import errno
import os
import shutil
import stat
import sys
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from hsync_common.constants import PARTIAL_DOWNLOAD_SUFFIX

# Both names end in the partial-transfer suffix, which the sync engine never
# scans, watches or sends.
_STAGING_PREFIX = ".hsync-staging-"
_BACKUP_PREFIX = ".hsync-old-"
_COPY_CHUNK = 1024 * 1024

# Errnos of a kernel or filesystem without an exclusive rename.
_NO_EXCLUSIVE_RENAME = frozenset({errno.ENOSYS, errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP})


def _is_inside(path: str, root: str) -> bool:
    """True when *path* is *root* or lies below it, by name or by identity."""
    current = os.path.realpath(path)
    target = os.path.realpath(root)
    while True:
        if current == target:
            return True
        # ``samefile`` also sees case-insensitive filesystems and bind mounts.
        try:
            if os.path.samefile(current, target):
                return True
        except OSError:
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def paths_overlap(first: str, second: str) -> bool:
    """True when either path is the other or contains it."""
    return _is_inside(first, second) or _is_inside(second, first)


def _rename_exclusive(src: str, dst: str) -> bool:
    """Atomically rename unless *dst* exists; False where the platform cannot."""
    if sys.platform.startswith("linux"):
        name, args = "renameat2", (-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    elif sys.platform == "darwin":
        name, args = "renamex_np", (os.fsencode(src), os.fsencode(dst), 0x4)
    else:
        return False
    function = getattr(ctypes.CDLL(None, use_errno=True), name, None)
    if function is None:
        return False
    if function(*args) == 0:
        return True
    code = ctypes.get_errno()
    if code in _NO_EXCLUSIVE_RENAME:
        return False
    raise OSError(code, os.strerror(code), src, None, dst)


def _is_case_change(src: str, dst: str) -> bool:
    """True when *dst* only re-spells the case of the entry *src* names."""
    parent, old = os.path.split(os.path.normpath(src))
    other_parent, new = os.path.split(os.path.normpath(dst))
    if parent != other_parent or old == new or old.casefold() != new.casefold():
        return False
    # A directory listing holding the new spelling means a second entry exists.
    return os.path.samefile(src, dst) and new not in os.listdir(parent or os.curdir)


def rename_no_replace(src: str, dst: str) -> None:
    """Rename *src* to *dst*, raising ``FileExistsError`` instead of replacing.

    A case-only rename of the same entry is a rename, not a replacement. Where
    the platform offers no exclusive rename, the existence check precedes it.
    """
    if os.path.lexists(dst):
        if not _is_case_change(src, dst):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), dst)
    elif _rename_exclusive(src, dst):
        return
    os.rename(src, dst)


def remove_entry(path: str) -> None:
    """Delete a file, link or tree."""
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)


def make_staging_dir(parent: str) -> str:
    """A private directory in *parent* where the next content is assembled."""
    return tempfile.mkdtemp(prefix=_STAGING_PREFIX, suffix=PARTIAL_DOWNLOAD_SUFFIX, dir=parent)


def publish(source: str, dest: str, *, replace: bool) -> None:
    """Rename *source* onto *dest*; what *dest* held survives any failure.

    Both paths must be on one filesystem (``OSError`` with ``EXDEV`` otherwise,
    with *dest* intact). Without *replace* an existing *dest* is an error.
    """
    if not replace:
        rename_no_replace(source, dest)
        return
    directory = os.path.isdir(dest) and not os.path.islink(dest)
    if not os.path.lexists(dest) or not (directory or os.path.isdir(source)):
        os.replace(source, dest)
        return
    # A tree cannot be replaced atomically: the old entry waits aside.
    name = f"{_BACKUP_PREFIX}{uuid.uuid4().hex[:12]}{PARTIAL_DOWNLOAD_SUFFIX}"
    backup = str(Path(dest).with_name(name))
    os.replace(dest, backup)
    try:
        os.replace(source, dest)
    except BaseException:
        os.replace(backup, dest)
        raise
    if os.path.isdir(backup) and not os.path.islink(backup):
        shutil.rmtree(backup, ignore_errors=True)
    else:
        os.remove(backup)


def copy_file(src: str, dst: str, *, should_cancel: Callable[[], bool] | None = None) -> bool:
    """``shutil.copy2`` that can be cancelled while a large file is written.

    Returns False on cancellation, leaving a partial *dst* for the caller's
    staging cleanup.
    """
    # Opening a FIFO or a device would block the worker forever.
    if not stat.S_ISREG(os.stat(src).st_mode):
        raise shutil.SpecialFileError(f"not a regular file: {src}")
    with open(src, "rb") as reader, open(dst, "wb") as writer:
        while chunk := reader.read(_COPY_CHUNK):
            if should_cancel is not None and should_cancel():
                return False
            writer.write(chunk)
    shutil.copystat(src, dst)
    return True
