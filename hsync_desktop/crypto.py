# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Encryption and OS credential-store helpers for sensitive settings.

A secret has two possible homes, chosen per value when it is written:

* the platform credential store (Secret Service on Linux, Keychain on macOS,
  Credential Manager on Windows) through ``keyring`` — preferred whenever a
  backend works, because the settings file then holds only a
  ``keyring::<key>`` reference: a copied profile or machine backup carries no
  usable credential;
* Fernet with a key derived from the machine-id, the user name and a fixed
  application salt — the fallback for a host without a credential store. It
  keeps the value out of plain text, but the same machine identifiers decrypt
  it, so it is obfuscation rather than protection.

``load_secret`` resolves a stored value and migrates a legacy one (an ``enc::``
token or a plain string) into the credential store, but only after that store
has proven it can read the entry back.

Consumers: ``hsync_desktop.settings`` (settings dialog and the credential
prompts), ``hsync_desktop.wizard`` (draft and apply), ``hsync_desktop.engine``
(secret transport to the client) and ``hsync_desktop.main_window``.
"""

from __future__ import annotations

import base64
import getpass
import platform
import sys
from typing import Protocol

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from loguru import logger as log

from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG

try:  # A build without the backend degrades to Fernet, never crashes settings.
    import keyring as _keyring
except Exception:  # pragma: no cover - exercised by the fallback tests
    _keyring = None  # type: ignore[assignment]

# Fixed application salt – changing this invalidates all previously encrypted values.
_APP_SALT = b"hsync-desktop-settings-v1"

# Prefix added to encrypted values so we can distinguish them from plain-text
# values (e.g. during migration from an older unencrypted configuration).
_ENC_PREFIX = "enc::"

# Prefix of a settings value that only *references* a credential-store entry.
_KEYRING_REF_PREFIX = "keyring::"

# Service name the OS credential store files the entries under.
_KEYRING_SERVICE = "hsync-desktop"

# Warn once per process: a headless host would otherwise repeat the same line
# for every secret it reads.
_keyring_warned = False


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


def _warn_keyring_once(exc: BaseException) -> None:
    """Log once that the OS credential store is unusable on this host."""
    global _keyring_warned
    if _keyring_warned:
        return
    _keyring_warned = True
    log.warning(
        f"OS credential store unavailable ({type(exc).__name__}: {exc}); "
        "secrets stay in the encrypted settings file"
    )


def _keyring_store(account: str, secret: str) -> bool:
    """Write *secret* to the credential store and verify it reads back.

    Returns False when no backend works; the caller then keeps the Fernet
    fallback. The read-back is what makes a migration safe: a store that
    accepts a write but cannot return it must not replace a working value.
    """
    if _keyring is None:
        return False
    try:
        _keyring.set_password(_KEYRING_SERVICE, account, secret)
        persisted = _keyring.get_password(_KEYRING_SERVICE, account)
    except Exception as exc:
        _warn_keyring_once(exc)
        return False
    if persisted != secret:
        _warn_keyring_once(RuntimeError("the stored secret did not read back"))
        return False
    return True


def _keyring_get(account: str) -> str | None:
    """Return the credential-store entry for *account*, or ``None``."""
    if _keyring is None:
        return None
    try:
        return _keyring.get_password(_KEYRING_SERVICE, account)
    except Exception as exc:
        _warn_keyring_once(exc)
        return None


def _keyring_delete(account: str) -> None:
    """Drop the credential-store entry for *account* (absent entry is fine)."""
    if _keyring is None:
        return
    try:
        _keyring.delete_password(_KEYRING_SERVICE, account)
    except Exception:
        # Keyring raises PasswordDeleteError for a missing entry, and an
        # unreadable store is equally harmless: nothing will reference it.
        pass


def _keyring_ref(key: str) -> str:
    """Return the settings value that references *key* in the credential store."""
    return f"{_KEYRING_REF_PREFIX}{key}"


def resolve_secret(stored: str, default: str = "") -> str:
    """Resolve a raw stored settings value to its plain secret.

    A ``keyring::`` reference reads the credential store, an ``enc::`` token is
    decrypted, and anything else is a legacy plain value. An unreadable entry,
    a damaged token and an empty value all yield *default*.
    """
    if not stored:
        return default
    if stored.startswith(_KEYRING_REF_PREFIX):
        secret = _keyring_get(stored[len(_KEYRING_REF_PREFIX) :])
        return secret or default
    return decrypt_value(stored) or default


def load_secret(key: str, default: str = "", settings: SettingsLike | None = None) -> str:
    """Read the secret stored under *key* and migrate a legacy value in place.

    The plain secret is returned either way. When the settings hold a legacy
    value (``enc::`` token or plain text) and the credential store accepts and
    returns it, the entry is written there and the settings keep only the
    reference; when the store is unusable the legacy value stays untouched.
    """
    store = settings if settings is not None else _settings()
    stored = str(store.value(key, "", str))
    secret = resolve_secret(stored, default)
    if (
        secret
        and secret != default
        and stored
        and not stored.startswith(_KEYRING_REF_PREFIX)
        and _keyring_store(key, secret)
    ):
        store.setValue(key, _keyring_ref(key))
    return secret


def store_secret(key: str, value: str, settings: SettingsLike | None = None) -> None:
    """Persist *value* under *key* in the credential store, or the fallback.

    An empty value withdraws both the credential-store entry and the settings
    value, so clearing a key in the UI never leaves a stale secret behind.
    """
    store = settings if settings is not None else _settings()
    if not value:
        drop_credential(key)
        store.setValue(key, "")
        return
    if put_credential(key, value):
        store.setValue(key, credential_ref(key))
        return
    store.setValue(key, encrypt_value(value))


def put_credential(account: str, value: str) -> bool:
    """Write *value* under *account* in the credential store, verified.

    Returns False when no backend works; the caller then keeps its previous
    storage (the encrypted settings value). Consumers:
    ``hsync_desktop/shares/store.py`` (per-share entries) and ``store_secret``.
    """
    return _keyring_store(account, value)


def drop_credential(account: str) -> None:
    """Remove *account*'s credential-store entry (an absent entry is fine).

    Consumers: ``hsync_desktop/shares/store.py`` (share deletion) and
    ``store_secret``.
    """
    _keyring_delete(account)


def credential_ref(account: str) -> str:
    """The settings value that references *account*'s credential-store entry.

    Consumers: ``hsync_desktop/shares/store.py`` (per-share records) and
    ``store_secret``.
    """
    return _keyring_ref(account)


def _get_machine_id() -> str:
    """Return a stable machine identifier."""
    # Linux: /etc/machine-id
    try:
        with open("/etc/machine-id") as f:
            mid = f.read().strip()
            if mid:
                return mid
    except OSError:
        pass

    # macOS: IOPlatformSerialNumber via system_profiler (fallback)
    if sys.platform == "darwin":
        import subprocess

        try:
            out = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                text=True,
                timeout=5,
            )
            for line in out.splitlines():
                if "IOPlatformUUID" in line:
                    return line.split('"')[-2]
        except Exception:
            pass

    # Windows: MachineGuid from registry
    if sys.platform == "win32":
        import winreg  # type: ignore[import-untyped]

        try:
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
            )
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            winreg.CloseKey(key)
            return str(value)
        except Exception:
            pass

    # Ultimate fallback: hostname + platform
    return f"{platform.node()}-{platform.machine()}"


def _derive_key() -> bytes:
    """Derive a 32-byte Fernet key from machine-id + username."""
    identity = f"{_get_machine_id()}:{getpass.getuser()}".encode()
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_APP_SALT,
        iterations=480_000,
    )
    raw = kdf.derive(identity)
    return base64.urlsafe_b64encode(raw)


# Module-level cached key (derived once per process).
_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_derive_key())
    return _fernet


def encrypt_value(plain: str) -> str:
    """Encrypt a plain-text string and return a prefixed token."""
    if not plain:
        return ""
    token = _get_fernet().encrypt(plain.encode("utf-8"))
    return _ENC_PREFIX + token.decode("ascii")


def decrypt_value(stored: str) -> str:
    """Decrypt a stored value.

    If *stored* does not carry the encryption prefix it is returned as-is
    (transparent migration from plain-text settings).

    Returns an empty string when the value cannot be decoded — a corrupted
    token, a changed machine identity, or a character the token alphabet cannot
    represent (a hand-edited or truncated settings file) — so the caller can
    offer the field for re-entry instead of failing to load.
    """
    if not stored:
        return ""
    if not stored.startswith(_ENC_PREFIX):
        # Plain-text value from a previous version – return unchanged.
        return stored
    try:
        token = stored[len(_ENC_PREFIX) :].encode("ascii")
        return _get_fernet().decrypt(token).decode("utf-8")
    except InvalidToken:
        # Token is corrupted or key changed – return empty to force re-entry.
        return ""
    except Exception:
        # Unexpected error (non-ASCII token, base64/UTF-8 failure, …): an empty
        # value keeps the settings dialog usable.
        return ""
