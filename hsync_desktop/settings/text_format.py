# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Canonical formatting for text settings.

QSettings is a raw key/value store: whitespace a user accidentally typed would
otherwise survive forever and be shown back on the next open. The applier
normalizes a text field before it is validated and stored. A comma-separated
field keeps a trailing separator while it is still being typed; the stored
value is always the canonical list.

Consumer: ``hsync_desktop/settings/share_editor.py::ShareEditor`` (the per-field commit table).
"""

from __future__ import annotations

from hsync_common.text import split_csv

__all__ = ["format_csv", "format_csv_typing", "format_text"]


def format_text(value: str) -> str:
    """Return *value* without leading or trailing whitespace."""
    return value.strip()


def format_csv(value: str) -> str:
    """Return a comma-separated list with each entry trimmed and blanks dropped.

    The separator is normalized to ``", "``. Entries keep their internal
    characters, so a glob pattern or a host name is never altered beyond the
    whitespace around it.
    """
    return ", ".join(split_csv(value))


def format_csv_typing(value: str) -> str:
    """The *live* counterpart of :func:`format_csv` for a field being typed.

    A trailing comma is a separator the user just typed to start the next
    entry; dropping it would join that entry to the previous one, and moving
    the caret would make the field jump. Keep one while editing. The stored
    value still goes through :func:`format_csv`, which drops it.
    """
    formatted = format_csv(value)
    if formatted and value.rstrip().endswith(","):
        return f"{formatted},"
    return formatted
