# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Where a share editor reads and writes one share's settings.

The active share lives in the flat ``QSettings`` keys (the projection the
engine runs from); every other share lives in its record in the store
(``ShareRecordSettings``). A ``ShareTarget`` hides that difference from the
editor: it hands over a ``SettingsLike`` for the share and the credential-store
account of each of its secrets.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from hsync_desktop.crypto import SettingsLike

if TYPE_CHECKING:
    from hsync_desktop.shares.store import ShareStore


@dataclass(frozen=True)
class ShareTarget:
    """One share as an editor sees it."""

    settings: SettingsLike
    share_id: str
    is_active: bool
    secret_account: Callable[[str], str]

    @classmethod
    def for_share(cls, store: ShareStore, share_id: str) -> ShareTarget:
        """The flat target for the active share, a record target otherwise.

        Raises:
            KeyError: the store has no share *share_id*.
        """
        if store.get(share_id) is None:
            raise KeyError(share_id)
        account = partial(_account, store, share_id)
        if share_id == store.active_id():
            return cls(store.flat_settings(), share_id, True, account)
        from hsync_desktop.shares.record_settings import ShareRecordSettings

        return cls(ShareRecordSettings(store, share_id), share_id, False, account)


def _account(store: ShareStore, share_id: str, key: str) -> str:
    return store.secret_account(key, share_id)
