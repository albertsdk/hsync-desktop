# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The ignore-rule set the client is launched with, and edits to it.

Two responsibilities, both about the *same* file and field:

- :func:`extra_ignore_patterns` reads the **Extra ignore patterns** field of
  *Settings → Sync*, which
  :func:`~hsync_desktop.settings.cli_args.build_hsync_args` turns into
  ``--ignore-pattern`` flags and the file panel feeds to its own
  :class:`~hsync_common.ignore.IgnoreMatcher`. Reading it in two places instead
  let the panel list a file as synchronised that the engine already excluded.
- :func:`update_rules` writes the bucket's ``.hsyncignore``, the file the
  *Ignore rules…* editor also edits and the running client watches (it reloads
  its matcher on the change, so a saved rule applies without a restart).
"""

from __future__ import annotations

import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from hsync_common.constants import HSYNCIGNORE_FILENAME
from hsync_common.fs import atomic_write_text
from hsync_common.ignore import negated_pattern
from PySide6.QtCore import QSettings

from hsync_desktop.config import DEFAULT_IGNORE_PATTERNS, SETTINGS_APP, SETTINGS_ORG

# What a newly created ``.hsyncignore`` gets: a shared, human-readable text file
# (owner-only would be a surprise, and the mode travels to the other devices).
_NEW_RULE_FILE_MODE = 0o644


def extra_ignore_patterns(settings: QSettings | None = None) -> list[str]:
    """Return the extra patterns, in the order the CLI receives them.

    The stored value is a comma-separated string; blanks are dropped here so
    an empty field yields no flags and no matcher patterns.
    """
    store = settings if settings is not None else QSettings(SETTINGS_ORG, SETTINGS_APP)
    raw = str(store.value("sync/ignore_patterns", DEFAULT_IGNORE_PATTERNS, str))
    return [pattern.strip() for pattern in raw.split(",") if pattern.strip()]


@dataclass(frozen=True, slots=True)
class RuleEdit:
    """One rule to set: the pattern, and whether it is a re-include."""

    pattern: str
    negate: bool = False

    @property
    def line(self) -> str:
        """The line this edit writes to the file."""
        return negated_pattern(self.pattern) if self.negate else self.pattern


def read_rules(bucket_root: str | Path) -> str:
    """Return the bucket's ``.hsyncignore`` as UTF-8 text (empty when absent).

    The one reader for the file, so every caller agrees on the encoding and on
    what "no file yet" means.

    Raises:
        OSError: the file exists but cannot be read.
        UnicodeDecodeError: the file is not UTF-8. A caller must **not** write
            over content it could not read; the editor disables Save instead.

    Consumers: hsync-desktop (the ignore-rules editor and
    :func:`update_rules`).
    """
    try:
        return (Path(bucket_root) / HSYNCIGNORE_FILENAME).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def write_rules(bucket_root: str | Path, text: str) -> None:
    """Replace the bucket's ``.hsyncignore`` atomically, keeping its mode.

    The one writer for the file. The running client watches it and reloads its
    rules on the write event, so it must never observe a half-written file; the
    mode of an existing file is preserved because the file itself is
    synchronised and carries its permissions to the other devices.

    Raises:
        OSError: the file cannot be written (read-only share, missing folder).

    Consumers: hsync-desktop (the ignore-rules editor and :func:`update_rules`).
    """
    target = Path(bucket_root) / HSYNCIGNORE_FILENAME
    mode = stat.S_IMODE(os.stat(target).st_mode) if target.exists() else _NEW_RULE_FILE_MODE
    atomic_write_text(target, text, mode=mode)


def update_rules(bucket_root: str | Path, edits: Sequence[RuleEdit]) -> list[str]:
    """Write *edits* into the bucket's ``.hsyncignore``; return the lines written.

    Each edit is expressed as a **state**, not as an append: any existing line
    equal to the pattern or to its negation is dropped first, so toggling the
    same entry twice leaves the file as it was instead of stacking contradictory
    rules. An edit the file already agrees with writes nothing, so an empty
    return means "no change on disk".

    Everything else in the file is preserved byte for byte: comments, blank
    lines, the user's own rules and their order.

    The write happens **once** for the whole batch (``write_rules``): the running
    client reloads its rules on the event, and one write per edit would reload it
    once per row.

    Raises:
        OSError: the file cannot be read or written.
        UnicodeDecodeError: the current file is not UTF-8; writing it back would
            destroy whatever encoding it uses.

    Consumers: hsync-desktop (``hsync_desktop/file_panel/panel.py::FilePanel``,
    through the row action of the file list).
    """
    if not edits:
        return []
    lines = read_rules(bucket_root).splitlines()
    # One edit per pattern: two selected rows that resolve to the same rule must
    # not produce two contradictory lines, so the last request wins.
    unique = {edit.pattern: edit for edit in edits}
    # An edit the file already states — its line present, its opposite absent —
    # needs no write at all.
    satisfied = {
        edit.line
        for edit in unique.values()
        if edit.line in lines
        and (edit.pattern if edit.negate else negated_pattern(edit.pattern)) not in lines
    }
    pending = [edit for edit in unique.values() if edit.line not in satisfied]
    if not pending:
        return []

    stale: set[str] = set()
    for edit in pending:
        stale.add(edit.pattern)
        stale.add(negated_pattern(edit.pattern))
    kept = [line for line in lines if line not in stale]
    written = [edit.line for edit in pending]

    write_rules(bucket_root, "\n".join([*kept, *written]) + "\n")
    return written
