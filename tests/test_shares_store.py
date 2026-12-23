# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Unit tests for the share store (persistence, first share, projection, record editing)."""

from __future__ import annotations

import pytest

import hsync_desktop.crypto as crypto
from hsync_desktop.shares import BOOK_KEY, ShareStore
from hsync_desktop.shares.model import SCHEMA_VERSION, ShareBook
from tests._helpers import _settings


def _configured(tmp_path):
    s = _settings(tmp_path)
    s.setValue("path/local", str(tmp_path / "Team"))
    s.setValue("sync/bucket", "team")
    return s


def _store_api_key(s, store, value: str) -> None:
    """Store the active share's API key the way every writer does."""
    key = "connection/api_key"
    crypto.store_secret(key, value, settings=s, account=store.secret_account(key))


def _store_with_one_share(tmp_path):
    s = _configured(tmp_path)
    store = ShareStore(s)
    store.ensure_first_share()
    return s, store


class TestFirstShare:
    def test_the_first_share_records_the_configured_flat_keys(self, tmp_path):
        s = _configured(tmp_path)
        s.setValue("sync/continuous", False)
        store = ShareStore(s)

        store.ensure_first_share()

        shares = store.shares()
        assert len(shares) == 1
        assert shares[0].name == "team"
        assert shares[0].values["path/local"] == str(tmp_path / "Team")
        assert shares[0].values["sync/continuous"] is False
        # The flat keys (the live projection) are never touched.
        assert s.value("path/local") == str(tmp_path / "Team")
        assert s.value("sync/bucket") == "team"

    def test_fresh_install_stays_empty_until_configured(self, tmp_path):
        s = _settings(tmp_path)
        store = ShareStore(s)

        store.ensure_first_share()
        assert not store.has_shares()

        s.setValue("path/local", str(tmp_path / "Team"))
        s.setValue("sync/bucket", "team")
        store.sync_from_flat()
        assert len(store.shares()) == 1

    def test_the_first_share_is_named_from_the_folder_when_bucket_is_default(self, tmp_path):
        s = _settings(tmp_path)
        s.setValue("path/local", str(tmp_path / "Team Photos"))
        store = ShareStore(s)

        store.ensure_first_share()

        assert store.shares()[0].name == "team-photos"

    def test_a_corrupt_blob_is_quarantined_and_the_first_share_recreated(self, tmp_path):
        s = _configured(tmp_path)
        s.setValue(BOOK_KEY, "{not json")
        store = ShareStore(s)

        store.ensure_first_share()

        assert len(store.shares()) == 1
        assert [k for k in s.allKeys() if k.startswith(f"{BOOK_KEY}.corrupt-")]

    def test_an_unknown_version_is_treated_as_corrupt(self, tmp_path):
        s = _configured(tmp_path)
        s.setValue(BOOK_KEY, ShareBook(version=SCHEMA_VERSION + 1).to_json_text())
        store = ShareStore(s)

        assert store.shares() == []
        assert [k for k in s.allKeys() if k.startswith(f"{BOOK_KEY}.corrupt-")]


class TestCaptureAndApply:
    def test_snapshot_keeps_types(self, tmp_path):
        s = _configured(tmp_path)
        s.setValue("sync/continuous", False)
        s.setValue("sync/resync", 42)
        store = ShareStore(s)
        store.ensure_first_share()

        values = store.active().values
        assert values["sync/continuous"] is False
        assert values["sync/resync"] == 42
        assert values["p2p/enabled"] is True

    def test_apply_removes_a_key_the_target_does_not_set(self, tmp_path):
        s, store = _store_with_one_share(tmp_path)
        s.setValue("sync/filter_path", "sub")  # present only in the live keys

        store.apply(store.active_id())

        assert not s.contains("sync/filter_path")

    def test_apply_writes_the_target_values(self, tmp_path):
        s = _configured(tmp_path)
        store = ShareStore(s)
        store.ensure_first_share()
        second = store.create_from_active("Other", str(tmp_path / "Other"))

        store.apply(store.shares()[0].id)

        assert s.value("path/local") == str(tmp_path / "Team")
        assert store.active_id() == store.shares()[0].id
        assert store.get(second.id) is not None


