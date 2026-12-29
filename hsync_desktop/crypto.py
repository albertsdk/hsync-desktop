# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
OS credential-store helpers for sensitive settings.

Every secret lives in the platform credential store (Secret Service on Linux,
Keychain on macOS, Credential Manager on Windows) through ``keyring``. The
settings file holds only a ``keyring::<account>`` reference, so a copied
profile or a machine backup carries no usable credential. A host without a
working credential store cannot save a secret: ``store_secret`` raises
``CredentialStoreUnavailable`` and the caller tells the user, instead of
writing the secret anywhere weaker.

Consumers: ``hsync_desktop.settings`` (settings dialog and the credential
prompts), ``hsync_desktop.wizard`` (draft and apply), ``hsync_desktop.engine``
(secret transport to the client), ``hsync_desktop.shares`` (per-share entries)
and ``hsync_desktop.main_window``.
"""

from __future__ import annotations

import contextlib
from typing import Protocol

from loguru import logger as log

from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG

try:  # A build without the backend must still open the settings to say so.
    import keyring as _keyring
except Exception:  # pragma: no cover - exercised by the unavailable-store tests
    _keyring = None  # type: ignore[assignment]

# Prefix of a settings value that references a credential-store entry.
_KEYRING_REF_PREFIX = "keyring::"

# Service name the OS credential store files the entries under.
_KEYRING_SERVICE = "hsync-desktop"


class CredentialStoreUnavailable(RuntimeError):
    """No working OS credential store: the secret was not saved."""


class SettingsLike(Protocol):
    """The ``QSettings`` slice this module needs (keeps ``crypto`` Qt-free)."""

    def value(self, key: str, default_value: object = None, value_type: object = None) -> object:
        """Return the stored value for *key* (``QSettings`` semantics)."""
        ...

    def setValue(self, key: str, value: object) -> None:
        """Store *value* under *key* (``QSettings`` signature)."""
        ...


def _settings() -> SettingsLike:
    """Open the application settings (imported lazily so tests need no Qt)."""
    from PySide6.QtCore import QSettings

    return QSettings(SETTINGS_ORG, SETTINGS_APP)


def _keyring_get(account: str) -> str | None:
    """Return the credential-store entry for *account*, or ``None``."""
    if _keyring is None:
        return None
    try:
        return _keyring.get_password(_KEYRING_SERVICE, account)
    except Exception as exc:
        log.warning(f"Cannot read {account!r} from the OS credential store: {exc}")
        return None


def resolve_secret(stored: str, default: str = "") -> str:
    """Resolve a raw stored settings value to its plain secret.

    Only a ``keyring::`` reference names a secret. An empty value, any other
    value and an unreadable entry all yield *default*, so the caller offers
    the field for re-entry.
    """
    if not stored.startswith(_KEYRING_REF_PREFIX):
        return default
    return _keyring_get(stored[len(_KEYRING_REF_PREFIX) :]) or default


def load_secret(key: str, default: str = "", settings: SettingsLike | None = None) -> str:
    """Return the secret the settings reference under *key*, or *default*."""
    store = settings if settings is not None else _settings()
    return resolve_secret(str(store.value(key, "", str)), default)


def secret_unreadable(key: str, settings: SettingsLike) -> bool:
    """True when the settings name a secret under *key* that cannot be read."""
    stored = str(settings.value(key, "", str))
    return bool(stored) and not resolve_secret(stored)


def store_secret(key: str, value: str, settings: SettingsLike, *, account: str) -> None:
    """Persist *value* in *account*'s credential-store entry, referenced from *key*.

    The account names the owner of the secret (a share's own entry, or the
    wizard draft's), so two owners never write the same entry. An empty value
    withdraws both the credential-store entry and the settings value, so
    clearing a key in the UI never leaves a stale secret behind.

    Raises:
        CredentialStoreUnavailable: no backend stored the secret; the settings
            keep their previous value.
    """
    if not value:
        drop_credential(account)
        settings.setValue(key, "")
        return
    put_credential(account, value)
    settings.setValue(key, credential_ref(account))


def put_credential(account: str, value: str) -> None:
    """Write *value* under *account* in the credential store and read it back.

    The read-back rejects a backend that accepts a write it cannot return.

    Raises:
        CredentialStoreUnavailable: no backend stored the secret.
    """
    if _keyring is None:
        raise CredentialStoreUnavailable("the keyring package is not installed")
    try:
        _keyring.set_password(_KEYRING_SERVICE, account, value)
        persisted = _keyring.get_password(_KEYRING_SERVICE, account)
    except Exception as exc:
        raise CredentialStoreUnavailable(f"{type(exc).__name__}: {exc}") from exc
    if persisted != value:
        raise CredentialStoreUnavailable("the stored secret did not read back")


def drop_credential(account: str) -> None:
    """Remove *account*'s credential-store entry (an absent entry is fine)."""
    if _keyring is None:
        return
    # Keyring raises PasswordDeleteError for a missing entry, and an unreadable
    # store is equally harmless: nothing will reference it.
    with contextlib.suppress(Exception):
        _keyring.delete_password(_KEYRING_SERVICE, account)


def credential_ref(account: str) -> str:
    """The settings value that references *account*'s credential-store entry."""
    return f"{_KEYRING_REF_PREFIX}{account}"
