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
    return fake


class TestKeyringBackedSecrets:
    """The credential store holds the secret; settings keep a reference."""

    def test_store_secret_keeps_only_a_reference_in_settings(self, store):
        settings = _FakeSettings()

        crypto.store_secret(
            "connection/api_key",
            "s3cr3t",
            settings=settings,
            account="shares/s1/connection/api_key",
        )

        assert settings.values["connection/api_key"] == "keyring::shares/s1/connection/api_key"
        assert store.entries[("hsync-desktop", "shares/s1/connection/api_key")] == "s3cr3t"
        assert ("hsync-desktop", "connection/api_key") not in store.entries
        assert "s3cr3t" not in str(settings.values)

    def test_load_secret_reads_the_store_through_the_reference(self, store):
        store.entries[("hsync-desktop", "p2p/key")] = "group-key"
        settings = _FakeSettings({"p2p/key": "keyring::p2p/key"})

        assert crypto.load_secret("p2p/key", settings=settings) == "group-key"

    def test_store_secret_with_an_empty_value_withdraws_both(self, store):
        store.entries[("hsync-desktop", "shares/s1/connection/api_key")] = "old"
        settings = _FakeSettings({"connection/api_key": "keyring::shares/s1/connection/api_key"})

        crypto.store_secret(
            "connection/api_key", "", settings=settings, account="shares/s1/connection/api_key"
        )

        assert ("hsync-desktop", "shares/s1/connection/api_key") not in store.entries
        assert settings.values["connection/api_key"] == ""

    def test_a_dangling_reference_yields_the_default(self, store):
        settings = _FakeSettings({"connection/api_key": "keyring::connection/api_key"})

        assert crypto.load_secret("connection/api_key", settings=settings) == ""
        assert crypto.resolve_secret("keyring::connection/api_key", "fallback") == "fallback"


class TestOnlyReferencesNameSecrets:
    """A settings value that is not a reference is never taken as a secret."""

    @pytest.mark.parametrize("stored", ["", "plain-secret", "enc::gAAAAAB-token"])
    def test_a_non_reference_value_yields_the_default(self, store, stored):
        settings = _FakeSettings({"p2p/key": stored})

        assert crypto.load_secret("p2p/key", "default", settings=settings) == "default"
        assert settings.values["p2p/key"] == stored
        assert store.entries == {}

    def test_an_unreadable_store_yields_the_default(self, monkeypatch):
        monkeypatch.setattr(crypto, "_keyring", _FakeKeyring(fail_on_read=True))

        assert crypto.resolve_secret("keyring::p2p/key", "default") == "default"


class TestUnavailableCredentialStore:
    """Without a working store a secret is refused, never written elsewhere."""

    @pytest.mark.parametrize(
        "backend",
        [None, _FakeKeyring(fail_on_write=True), _FakeKeyring(drop_writes=True)],
        ids=["no-keyring-module", "write-fails", "write-not-read-back"],
    )
    def test_store_secret_raises_and_keeps_the_previous_value(self, monkeypatch, backend):
        monkeypatch.setattr(crypto, "_keyring", backend)
        settings = _FakeSettings({"connection/api_key": "keyring::connection/api_key"})

        with pytest.raises(crypto.CredentialStoreUnavailable):
            crypto.store_secret(
                "connection/api_key",
                "s3cr3t",
                settings=settings,
                account="shares/s1/connection/api_key",
            )

        assert settings.values == {"connection/api_key": "keyring::connection/api_key"}

    def test_clearing_a_secret_needs_no_store(self, monkeypatch):
        monkeypatch.setattr(crypto, "_keyring", None)
        settings = _FakeSettings({"p2p/key": "keyring::p2p/key"})

        crypto.store_secret("p2p/key", "", settings=settings, account="shares/s1/p2p/key")

        assert settings.values["p2p/key"] == ""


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
        # Unique per process: two concurrent runs must not race on one entry.
        key = f"hsync-desktop-pytest-probe-{os.getpid()}"
        try:
            crypto.put_credential(key, "probe-secret")
        except crypto.CredentialStoreUnavailable:
            pytest.skip("the platform credential store is unavailable")
        try:
            settings = _FakeSettings()
            crypto.store_secret(key, "probe-secret", settings=settings, account=key)
            assert settings.values[key] == f"keyring::{key}"
            assert crypto.load_secret(key, settings=settings) == "probe-secret"
        finally:
            crypto.drop_credential(key)
