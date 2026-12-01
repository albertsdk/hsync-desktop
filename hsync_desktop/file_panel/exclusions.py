# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""What the ignore rules keep out of the sync, and which rule did it.

The file panel lists exactly what the engine synchronises, so an excluded entry
is invisible there: the row is simply absent, and a rule that matches too much
(or matches nothing at all) is impossible to notice. This walk records the
entries the engine skips together with the verdict behind each one
(``hsync_common.ignore.IgnoreMatcher.explain``), grouped by rule, so the report
answers "what is my ``.hsyncignore`` actually doing?".

The walk asks the engine's own matcher: a second interpretation of the rules in
the GUI would drift from what is really transferred. An excluded directory is
recorded once and never walked, so an ignored tree costs a single entry.

Consumers: ``hsync_desktop/file_panel/exclusions_dialog.py`` (the report),
reached from the panel's header menu and from the ``.hsyncignore`` editor.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass

from hsync_common.constants import HSYNCKEEP_FILENAME
from hsync_common.ignore import ExclusionReason, IgnoreMatcher
from hsync_common.path_validation import basename

from hsync_desktop.file_panel.utils import scandir_child_prefix, to_posix_separators
from hsync_desktop.i18n import tr

__all__ = [
    "ExcludedEntry",
    "ExclusionGroup",
    "ExclusionsReport",
    "rule_label",
    "rule_label_parts",
    "scan_exclusions",
]

# User rules lead the report: they are what the reader came to check. Built-in
# patterns follow, and engine-owned names close it, so the actionable rules are
# never buried under a folder full of `.DS_Store` rows.
_KIND_ORDER = {"hsyncignore": 0, "extra": 1, "default": 2, "internal": 3}


@dataclass(frozen=True, slots=True)
class ExcludedEntry:
    """An entry the engine skips, with the rule that skipped it."""

    path: str  # bucket-relative, POSIX; a directory ends with "/"
    is_dir: bool
    # Bytes on disk for a file. A directory is never walked (its subtree is
    # excluded with it), so its size is not known and stays 0. ``mtime``
    # follows the same rule, so the row's Modified cell reads "—" for a folder.
    size: int
    mtime: float
    reason: ExclusionReason


@dataclass(frozen=True, slots=True)
class ExclusionGroup:
    """Every entry one rule excludes."""

    reason: ExclusionReason
    entries: tuple[ExcludedEntry, ...]
    file_bytes: int

    @property
    def count(self) -> int:
        """How many entries this rule removed (files and folders)."""
        return len(self.entries)


@dataclass(frozen=True, slots=True)
class ExclusionsReport:
    """Every excluded entry, grouped by the rule that excluded it."""

    groups: tuple[ExclusionGroup, ...] = ()
    # True when the walk stopped early, so the report is partial.
    cancelled: bool = False

    @property
    def entry_count(self) -> int:
        return sum(group.count for group in self.groups)

    @property
    def file_bytes(self) -> int:
        return sum(group.file_bytes for group in self.groups)

    @property
    def is_empty(self) -> bool:
        return not self.groups


_LABEL_TEMPLATES = {
    "hsyncignore": "exclusions.rule.hsyncignore",
    "extra": "exclusions.rule.extra",
    "default": "exclusions.rule.default",
}
# Cannot occur in a rule text or a translated template, so splitting on it is
# unambiguous. The template is formatted with it in place of the pattern/name.
_LABEL_SENTINEL = "\x00"


def rule_label_parts(reason: ExclusionReason) -> tuple[str, str, str]:
    """Split the rule label into ``(prefix, token, suffix)``.

    The token (the pattern, or the engine name for the ``internal`` kind) is what
    the exclusion report bolds; the prefix/suffix are the localized description
    around it. Composing them back yields exactly :func:`rule_label`, so tooltips
    and plain text stay identical.
    """
    template = tr(_LABEL_TEMPLATES.get(reason.kind, "exclusions.rule.internal"))
    rendered = template.format(line=reason.line, pattern=_LABEL_SENTINEL, name=_LABEL_SENTINEL)
    prefix, _, suffix = rendered.partition(_LABEL_SENTINEL)
    return prefix, reason.pattern, suffix


def rule_label(reason: ExclusionReason) -> str:
    """Name the rule a verdict came from, as a report or a tooltip lists it.

    The source is part of the answer: ``*.log`` in ``.hsyncignore`` line 4, in
    the Settings field, and among the built-in defaults are three different
    rules that must not read the same.
    """
    prefix, token, suffix = rule_label_parts(reason)
    return f"{prefix}{token}{suffix}"


def _rule_key(reason: ExclusionReason) -> tuple[int, int, str]:
    """Order groups: user rules first, then defaults, then engine names."""
    return (_KIND_ORDER.get(reason.kind, len(_KIND_ORDER)), reason.line, reason.pattern)


def scan_exclusions(
    base: str,
    matcher: IgnoreMatcher,
    *,
    should_cancel: Callable[[], bool] | None = None,
) -> ExclusionsReport:
    """Walk *base* and report every entry *matcher* excludes, grouped by rule.

    ``should_cancel`` is polled between directories so a big share can be
    abandoned; the partial report then says so through ``cancelled``.
    """
    if not base or not os.path.isdir(base):
        return ExclusionsReport()

    prefix = scandir_child_prefix(base)
    found: dict[ExclusionReason, list[ExcludedEntry]] = {}
    cancelled = False
    stack = [base]

    while stack:
        if should_cancel is not None and should_cancel():
            cancelled = True
            break
        root = stack.pop()
        try:
            with os.scandir(root) as iterator:
                children = list(iterator)
        except OSError:
            # An unreadable folder hides its subtree from the report, exactly
            # as it hides it from the sync scan.
            continue
        for entry in children:
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = not is_dir and entry.is_file(follow_symlinks=False)
            except OSError:
                continue
            if not (is_dir or is_file):
                # Symlinks and special files are never synced and have no rule
                # behind them: the engine skips them by kind, not by pattern.
                continue
            if basename(entry.path) == HSYNCKEEP_FILENAME:
                # The engine synchronises the sentinel; only the file list
                # hides it. Reporting it as excluded would be wrong.
                continue
            reason = matcher.explain(entry.path, is_dir=is_dir)
            if reason is None:
                if is_dir:
                    stack.append(entry.path)
                continue
            size = 0
            mtime = 0.0
            if not is_dir:
                try:
                    stat = entry.stat(follow_symlinks=False)
                except OSError:
                    stat = None
                if stat is not None:
                    size, mtime = stat.st_size, stat.st_mtime
            rel_path = to_posix_separators(entry.path[len(prefix) :])
            found.setdefault(reason, []).append(
                ExcludedEntry(
                    path=f"{rel_path}/" if is_dir else rel_path,
                    is_dir=is_dir,
                    size=size,
                    mtime=mtime,
                    reason=reason,
                )
            )

    groups = tuple(
        ExclusionGroup(
            reason=reason,
            entries=tuple(sorted(entries, key=lambda item: item.path.casefold())),
            file_bytes=sum(item.size for item in entries),
        )
        for reason, entries in sorted(found.items(), key=lambda pair: _rule_key(pair[0]))
    )
    return ExclusionsReport(groups=groups, cancelled=cancelled)