def _trash(s) -> tuple[bool, int, int]:
    return (
        s.value("sync/trash_enabled", type=bool),
        s.value("sync/trash_retention", type=int),
        s.value("sync/trash_max_size_gb", type=int),
    )


def _set_trash(s, enabled: bool, days: int, gigabytes: int) -> None:
    s.setValue("sync/trash_enabled", enabled)
    s.setValue("sync/trash_retention", days)
    s.setValue("sync/trash_max_size_gb", gigabytes)


class TestTrashSettingsPerShare:
    """The trash switch, window and budget belong to a share, not to the app."""

    def test_each_share_keeps_its_own_trash_settings(self, tmp_path):
        s = _configured(tmp_path)
        _set_trash(s, False, 7, 5)
        store = ShareStore(s)
        store.ensure_first_share()
        first = store.active()
        second = store.create_from_active("B", str(tmp_path / "B"))
        store.apply(second.id)
        _set_trash(s, True, 30, 0)
        store.snapshot_active()

        store.apply(first.id)
        assert _trash(s) == (False, 7, 5)
        store.apply(second.id)
        assert _trash(s) == (True, 30, 0)

    def test_a_share_that_never_stored_them_does_not_inherit_them(self, tmp_path):
        """Unset keys mean "the environment or the client decides": keep them unset."""
        s, store = _store_with_one_share(tmp_path)
        first = store.active()
        second = store.create_from_active("B", str(tmp_path / "B"))
        store.apply(second.id)
        _set_trash(s, False, 7, 5)
        store.snapshot_active()

        store.apply(first.id)

        for key in ("sync/trash_enabled", "sync/trash_retention", "sync/trash_max_size_gb"):
            assert not s.contains(key), key


