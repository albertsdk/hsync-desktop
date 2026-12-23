# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Persistence for named shares: the store and its flat-key projection.

The flat ``QSettings`` keys are the *active projection* (the running config),
which the engine argument builder and every reader use. The store keeps the
shares in a single versioned JSON blob and swaps the projection when the user
switches share.

Snapshot points: at startup, after every settings commit and right before a
switch, so the flat keys are the live source of truth for the active share and
a crash never loses edits. The other shares are read and edited in the blob
(``read_value`` / ``write_values`` / ``remove_keys``).
"""

from __future__ import annotations

import copy
import os
import uuid

from hsync_common.time_utils import quarantine_timestamp
from loguru import logger as log
from PySide6.QtCore import QSettings

from hsync_desktop.app_settings import is_p2p_enabled
from hsync_desktop.config import DEFAULT_BUCKET, SETTINGS_APP, SETTINGS_ORG
from hsync_desktop.crypto import (
    CredentialStoreUnavailable,
    credential_ref,
    drop_credential,
    put_credential,
    resolve_secret,
)
from hsync_desktop.engine.endpoints import normalize_rendezvous_server_endpoints
from hsync_desktop.shares.keys import SHARE_KEYS, SHARE_PREFIXES, direct_mode, share_bucket
from hsync_desktop.shares.model import Share, ShareBook
from hsync_desktop.wizard.defaults import default_share_name

BOOK_KEY = "shares/v1"
RENDEZVOUS_KEY = "p2p/rendezvous_server_endpoints"

# The two secret keys: each share owns its own credential-store entries
# (``shares/<id>/<key>``), so its record only references them.
_SECRET_KEYS = ("connection/api_key", "p2p/key")


def _share_account(share_id: str, key: str) -> str:
    """The credential-store account holding a share's own copy of *key*."""
    if key not in _SECRET_KEYS:
        raise KeyError(key)
    return f"shares/{share_id}/{key}"


def _canonical(folder: str) -> str:
    """Case/real-path canonical folder key (``""`` for an empty path)."""
    text = (folder or "").strip()
    if not text:
        return ""
    try:
        return os.path.normcase(os.path.realpath(text))
    except OSError:
        return os.path.normcase(text)


def _is_share_key(key: str) -> bool:
    return key == "output/logfile" or key.startswith(SHARE_PREFIXES)


def sort_key(share: Share) -> str:
    """Display order shared by the selector, the manage dialog and the delete fallback."""
    return (share.name or "").casefold()


