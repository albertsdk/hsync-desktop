# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.crypto module."""

import importlib
import os

import pytest

import hsync_desktop.crypto as crypto
from tests._helpers import _FakeKeyring


class _FakeSettings:
    """Dict-backed ``SettingsLike``: the ``QSettings`` slice crypto needs."""

    def __init__(self, values: dict[str, object] | None = None) -> None:
        self.values = dict(values or {})

    def value(self, key, default_value=None, value_type=None):
        return self.values.get(key, default_value)

    def setValue(self, key, value):
        self.values[key] = value


@pytest.fixture
def store(monkeypatch):
    """Install a working in-memory credential store for the test."""
    fake = _FakeKeyring()
    monkeypatch.setattr(crypto, "_keyring", fake)
    monkeypatch.setattr(crypto, "_keyring_warned", False)
    return fake


class TestEncryptionPrefix:
    """Test encryption prefix constant."""

    def test_enc_prefix(self):
        assert crypto._ENC_PREFIX == "enc::"


class TestEncryptValue:
    """Test encrypt_value function."""

    def test_encrypt_empty_string(self):
        result = crypto.encrypt_value("")
        assert result == ""

    def test_encrypt_none_value(self):
        result = crypto.encrypt_value("")
        assert result == ""

    def test_encrypt_returns_prefixed_token(self):
        result = crypto.encrypt_value("test-secret")
        assert result.startswith(crypto._ENC_PREFIX)

    def test_encrypt_produces_different_tokens(self):
        """Encrypting the same value twice should produce different tokens (due to IV)."""
        val = "my-secret-key"
        result1 = crypto.encrypt_value(val)
        result2 = crypto.encrypt_value(val)
        # Both should have prefix
        assert result1.startswith(crypto._ENC_PREFIX)
        assert result2.startswith(crypto._ENC_PREFIX)
        # But should be different due to random IV
        assert result1 != result2


class TestDecryptValue:
    """Test decrypt_value function."""

    def test_decrypt_empty_string(self):
        result = crypto.decrypt_value("")
        assert result == ""

    def test_decrypt_none_value(self):
        result = crypto.decrypt_value("")
        assert result == ""

    def test_decrypt_plain_text_returns_unchanged(self):
        """Values without encryption prefix should be returned as-is."""
        plain = "some-plain-text"
        result = crypto.decrypt_value(plain)
        assert result == plain

    def test_decrypt_encrypted_value(self):
        """Encrypt then decrypt should return original value."""
        original = "my-secret-api-key"
        encrypted = crypto.encrypt_value(original)
        decrypted = crypto.decrypt_value(encrypted)
        assert decrypted == original

    def test_decrypt_invalid_token_returns_empty(self):
        """Invalid encryption token should return empty string."""
        result = crypto.decrypt_value("enc::invalid-token")
        assert result == ""

    def test_decrypt_wrong_prefix_but_encoded(self):
        """Token with wrong prefix but valid base64 should be treated as plain."""
        result = crypto.decrypt_value("wrong::somebase64data")
        # Should be returned as-is since it doesn't have the correct prefix
        assert result == "wrong::somebase64data"

    def test_roundtrip_various_strings(self):
        """Test roundtrip with various string types."""
        test_values = [
            "simple",
            "with spaces",
            "with/slash",
            "with\nnewline",
            "unicode: èàü",
            "numbers: 12345",
            "special: !@#$%^&*()",
        ]
        for original in test_values:
            encrypted = crypto.encrypt_value(original)
            decrypted = crypto.decrypt_value(encrypted)
            assert decrypted == original, f"Failed for: {original}"


class TestAppSalt:
    """Test application salt constant."""

    def test_app_salt_is_bytes(self):
        assert isinstance(crypto._APP_SALT, bytes)

    def test_app_salt_contains_version(self):
        assert b"v1" in crypto._APP_SALT


class TestKeyringBackedSecrets:
    """A working credential store holds the secret; settings keep a reference."""

    def test_store_secret_keeps_only_a_reference_in_settings(self, store):
        settings = _FakeSettings()

        crypto.store_secret("connection/api_key", "s3cr3t", settings=settings)

        assert settings.values["connection/api_key"] == "keyring::connection/api_key"
        assert store.entries[("hsync-desktop", "connection/api_key")] == "s3cr3t"
        assert "s3cr3t" not in str(settings.values)

    def test_load_secret_reads_the_store_through_the_reference(self, store):
        store.entries[("hsync-desktop", "p2p/key")] = "group-key"
        settings = _FakeSettings({"p2p/key": "keyring::p2p/key"})

        assert crypto.load_secret("p2p/key", settings=settings) == "group-key"

    def test_store_secret_with_an_empty_value_withdraws_both(self, store):
        store.entries[("hsync-desktop", "connection/api_key")] = "old"
        settings = _FakeSettings({"connection/api_key": "keyring::connection/api_key"})

        crypto.store_secret("connection/api_key", "", settings=settings)

        assert ("hsync-desktop", "connection/api_key") not in store.entries
        assert settings.values["connection/api_key"] == ""

    def test_a_dangling_reference_yields_the_default(self, store):
        settings = _FakeSettings({"connection/api_key": "keyring::connection/api_key"})

        assert crypto.load_secret("connection/api_key", settings=settings) == ""
        assert crypto.resolve_secret("keyring::connection/api_key", "fallback") == "fallback"