class TestCrud:
    def test_rename_keeps_the_bucket(self, tmp_path):
        _, store = _store_with_one_share(tmp_path)
        share = store.active()

        store.rename(share.id, "Renamed")

        renamed = store.get(share.id)
        assert renamed.name == "Renamed"
        assert renamed.values["sync/bucket"] == "team"

    def test_create_seeds_the_sanitized_bucket_and_folder(self, tmp_path):
        _, store = _store_with_one_share(tmp_path)
        first = store.active()

        share = store.create_from_active("Backup casa", str(tmp_path / "Backup"))

        assert share.name == "Backup casa"
        assert share.values["sync/bucket"] == "backup-casa"
        assert share.values["path/local"] == str(tmp_path / "Backup")
        # The active share is unchanged: the caller switches explicitly.
        assert store.active_id() == first.id

    def test_name_and_folder_uniqueness(self, tmp_path):
        _, store = _store_with_one_share(tmp_path)
        first = store.active()

        assert store.name_in_use("team")
        assert not store.name_in_use("team", exclude_id=first.id)
        found = store.folder_in_use(str(tmp_path / "Team"))
        assert found is not None and found.id == first.id
        assert store.folder_in_use(str(tmp_path / "Team"), exclude_id=first.id) is None

    def test_p2p_bucket_counts_only_direct_mode_shares(self, tmp_path):
        s, store = _store_with_one_share(tmp_path)
        s.setValue("p2p/enabled", True)
        store.snapshot_active()
        first = store.active()

        found = store.p2p_bucket_in_use(" team ")
        assert found is not None and found.id == first.id
        assert store.p2p_bucket_in_use("team", exclude_id=first.id) is None
        assert store.p2p_bucket_in_use("other") is None
        assert store.p2p_bucket_in_use("  ") is None

        s.setValue("p2p/enabled", False)
        store.snapshot_active()
        assert store.p2p_bucket_in_use("team") is None

    def test_secrets_are_scoped_per_share(self, tmp_path):
        """The live secret is copied into the share's own credential entry."""
        s, store = _store_with_one_share(tmp_path)
        store.snapshot_active()
        _store_api_key(s, store, "secret")
        store.snapshot_active()
        first = store.active()

        copied = store.create_from_active("B", str(tmp_path / "B"))

        own = f"keyring::shares/{first.id}/connection/api_key"
        assert store.active().values["connection/api_key"] == own
        assert copied.values["connection/api_key"] == (
            f"keyring::shares/{copied.id}/connection/api_key"
        )

    def test_a_refused_copy_keeps_referencing_the_source_entry(self, tmp_path, monkeypatch):
        s, store = _store_with_one_share(tmp_path)
        _store_api_key(s, store, "secret")
        store.snapshot_active()
        source = store.active()
        fake = crypto._keyring
        fake.fail_on_write = True

        copied = store.create_from_active("B", str(tmp_path / "B"))

        assert copied.values["connection/api_key"] == (
            f"keyring::shares/{source.id}/connection/api_key"
        )
        assert "secret" not in str(copied.values)

    def test_two_shares_keep_their_own_secrets(self, tmp_path):
        """Switching shares resolves each share's own key, never another's."""
        s, store = _store_with_one_share(tmp_path)
        _store_api_key(s, store, "key-a")
        store.snapshot_active()
        first = store.active()

        second = store.create_from_active("B", str(tmp_path / "B"))
        store.apply(second.id)
        _store_api_key(s, store, "key-b")
        store.snapshot_active()

        store.apply(first.id)
        assert crypto.resolve_secret(str(s.value("connection/api_key"))) == "key-a"
        store.apply(second.id)
        assert crypto.resolve_secret(str(s.value("connection/api_key"))) == "key-b"

    def test_deleting_a_share_withdraws_its_credentials(self, tmp_path):
        s, store = _store_with_one_share(tmp_path)
        _store_api_key(s, store, "key-a")
        store.snapshot_active()
        first = store.active()
        second = store.create_from_active("B", str(tmp_path / "B"))
        fake = crypto._keyring
        assert ("hsync-desktop", f"shares/{first.id}/connection/api_key") in fake.entries

        store.delete(second.id)

        assert ("hsync-desktop", f"shares/{second.id}/connection/api_key") not in fake.entries
        assert ("hsync-desktop", f"shares/{first.id}/connection/api_key") in fake.entries

    def test_delete_refuses_the_last_share(self, tmp_path):
        _, store = _store_with_one_share(tmp_path)

        with pytest.raises(ValueError):
            store.delete(store.active_id())

    def test_deleting_the_active_share_selects_the_first_remaining(self, tmp_path):
        _, store = _store_with_one_share(tmp_path)
        first = store.active()
        second = store.create_from_active("B", str(tmp_path / "B"))

        new_active = store.delete(second.id)

        assert new_active == first.id
        assert store.active_id() == first.id
        assert store.get(second.id) is None


class TestFolderOwnership:
    """A folder belongs to one share: the projection can never steal another's."""

    def test_a_clean_snapshot_reports_no_conflict(self, tmp_path):
        _, store = _store_with_one_share(tmp_path)

        assert store.snapshot_active() is None

    def test_snapshot_refuses_a_folder_another_share_claims(self, tmp_path):
        s, store = _store_with_one_share(tmp_path)
        team = store.active()
        beta = store.create_from_active("Beta", str(tmp_path / "Beta"))
        # A direct write (a hand-edited blob, a stale UI) claims Beta's folder.
        s.setValue("path/local", str(tmp_path / "Beta"))

        conflict = store.snapshot_active()

        assert conflict is not None and conflict.id == beta.id
        assert store.get(team.id).values["path/local"] == str(tmp_path / "Team")
        # The projection keeps the folder the record owns.
        assert s.value("path/local") == str(tmp_path / "Team")

    def test_sync_from_flat_reports_the_conflict(self, tmp_path):
        s, store = _store_with_one_share(tmp_path)
        beta = store.create_from_active("Beta", str(tmp_path / "Beta"))
        s.setValue("path/local", str(tmp_path / "Beta"))

        conflict = store.sync_from_flat()

        assert conflict is not None and conflict.id == beta.id