class ShareStore:
    """CRUD over the saved shares plus the active-projection swap."""

    def __init__(self, settings: QSettings | None = None) -> None:
        self._s = settings if settings is not None else QSettings(SETTINGS_ORG, SETTINGS_APP)

    # ── blob IO ─────────────────────────────────────────────────────────────
    def _read(self) -> ShareBook | None:
        raw = str(self._s.value(BOOK_KEY, "", str))
        if not raw:
            return None
        try:
            return ShareBook.from_json_text(raw)
        except (ValueError, TypeError):
            self._quarantine(raw)
            return None

    def _write(self, book: ShareBook) -> None:
        self._s.setValue(BOOK_KEY, book.to_json_text())
        self._s.sync()

    def _quarantine(self, raw: str) -> None:
        """Move an unreadable blob aside; the store then reads as empty."""
        stamp = quarantine_timestamp()
        self._s.setValue(f"{BOOK_KEY}.corrupt-{stamp}", raw)
        self._s.remove(BOOK_KEY)
        self._s.sync()

    def _book(self) -> ShareBook:
        book = self._read() or ShareBook()
        ids = {share.id for share in book.shares}
        if not book.shares:
            book.active = ""
        elif book.active not in ids:
            book.active = book.shares[0].id
        return book

    def flat_settings(self) -> QSettings:
        """The settings holding the flat keys (the active share's projection)."""
        return self._s

    # ── identity ────────────────────────────────────────────────────────────
    @staticmethod
    def new_share_id() -> str:
        """A fresh share id, taken before the share's first secret is stored."""
        return uuid.uuid4().hex

    def secret_account(self, key: str, share_id: str | None = None) -> str:
        """The credential-store account that holds *share_id*'s *key*.

        Every writer of a share secret (the share editor, the wizard, the
        credential prompts) names its account here, so each entry has exactly
        one owner. *share_id* defaults to the active share.

        Raises:
            LookupError: no share id was given and there is no active share.
            KeyError: *key* is not a secret key.
        """
        owner = share_id if share_id is not None else self.active_id()
        if not owner:
            raise LookupError("no share owns the secret")
        return _share_account(owner, key)

    # ── queries ─────────────────────────────────────────────────────────────
    def shares(self) -> list[Share]:
        return self._book().shares

    def shares_sorted(self) -> list[Share]:
        """The shares in the one order every view shows them (by name)."""
        return sorted(self._book().shares, key=sort_key)

    def has_shares(self) -> bool:
        return bool(self._book().shares)

    def active_id(self) -> str:
        return self._book().active

    def active(self) -> Share | None:
        book = self._book()
        return next((s for s in book.shares if s.id == book.active), None)

    def get(self, share_id: str) -> Share | None:
        return next((s for s in self._book().shares if s.id == share_id), None)

    def rendezvous_endpoints(self) -> tuple[str, ...]:
        """Every discovery server a saved configuration uses, each listed once.

        The active configuration's flat value comes first (it may hold edits the
        record has not snapshotted yet), then the shares by name. Only Direct
        mode uses one: Settings keeps the field when a configuration switches to
        server mode, so a server-mode value is a leftover, not a server in use.
        A value that no longer parses is skipped: it cannot be offered as a
        working server.
        """
        raws = [str(self._s.value(RENDEZVOUS_KEY, "", str))] if is_p2p_enabled(self._s) else []
        raws += [
            str(share.values.get(RENDEZVOUS_KEY) or "")
            for share in self.shares_sorted()
            if direct_mode(share.values)
        ]
        found: dict[str, None] = {}
        for raw in raws:
            try:
                normalized = normalize_rendezvous_server_endpoints(raw.strip())
            except ValueError:
                continue
            for endpoint in (normalized or "").split(","):
                if endpoint:
                    found.setdefault(endpoint)
        return tuple(found)

    def name_in_use(self, name: str, *, exclude_id: str | None = None) -> bool:
        target = (name or "").strip().casefold()
        if not target:
            return False
        return any(
            s.id != exclude_id and s.name.strip().casefold() == target for s in self._book().shares
        )

    def folder_in_use(self, folder: str, *, exclude_id: str | None = None) -> Share | None:
        canonical = _canonical(folder)
        if not canonical:
            return None
        for share in self._book().shares:
            if share.id == exclude_id:
                continue
            if _canonical(str(share.values.get("path/local", ""))) == canonical:
                return share
        return None

    def p2p_bucket_in_use(self, bucket: str, *, exclude_id: str | None = None) -> Share | None:
        """The other Direct-mode share syncing *bucket*, if any.

        In Direct mode the device identity is per installation (the client's
        ``HSYNC_DEVICE_DIR``), so two Direct-mode shares on one bucket are the
        same device to the mesh: they cannot discover each other and evict each
        other's session. Server mode uses a per-session id and is unaffected.
        """
        target = bucket.strip()
        if not target:
            return None
        for share in self._book().shares:
            if share.id == exclude_id:
                continue
            if direct_mode(share.values) and share_bucket(share.values) == target:
                return share
        return None

    # ── snapshot / apply ────────────────────────────────────────────────────
    def _capture(self) -> dict[str, object]:
        values: dict[str, object] = {}
        for key, (default, kind) in SHARE_KEYS.items():
            if self._s.contains(key):
                values[key] = self._s.value(key, default, kind)
        return values

    def _scope_secrets(self, share_id: str, values: dict[str, object]) -> None:
        """Point the two secret keys at this share's own credential entries.

        Each share owns ``shares/<id>/<key>``. A record built from another one
        (New, Duplicate) or from flat keys still references its source's entry,
        so the secret is copied into the share's own entry and the record
        references that. An empty or unresolvable value stays as it is, and so
        does the record when the store refuses the copy.
        """
        for key in _SECRET_KEYS:
            stored = str(values.get(key, ""))
            account = _share_account(share_id, key)
            if stored == credential_ref(account):
                continue
            plain = resolve_secret(stored)
            if not plain:
                continue
            try:
                put_credential(account, plain)
            except CredentialStoreUnavailable as exc:
                log.warning(f"Share {share_id}: cannot scope {key} to its own entry: {exc}")
                continue
            values[key] = credential_ref(account)

    def snapshot_active(self) -> Share | None:
        """Write the current flat keys into the active share's record.

        The flat keys are the live configuration, so they are adopted as they
        are, with one exception: a folder belongs to exactly one share (the
        client takes a per-directory instance lock and keeps a per-folder state
        DB), so a flat ``path/local`` another share claims is refused — the
        record keeps its own folder and that value is written back. The
        claiming share is returned so the caller can report the discarded
        write; ``None`` means the record was adopted unchanged.
        """
        book = self._book()
        share = next((s for s in book.shares if s.id == book.active), None)
        if share is None:
            return None
        values = self._capture()
        self._scope_secrets(share.id, values)
        conflict = self.folder_in_use(str(values.get("path/local", "")), exclude_id=share.id)
        if conflict is not None:
            values["path/local"] = str(share.values.get("path/local", ""))
            self._s.setValue("path/local", values["path/local"])
            self._s.sync()
        share.values = values
        self._write(book)
        return conflict

    def apply(self, share_id: str) -> None:
        """Write *share_id*'s record into the flat keys (the active projection)."""
        book = self._book()
        share = next((s for s in book.shares if s.id == share_id), None)
        if share is None:
            raise KeyError(share_id)
        # Clear every per-share key first so a value the target does not set can
        # never leak from the share that was active.
        for key in SHARE_KEYS:
            self._s.remove(key)
        for key, value in share.values.items():
            if _is_share_key(key):
                self._s.setValue(key, value)
        book.active = share_id
        self._write(book)

    def sync_from_flat(self) -> Share | None:
        """Ensure a share exists for the flat keys and refresh it (Settings/wizard).

        Returns the share whose folder the flat keys claimed when the active
        share kept its own (see ``snapshot_active``).
        """
        self.ensure_first_share()
        return self.snapshot_active()

    # ── first share ─────────────────────────────────────────────────────────
    def _is_configured(self) -> bool:
        return bool(str(self._s.value("path/local", "", str)).strip()) or self._s.contains(
            "sync/bucket"
        )

    def _default_name(self) -> str:
        bucket = str(self._s.value("sync/bucket", "", str)).strip()
        if bucket and bucket != DEFAULT_BUCKET:
            return bucket
        folder = str(self._s.value("path/local", "", str)).strip()
        if folder:
            return default_share_name(folder)
        return bucket or default_share_name("")

    def ensure_first_share(self, share_id: str | None = None) -> None:
        """Create share #1 from configured flat keys while the store is empty.

        Configured flat keys always have a share: startup and every settings
        commit call this. *share_id* is the id a writer already stored the
        share's first secret under (``new_share_id``); a fresh id otherwise.
        """
        book = self._book()
        if book.shares or not self._is_configured():
            return
        values = self._capture()
        share = Share(id=share_id or self.new_share_id(), name=self._default_name(), values=values)
        self._scope_secrets(share.id, values)
        book.shares = [share]
        book.active = share.id
        self._write(book)

    # ── record editing ──────────────────────────────────────────────────────
    def _record(self, book: ShareBook, share_id: str) -> Share:
        share = next((s for s in book.shares if s.id == share_id), None)
        if share is None:
            raise KeyError(share_id)
        return share

    def read_value(self, share_id: str, key: str) -> object | None:
        """*share_id*'s stored value for *key*, ``None`` when the record has none.

        Raises:
            KeyError: unknown share, or *key* is not a per-share key.
        """
        if key not in SHARE_KEYS:
            raise KeyError(key)
        return self._record(self._book(), share_id).values.get(key)

    def write_values(self, share_id: str, mapping: dict[str, object]) -> None:
        """Store *mapping* into *share_id*'s record in one write.

        Raises:
            KeyError: unknown share, or a key that is not a per-share key.
        """
        unknown = [key for key in mapping if key not in SHARE_KEYS]
        if unknown:
            raise KeyError(unknown[0])
        book = self._book()
        self._record(book, share_id).values.update(mapping)
        self._write(book)

    def remove_keys(self, share_id: str, keys: list[str]) -> None:
        """Drop *keys* from *share_id*'s record (an absent key is fine).

        Raises:
            KeyError: unknown share, or a key that is not a per-share key.
        """
        unknown = [key for key in keys if key not in SHARE_KEYS]
        if unknown:
            raise KeyError(unknown[0])
        book = self._book()
        values = self._record(book, share_id).values
        for key in keys:
            values.pop(key, None)
        self._write(book)

    # ── CRUD ────────────────────────────────────────────────────────────────
    @staticmethod
    def bucket_for(name: str, folder: str) -> str:
        """The bucket a new share created from *name*/*folder* will sync into."""
        return default_share_name(name.strip() or folder or "")

    def create_from_active(self, name: str, folder: str) -> Share:
        """Append a new share copying the active one, with a new name/folder.

        The active share is not changed here: the caller switches explicitly so
        the outgoing share is snapshotted before the projection moves.
        """
        book = self._book()
        source = next((s for s in book.shares if s.id == book.active), None)
        if source is not None:
            # Refresh the active record from the live flat keys first: several
            # paths (bandwidth dialog, key re-prompts) write the projection
            # without going through the snapshot points.
            self.snapshot_active()
            book = self._book()
            source = next((s for s in book.shares if s.id == book.active), None)
        values = copy.deepcopy(source.values) if source is not None else self._capture()
        values["path/local"] = folder
        values["sync/bucket"] = self.bucket_for(name, folder)
        share = Share(id=self.new_share_id(), name=name.strip(), values=values)
        self._scope_secrets(share.id, values)
        book.shares.append(share)
        self._write(book)
        return share

    def duplicate(self, share_id: str, name: str, folder: str) -> Share:
        """Append a copy of *share_id* with a new name/folder (active unchanged)."""
        book = self._book()
        source = next((s for s in book.shares if s.id == share_id), None)
        if source is None:
            raise KeyError(share_id)
        if share_id == book.active:
            self.snapshot_active()
            book = self._book()
            source = next((s for s in book.shares if s.id == share_id), None)
            if source is None:
                raise KeyError(share_id)
        values = copy.deepcopy(source.values)
        values["path/local"] = folder
        values["sync/bucket"] = self.bucket_for(name, folder)
        share = Share(id=self.new_share_id(), name=name.strip(), values=values)
        self._scope_secrets(share.id, values)
        book.shares.append(share)
        self._write(book)
        return share

    def rename(self, share_id: str, name: str) -> None:
        """Rename the label only; the bucket (the identifier) is untouched."""
        book = self._book()
        share = next((s for s in book.shares if s.id == share_id), None)
        if share is None:
            raise KeyError(share_id)
        share.name = name.strip()
        self._write(book)

    def delete(self, share_id: str, *, next_active: str = "") -> str:
        """Remove a share; returns the new active id (``""`` when none remain).

        *next_active* is the id the caller wants to activate when the removed
        share was the active one — its visible neighbour — so the window lands on
        the row the user is looking at instead of an arbitrary record. The
        caller owns the engine stop and the optional client-state reset; the
        store never touches files. The share's own credential-store entries
        (``shares/<id>/<key>``) are withdrawn with it.
        """
        book = self._book()
        if len(book.shares) <= 1:
            raise ValueError("cannot delete the last share")
        book.shares = [s for s in book.shares if s.id != share_id]
        # The deleted share's own credential entries have no owner any more.
        for key in _SECRET_KEYS:
            drop_credential(_share_account(share_id, key))
        if book.active == share_id:
            survivors = {s.id for s in book.shares}
            if next_active in survivors:
                book.active = next_active
            elif book.shares:
                book.active = min(book.shares, key=sort_key).id
            else:
                book.active = ""
        self._write(book)
        return book.active