class TestSecretMigration:
    """A legacy settings value moves to the credential store once, safely."""

    def test_a_legacy_token_migrates_to_the_store(self, store):
        settings = _FakeSettings({"connection/api_key": crypto.encrypt_value("legacy")})

        assert crypto.load_secret("connection/api_key", settings=settings) == "legacy"
        assert store.entries[("hsync-desktop", "connection/api_key")] == "legacy"
        assert settings.values["connection/api_key"] == "keyring::connection/api_key"

    def test_a_legacy_plain_value_migrates_to_the_store(self, store):
        settings = _FakeSettings({"p2p/key": "plain-secret"})

        assert crypto.load_secret("p2p/key", settings=settings) == "plain-secret"
        assert settings.values["p2p/key"] == "keyring::p2p/key"

    def test_no_migration_when_the_store_drops_the_write(self, monkeypatch):
        """A store that cannot read the entry back must not replace a value."""
        monkeypatch.setattr(crypto, "_keyring", _FakeKeyring(drop_writes=True))
        monkeypatch.setattr(crypto, "_keyring_warned", False)
        legacy = crypto.encrypt_value("legacy")
        settings = _FakeSettings({"connection/api_key": legacy})

        assert crypto.load_secret("connection/api_key", settings=settings) == "legacy"
        assert settings.values["connection/api_key"] == legacy


class TestFernetFallback:
    """Without a usable store the previous encrypted-settings behaviour stays."""

    def test_store_secret_falls_back_to_the_encrypted_value(self, monkeypatch):
        monkeypatch.setattr(crypto, "_keyring", _FakeKeyring(fail_on_write=True))
        monkeypatch.setattr(crypto, "_keyring_warned", False)
        settings = _FakeSettings()

        crypto.store_secret("connection/api_key", "s3cr3t", settings=settings)

        stored = str(settings.values["connection/api_key"])
        assert stored.startswith(crypto._ENC_PREFIX)
        assert "s3cr3t" not in stored
        assert crypto.load_secret("connection/api_key", settings=settings) == "s3cr3t"

    def test_without_the_keyring_module_the_fallback_is_used(self, monkeypatch):
        monkeypatch.setattr(crypto, "_keyring", None)
        settings = _FakeSettings()

        crypto.store_secret("p2p/key", "secret", settings=settings)

        assert str(settings.values["p2p/key"]).startswith(crypto._ENC_PREFIX)
        assert crypto.load_secret("p2p/key", settings=settings) == "secret"


class TestDamagedStoredValues:
    """A damaged value leaves the field empty instead of breaking the load."""

    def test_a_non_ascii_prefixed_value_is_empty_instead_of_raising(self):
        assert crypto.decrypt_value("enc::café") == ""

    def test_a_damaged_token_is_empty(self):
        assert crypto.decrypt_value("enc::not-a-token") == ""


class TestPlatformCredentialStore:
    """Round-trip against the real store when the host has one."""

    def test_round_trip_through_the_platform_store(self, monkeypatch):
        try:
            real_keyring = importlib.import_module("keyring")
        except ImportError:
            pytest.skip("keyring is not installed")
        # The autouse fixture installs an in-memory double; this test wants the
        # real backend of the host, and restores the double on teardown.
        monkeypatch.setattr(crypto, "_keyring", real_keyring)
        monkeypatch.setattr(crypto, "_keyring_warned", False)
        # Unique per process: two concurrent runs must not race on one entry.
        key = f"hsync-desktop-pytest-probe-{os.getpid()}"
        if not crypto._keyring_store(key, "probe-secret"):
            pytest.skip("the platform credential store is unavailable")
        try:
            settings = _FakeSettings()
            crypto.store_secret(key, "probe-secret", settings=settings)
            assert settings.values[key] == f"keyring::{key}"
            assert crypto.load_secret(key, settings=settings) == "probe-secret"
        finally:
            crypto._keyring_delete(key)