class TestModel:
    def test_share_book_round_trip(self):
        text = ShareBook(active="x", shares=[]).to_json_text()
        book = ShareBook.from_json_text(text)
        assert book.version == SCHEMA_VERSION
        assert book.active == "x"

    def test_unsupported_version_raises(self):
        with pytest.raises(ValueError):
            ShareBook.from_json_text('{"version": 999, "active": "", "shares": []}')


class TestRendezvousEndpoints:
    def test_every_saved_server_is_offered_once_active_first(self, tmp_path):
        s, store = _store_with_one_share(tmp_path)
        s.setValue("p2p/rendezvous_server_endpoints", "rdv.example.net")
        store.snapshot_active()
        other = store.create_from_active("Office", str(tmp_path / "Office"))
        other.values["p2p/rendezvous_server_endpoints"] = "rdv2.example.net:8443, rdv.example.net"
        book = store._book()
        book.shares = [other if share.id == other.id else share for share in book.shares]
        store._write(book)
        s.setValue("p2p/rendezvous_server_endpoints", "rdv3.example.net")

        assert store.rendezvous_endpoints() == (
            "rdv3.example.net",
            "rdv2.example.net:8443",
            "rdv.example.net",
        )

    def test_a_server_mode_configuration_offers_none(self, tmp_path):
        """A leftover value in a server-mode configuration is not a server in use."""
        s, store = _store_with_one_share(tmp_path)
        s.setValue("p2p/rendezvous_server_endpoints", "rdv.example.net")
        store.snapshot_active()
        other = store.create_from_active("Office", str(tmp_path / "Office"))
        other.values["p2p/enabled"] = False
        other.values["p2p/rendezvous_server_endpoints"] = "rdv2.example.net"
        book = store._book()
        book.shares = [other if share.id == other.id else share for share in book.shares]
        store._write(book)
        assert store.rendezvous_endpoints() == ("rdv.example.net",)

        s.setValue("p2p/enabled", False)
        store.snapshot_active()
        assert store.rendezvous_endpoints() == ()

    def test_a_value_that_no_longer_parses_is_skipped(self, tmp_path):
        s, store = _store_with_one_share(tmp_path)
        s.setValue("p2p/rendezvous_server_endpoints", "not a host")
        store.snapshot_active()

        assert store.rendezvous_endpoints() == ()


class TestSecretAccounts:
    def test_the_account_belongs_to_the_active_share_by_default(self, tmp_path):
        _s, store = _store_with_one_share(tmp_path)
        share_id = store.active_id()

        assert store.secret_account("p2p/key") == f"shares/{share_id}/p2p/key"
        assert store.secret_account("p2p/key", "abc") == "shares/abc/p2p/key"

    def test_no_share_means_no_account(self, tmp_path):
        store = ShareStore(_settings(tmp_path))

        with pytest.raises(LookupError):
            store.secret_account("connection/api_key")

    def test_only_secret_keys_have_an_account(self, tmp_path):
        _s, store = _store_with_one_share(tmp_path)

        with pytest.raises(KeyError):
            store.secret_account("sync/bucket")

    def test_new_share_ids_are_unique(self):
        assert ShareStore.new_share_id() != ShareStore.new_share_id()

    def test_the_first_share_takes_the_given_id(self, tmp_path):
        s = _configured(tmp_path)
        store = ShareStore(s)
        share_id = store.new_share_id()

        store.ensure_first_share(share_id)

        assert store.active_id() == share_id
        assert [share.id for share in store.shares()] == [share_id]

    def test_an_existing_share_ignores_a_later_id(self, tmp_path):
        _s, store = _store_with_one_share(tmp_path)
        first = store.active_id()

        store.ensure_first_share("other")

        assert [share.id for share in store.shares()] == [first]


