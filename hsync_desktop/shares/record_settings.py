# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""A ``QSettings``-like view of one share's record in the store.

The share editor writes through the ``QSettings`` API; for a share that is not
active this view stores into its record instead of the flat keys. Writes are
buffered and ``sync`` stores them in one book write, so one area commit is one
write. An absent key stays absent (``contains`` is false): the trash keys and
the log file tell "never set" from "set to the default".
"""

from __future__ import annotations

from hsync_desktop.shares.keys import SHARE_KEYS
from hsync_desktop.shares.store import ShareStore

_ABSENT = object()


def _coerce(value: object, kind: type) -> object:
    """Convert a stored value to the key's type (the blob is JSON)."""
    if kind is bool:
        if isinstance(value, str):
            return value.strip().lower() in ("true", "1", "yes", "on")
        return bool(value)
    if kind is int:
        return int(float(value)) if isinstance(value, str) else int(value)  # type: ignore[call-overload]
    if kind is float:
        return float(value)  # type: ignore[arg-type]
    return "" if value is None else str(value)


class ShareRecordSettings:
    """``SettingsLike`` over ``store``'s record *share_id*."""

    def __init__(self, store: ShareStore, share_id: str) -> None:
        self._store = store
        self._share_id = share_id
        self._pending: dict[str, object] = {}

    @staticmethod
    def _kind(key: str) -> type:
        if key not in SHARE_KEYS:
            raise KeyError(key)
        return SHARE_KEYS[key][1]

    def _raw(self, key: str) -> object:
        if key in self._pending:
            return self._pending[key]
        stored = self._store.read_value(self._share_id, key)
        return _ABSENT if stored is None else stored

    def value(self, key: str, default_value: object = None, value_type: object = None) -> object:
        """The record's value for *key*, typed like ``SHARE_KEYS``; *default_value* when absent."""
        kind = self._kind(key)
        raw = self._raw(key)
        if raw is _ABSENT:
            return default_value
        return _coerce(raw, value_type if isinstance(value_type, type) else kind)

    def contains(self, key: str) -> bool:
        self._kind(key)
        return self._raw(key) is not _ABSENT

    def setValue(self, key: str, value: object) -> None:
        self._pending[key] = _coerce(value, self._kind(key))

    def remove(self, key: str) -> None:
        self._kind(key)
        self._pending[key] = _ABSENT

    def sync(self) -> None:
        """Store the buffered writes in one record write."""
        if not self._pending:
            return
        writes = {k: v for k, v in self._pending.items() if v is not _ABSENT}
        removals = [k for k, v in self._pending.items() if v is _ABSENT]
        self._pending = {}
        if writes:
            self._store.write_values(self._share_id, writes)
        if removals:
            self._store.remove_keys(self._share_id, removals)