class TestRecordEditing:
    def test_an_unknown_key_or_share_raises(self, tmp_path):
        _s, store = _store_with_one_share(tmp_path)
        share_id = store.active_id()

        with pytest.raises(KeyError):
            store.read_value(share_id, "appearance/theme")
        with pytest.raises(KeyError):
            store.write_values(share_id, {"network/bandwidth_upload": 1.0})
        with pytest.raises(KeyError):
            store.read_value("missing", "sync/bucket")

    def test_values_round_trip_with_their_type(self, tmp_path):
        _s, store = _store_with_one_share(tmp_path)
        other = store.create_from_active("B", str(tmp_path / "B"))

        store.write_values(other.id, {"sync/continuous": False, "sync/resync": 600})

        assert store.read_value(other.id, "sync/continuous") is False
        assert store.read_value(other.id, "sync/resync") == 600

    def test_an_absent_key_reads_as_none_and_stays_absent_once_removed(self, tmp_path):
        _s, store = _store_with_one_share(tmp_path)
        other = store.create_from_active("B", str(tmp_path / "B"))
        store.write_values(other.id, {"output/logfile": "/tmp/b.log"})

        store.remove_keys(other.id, ["output/logfile"])

        assert store.read_value(other.id, "output/logfile") is None
        assert "output/logfile" not in store.get(other.id).values

    def test_editing_another_share_leaves_the_flat_keys_untouched(self, tmp_path):
        s, store = _store_with_one_share(tmp_path)
        other = store.create_from_active("B", str(tmp_path / "B"))
        before = {key: s.value(key) for key in s.allKeys() if key != BOOK_KEY}

        store.write_values(other.id, {"sync/bucket": "photos"})

        assert {key: s.value(key) for key in s.allKeys() if key != BOOK_KEY} == before
        assert store.active().values["sync/bucket"] == "team"


class TestShareRecordSettings:
    def _record(self, tmp_path):
        from hsync_desktop.shares.record_settings import ShareRecordSettings

        s, store = _store_with_one_share(tmp_path)
        other = store.create_from_active("B", str(tmp_path / "B"))
        return s, store, other, ShareRecordSettings(store, other.id)

    def test_reads_convert_with_the_registry_type(self, tmp_path):
        _s, store, other, record = self._record(tmp_path)
        store.write_values(other.id, {"sync/resync": 900})

        assert record.value("sync/resync", 0, int) == 900
        assert record.value("output/logfile", "fallback", str) == "fallback"

    def test_contains_is_false_for_an_unset_key(self, tmp_path):
        _s, _store, _other, record = self._record(tmp_path)

        assert not record.contains("output/logfile")

    def test_writes_are_buffered_until_sync(self, tmp_path):
        _s, store, other, record = self._record(tmp_path)

        record.setValue("sync/resync", 1200)
        assert record.value("sync/resync", 0, int) == 1200
        assert store.read_value(other.id, "sync/resync") != 1200

        record.sync()
        assert store.read_value(other.id, "sync/resync") == 1200

    def test_a_key_outside_the_registry_raises(self, tmp_path):
        _s, _store, _other, record = self._record(tmp_path)

        with pytest.raises(KeyError):
            record.value("appearance/theme", "", str)

    def test_a_secret_lands_in_that_share_account_only(self, tmp_path):
        s, store, other, record = self._record(tmp_path)
        _store_api_key(s, store, "active-key")
        store.snapshot_active()
        key = "connection/api_key"

        crypto.store_secret(
            key, "other-key", settings=record, account=store.secret_account(key, other.id)
        )
        record.sync()

        fake = crypto._keyring
        assert fake.entries[("hsync-desktop", f"shares/{other.id}/{key}")] == "other-key"
        assert crypto.resolve_secret(str(s.value(key))) == "active-key"
        assert ("hsync-desktop", key) not in fake.entries
