# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Temporary-share model, invite codec, session lifecycle and engine args."""

from __future__ import annotations

import base64
import json
import os
import shutil
import stat
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from hsync_common.ids import mint_cid

from hsync_desktop.temporary_share.args import (
    build_launch_profile,
    build_temporary_share_args,
    temporary_rendezvous_trust,
)
from hsync_desktop.temporary_share.invite import (
    INVITE_PREFIX,
    InviteError,
    decode_invite,
    encode_invite,
)
from hsync_desktop.temporary_share.model import (
    TemporarySharePlan,
    TemporaryShareSession,
    participant_direction,
)
from hsync_desktop.temporary_share.session import (
    MARKER_VERSION,
    STATE_OWNER_FILENAME,
    UnsafeCleanup,
    cleanup_session,
    discover_orphans,
)

PASSWORD = "correct horse battery staple"
FINGERPRINT = "a" * 64
CREATOR = mint_cid()


def _session(plan: TemporarySharePlan, tmp_path: Path, **overrides) -> TemporaryShareSession:
    folder = tmp_path / "hsync_0123456789abcdef0123456789abcdef"
    state = tmp_path / ".hsync-desktop-share-deadbeef"
    values = {
        "session_id": "deadbeef",
        "plan": plan,
        "share_name": folder.name,
        "folder": folder,
        "state_dir": state,
        "marker_path": tmp_path / "marker.json",
        "creator_cid": CREATOR,
        "creator_fingerprint": FINGERPRINT,
        "created_at": 1.0,
    }
    values.update(overrides)
    return TemporaryShareSession(**values)


def _fake_standard_paths(location: str) -> SimpleNamespace:
    """A stand-in for Qt's ``QStandardPaths`` answering one Downloads location."""
    return SimpleNamespace(
        StandardLocation=SimpleNamespace(DownloadLocation=0),
        writableLocation=lambda *_args: location,
    )


def _host_plan(direction: str, password: str = PASSWORD) -> TemporarySharePlan:
    return TemporarySharePlan(role="host", direction=direction, password=password, code="12345")


class TestModel:
    def test_participant_direction_is_complementary(self):
        assert participant_direction("upload-only") == "download-only"
        assert participant_direction("download-only") == "upload-only"
        assert participant_direction("bidirectional") == "bidirectional"

    def test_unknown_direction_fails_closed(self):
        with pytest.raises(ValueError):
            participant_direction("sideways")

    def test_repr_hides_the_passphrase(self):
        plan = _host_plan("download-only")
        assert PASSWORD not in repr(plan)

    def test_a_plan_without_a_key_is_refused(self):
        with pytest.raises(ValueError):
            TemporarySharePlan(role="host", direction="download-only", password="")


class TestInvite:
    def test_round_trip_preserves_every_coordinate(self, tmp_path):
        session = _session(_host_plan("download-only"), tmp_path)
        text = encode_invite(session)
        assert text.startswith(INVITE_PREFIX)
        plan = decode_invite(text)
        assert plan.role == "joiner"
        assert plan.password == PASSWORD
        assert plan.direction == "download-only"
        assert plan.share_name == session.share_name
        assert plan.creator_cid == CREATOR
        assert plan.creator_fingerprint == FINGERPRINT
        assert plan.code == "12345"

    def test_tampered_body_is_rejected(self, tmp_path):
        session = _session(_host_plan("bidirectional"), tmp_path)
        text = encode_invite(session)
        body = text[len(INVITE_PREFIX) :]
        tampered = body[:-1] + ("A" if body[-1] != "A" else "B")
        with pytest.raises(InviteError):
            decode_invite(INVITE_PREFIX + tampered)

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "hsync-share:v1:",
            "hsync-share:v2:AAAA",
            "just some text",
        ],
    )
    def test_malformed_forms_are_rejected(self, text):
        with pytest.raises(InviteError):
            decode_invite(text)

    def test_non_canonical_base64_is_rejected(self, tmp_path):
        session = _session(_host_plan("upload-only"), tmp_path)
        text = encode_invite(session)
        # Adding padding is a semantically equal but non-canonical spelling.
        body = text[len(INVITE_PREFIX) :]
        with pytest.raises(InviteError):
            decode_invite(INVITE_PREFIX + body + "=")

    def _raw(self, payload: dict) -> str:
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return INVITE_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")

    def _payload(self) -> dict:
        return {
            "name": "hsync_" + "0123456789abcdef" * 2,
            "password": PASSWORD,
            "direction": "download-only",
            "creator_cid": CREATOR,
            "creator_fingerprint": FINGERPRINT,
        }

    def test_unknown_fields_are_rejected(self):
        payload = self._payload()
        payload["extra"] = "x"
        with pytest.raises(InviteError):
            decode_invite(self._raw(payload))

    def test_duplicate_json_keys_are_rejected(self):
        raw = (
            '{"name":"hsync_'
            + "0123456789abcdef" * 2
            + '","name":"hsync_x","password":"'
            + PASSWORD
            + '","direction":"download-only","creator_cid":"'
            + CREATOR
            + '","creator_fingerprint":"'
            + FINGERPRINT
            + '"}'
        ).encode()
        text = INVITE_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")
        with pytest.raises(InviteError):
            decode_invite(text)

    @pytest.mark.parametrize(
        ("field", "value", "reason"),
        [
            ("name", "not_a_share", "invalid_name"),
            ("direction", "sideways", "invalid_direction"),
            ("creator_cid", "bad", "invalid_creator_cid"),
            ("creator_fingerprint", "zz", "invalid_fingerprint"),
            ("password", "short", "invalid_password"),
            ("code", "abc", "invalid_code"),
        ],
    )
    def test_invalid_fields_are_rejected(self, field, value, reason):
        payload = self._payload()
        payload[field] = value
        with pytest.raises(InviteError) as exc:
            decode_invite(self._raw(payload))
        assert exc.value.reason == reason

    def test_an_empty_password_is_rejected(self):
        payload = self._payload()
        payload["password"] = ""
        with pytest.raises(InviteError) as exc:
            decode_invite(self._raw(payload))
        assert exc.value.reason == "invalid_password"

    def test_a_qr_matrix_is_available_for_the_invite(self, tmp_path):
        from hsync_desktop.temporary_share.invite import qr_available, qr_matrix

        session = _session(_host_plan("download-only"), tmp_path)
        text = encode_invite(session)
        assert qr_available() is True
        matrix = qr_matrix(text)
        assert matrix and len(matrix) == len(matrix[0])

    def test_the_invite_round_trips_the_session_key(self, tmp_path):
        session = _session(_host_plan("download-only"), tmp_path)
        plan = decode_invite(encode_invite(session))
        assert plan.password == PASSWORD
        assert plan.creator_cid == CREATOR
        assert plan.creator_fingerprint == FINGERPRINT


class TestSessionLifecycle:
    def _in_place(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        folder = home / "Shared Folder"
        folder.mkdir()
        cache = tmp_path / "cache"
        from hsync_desktop.temporary_share.session import create_session_in_place

        session = create_session_in_place(
            _host_plan("download-only"),
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
        )
        return session, home, cache, folder

    def test_in_place_keeps_the_user_folder(self, tmp_path):
        session, home, cache, folder = self._in_place(tmp_path)
        assert session.folder == folder.resolve()
        assert session.folder_owned is False
        if os.name != "nt":
            # POSIX modes only: Windows ignores mkdir(mode=...) and maps chmod to
            # read-only bits, so `_restrict_windows_acl` is what guards the roots.
            assert stat.S_IMODE(session.state_dir.stat().st_mode) == 0o700
            assert stat.S_IMODE(session.marker_path.stat().st_mode) == 0o600
        assert PASSWORD not in session.marker_path.read_text()
        assert (session.state_dir / STATE_OWNER_FILENAME).read_text(encoding="ascii")

        cleanup_session(session, home=home)
        assert folder.exists()
        assert not session.state_dir.exists()
        assert not session.marker_path.exists()

    def _receive(self, tmp_path, *entries: tuple[str, str]):
        """A receive session whose folder the app created, plus *entries* written into it."""
        home = tmp_path / "home"
        home.mkdir()
        cache = tmp_path / "cache"
        from hsync_desktop.temporary_share.session import create_receive_session

        folder = home / "Downloads" / "HSYNC 2026-12-12 10-00"
        session = create_receive_session(
            _host_plan("download-only"),
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
            create=True,
        )
        assert session.folder_created is True
        for name, content in entries:
            (folder / name).write_text(content, encoding="utf-8")
        return session, home, cache, folder

    def test_a_created_receive_folder_left_empty_is_removed(self, tmp_path):
        import uuid

        session, home, _cache, folder = self._receive(tmp_path, (".hsyncfolder", str(uuid.uuid4())))
        assert folder.is_dir()

        cleanup_session(session, home=home)

        # The engine writes its sentinel at session start: a share that received
        # nothing must not leave the folder behind.
        assert not folder.exists()
        assert not session.state_dir.exists()
        assert not session.marker_path.exists()

    def test_a_created_receive_folder_without_a_sentinel_is_removed(self, tmp_path):
        session, home, _cache, folder = self._receive(tmp_path)

        cleanup_session(session, home=home)

        assert not folder.exists()

    def test_a_created_receive_folder_with_both_root_sentinels_is_removed(self, tmp_path):
        import uuid

        session, home, _cache, folder = self._receive(
            tmp_path,
            (".hsyncfolder", str(uuid.uuid4())),
            (".hsynckeep", ""),
        )
        assert folder.is_dir()

        cleanup_session(session, home=home)

        assert not folder.exists()

    def test_a_created_receive_folder_with_a_non_empty_keep_sentinel_is_removed(self, tmp_path):
        session, home, _cache, folder = self._receive(tmp_path, (".hsynckeep", "\n"))

        cleanup_session(session, home=home)

        assert not folder.exists()

    def test_a_created_receive_folder_with_a_nested_empty_directory_is_kept(self, tmp_path):
        session, home, _cache, folder = self._receive(tmp_path)
        nested = folder / "empty" / ".hsynckeep"
        nested.parent.mkdir()
        nested.write_text("", encoding="utf-8")

        cleanup_session(session, home=home)

        assert nested.exists()

    def test_a_created_receive_folder_with_a_symlinked_keep_sentinel_is_kept(self, tmp_path):
        session, home, _cache, folder = self._receive(tmp_path)
        target = tmp_path / "elsewhere"
        target.write_text("x", encoding="utf-8")
        try:
            (folder / ".hsynckeep").symlink_to(target)
        except OSError:
            pytest.skip("symlinks not permitted here")

        cleanup_session(session, home=home)

        assert (folder / ".hsynckeep").is_symlink()
        assert target.read_text(encoding="utf-8") == "x"

    def test_a_created_receive_folder_with_a_file_is_kept(self, tmp_path):
        session, home, _cache, folder = self._receive(tmp_path, ("received.txt", "payload"))

        cleanup_session(session, home=home)

        assert (folder / "received.txt").read_text(encoding="utf-8") == "payload"

    def test_a_folder_the_user_picked_is_never_removed(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        folder = home / "Downloads" / "mine"
        folder.mkdir(parents=True)
        cache = tmp_path / "cache"
        from hsync_desktop.temporary_share.session import create_receive_session

        session = create_receive_session(
            _host_plan("download-only"),
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
        )
        assert session.folder_created is False

        cleanup_session(session, home=home)

        assert folder.is_dir()

    def test_a_created_receive_folder_with_a_foreign_sentinel_is_kept(self, tmp_path):
        session, home, _cache, folder = self._receive(
            tmp_path, (".hsyncfolder", "not-a-folder-identity")
        )

        cleanup_session(session, home=home)

        # Not an engine marker: leave it for inspection instead of guessing.
        assert (folder / ".hsyncfolder").read_text(encoding="utf-8") == "not-a-folder-identity"

    def test_a_created_folder_replaced_by_a_symlink_is_kept(self, tmp_path):
        session, home, _cache, folder = self._receive(tmp_path)
        target = tmp_path / "elsewhere"
        target.mkdir()
        folder.rmdir()
        os.symlink(target, folder)

        cleanup_session(session, home=home)

        assert folder.is_symlink()
        assert target.is_dir()

    def test_file_snapshot_copies_and_is_removed(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        cache = tmp_path / "cache"
        source = tmp_path / "original.txt"
        source.write_bytes(b"original")
        from hsync_desktop.temporary_share.session import create_file_session

        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            selection_mode="files",
            source_paths=(source,),
        )
        session = create_file_session(
            plan,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
        )
        assert session.folder_owned is True
        assert session.owned_root is not None
        # The shared files live directly in the app-owned snapshot root.
        assert session.folder == session.owned_root
        assert not (session.folder / "files").exists()
        assert (session.folder / "original.txt").read_bytes() == b"original"
        assert source.read_bytes() == b"original"
        cleanup_session(session, home=home)
        assert source.read_bytes() == b"original"
        assert not session.owned_root.exists()
        assert not session.state_dir.exists()

    def test_snapshot_flattens_duplicate_names(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        cache = tmp_path / "cache"
        left = tmp_path / "left" / "same.txt"
        right = tmp_path / "right" / "same.txt"
        left.parent.mkdir()
        right.parent.mkdir()
        left.write_bytes(b"left")
        right.write_bytes(b"right")
        from hsync_desktop.temporary_share.session import create_file_session

        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            selection_mode="files",
            source_paths=(left, right),
        )
        session = create_file_session(
            plan,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
        )
        assert (session.folder / "same.txt").read_bytes() == b"left"
        assert (session.folder / "same (2).txt").read_bytes() == b"right"

    def test_snapshot_rejects_symlinks(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        cache = tmp_path / "cache"
        real = tmp_path / "real.txt"
        real.write_bytes(b"data")
        link = tmp_path / "link.txt"
        os.symlink(real, link)
        from hsync_desktop.temporary_share.session import SessionError, create_file_session

        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            selection_mode="files",
            source_paths=(link,),
        )
        with pytest.raises(SessionError):
            create_file_session(
                plan,
                creator_cid=CREATOR,
                creator_fingerprint=FINGERPRINT,
                home=home,
                cache_root=cache,
            )
        assert not list((home / "HSYNC Sessions").glob("HSYNC *"))

    def test_cancelling_inside_a_file_leaves_no_snapshot(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        source = tmp_path / "big.bin"
        source.write_bytes(b"x" * 4096)
        from hsync_desktop.temporary_share.session import SessionError, create_file_session

        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            selection_mode="files",
            source_paths=(source,),
        )
        with pytest.raises(SessionError, match="cancelled"):
            create_file_session(
                plan,
                creator_cid=CREATOR,
                creator_fingerprint=FINGERPRINT,
                home=home,
                cache_root=tmp_path / "cache",
                should_cancel=lambda: True,
            )
        assert not list((home / "HSYNC Sessions").glob("HSYNC *"))

    def test_cleanup_refuses_a_replaced_state_root(self, tmp_path):
        session, home, cache, folder = self._in_place(tmp_path)
        shutil.rmtree(session.state_dir)
        session.state_dir.mkdir()
        with pytest.raises(UnsafeCleanup):
            cleanup_session(session, home=home)
        assert folder.exists()
        assert session.state_dir.exists()

    def test_cleanup_trusts_the_owner_token_not_the_inode(self, tmp_path):
        # A filesystem may hand the same (st_dev, st_ino) back to a directory
        # recreated at the same path, so the token is the ownership proof.
        session, home, cache, folder = self._in_place(tmp_path)
        (session.state_dir / STATE_OWNER_FILENAME).unlink()
        with pytest.raises(UnsafeCleanup):
            cleanup_session(session, home=home)
        assert folder.exists()
        assert session.state_dir.exists()

    def test_orphan_discovery_and_cleanup_keep_the_user_folder(self, tmp_path):
        session, home, cache, folder = self._in_place(tmp_path)
        from hsync_common.filelock import lock_path_for

        from hsync_desktop.temporary_share.session import (
            cleanup_orphan,
            update_marker_phase,
        )

        locks = session.state_dir / "locks"
        locks.mkdir()
        lock_path = lock_path_for(locks, str(session.folder))
        lock_path.write_text("")
        update_marker_phase(session, "stopped")
        orphan = discover_orphans(cache, home=home)[0]
        assert orphan.folder_owned is False
        assert orphan.deletable is True
        cleanup_orphan(orphan, home=home)
        assert folder.exists()
        assert not session.state_dir.exists()
        assert not session.marker_path.exists()

    def _orphan(self, tmp_path, *entries: tuple[str, str]):
        """A stopped session record for an app-created receive folder."""
        import uuid

        from hsync_common.filelock import lock_path_for

        from hsync_desktop.temporary_share.session import update_marker_phase

        session, home, cache, folder = self._receive(
            tmp_path,
            *entries or ((".hsyncfolder", str(uuid.uuid4())),),
        )
        locks = session.state_dir / "locks"
        locks.mkdir()
        lock_path_for(locks, str(session.folder)).write_text("", encoding="utf-8")
        update_marker_phase(session, "stopped")
        orphan = discover_orphans(cache, home=home)[0]
        assert orphan.deletable is True
        return orphan, home, session, folder

    def test_orphan_cleanup_removes_a_created_receive_folder_left_empty(self, tmp_path):
        from hsync_desktop.temporary_share.session import cleanup_orphan

        orphan, home, session, folder = self._orphan(tmp_path)
        assert orphan.folder_created is True

        cleanup_orphan(orphan, home=home)

        assert not folder.exists()
        assert not session.state_dir.exists()
        assert not session.marker_path.exists()

    def test_the_marker_keeps_the_reach_and_continue_restores_it(self, tmp_path):
        """A cross-network session must not be downgraded to mDNS by Continue."""
        from dataclasses import replace

        from hsync_common.filelock import lock_path_for

        from hsync_desktop.temporary_share.session import (
            adopt_recovered_session,
            create_receive_session,
            update_marker_phase,
        )

        home = tmp_path / "home"
        home.mkdir()
        cache = tmp_path / "cache"
        folder = home / "Downloads" / "HSYNC 2026-12-12 10-00"
        plan = replace(_host_plan("download-only"), endpoints=("rdv.example.net:9753",))
        session = create_receive_session(
            plan,
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
            create=True,
        )
        stored = json.loads(session.marker_path.read_text(encoding="utf-8"))
        assert stored["endpoints"] == ["rdv.example.net:9753"]

        locks = session.state_dir / "locks"
        locks.mkdir()
        lock_path_for(locks, str(session.folder)).write_text("", encoding="utf-8")
        update_marker_phase(session, "stopped")
        orphan = discover_orphans(cache, home=home)[0]
        assert orphan.endpoints == ("rdv.example.net:9753",)

        continued = adopt_recovered_session(orphan, cache_root=cache)

        assert continued.plan.endpoints == ("rdv.example.net:9753",)

    def test_an_absent_or_invalid_marker_reach_reads_as_local(self, tmp_path):
        from dataclasses import replace

        from hsync_common.filelock import lock_path_for

        from hsync_desktop.temporary_share.session import (
            create_receive_session,
            update_marker_phase,
        )

        home = tmp_path / "home"
        home.mkdir()
        cache = tmp_path / "cache"
        folder = home / "Downloads" / "HSYNC 2026-12-12 10-00"
        session = create_receive_session(
            replace(_host_plan("download-only"), endpoints=("rdv.example.net",)),
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
            create=True,
        )
        locks = session.state_dir / "locks"
        locks.mkdir()
        lock_path_for(locks, str(session.folder)).write_text("", encoding="utf-8")
        update_marker_phase(session, "stopped")

        for broken in (None, ["not a host at all"], [], ["ok.example.net"] * 5):
            record = json.loads(session.marker_path.read_text(encoding="utf-8"))
            if broken is None:
                record.pop("endpoints", None)
            else:
                record["endpoints"] = broken
            session.marker_path.write_text(json.dumps(record), encoding="utf-8")
            orphan = discover_orphans(cache, home=home)[0]
            assert orphan.endpoints == (), broken

    def test_orphan_cleanup_keeps_a_created_receive_folder_with_files(self, tmp_path):
        from hsync_desktop.temporary_share.session import cleanup_orphan

        orphan, home, session, folder = self._orphan(tmp_path, ("kept.txt", "payload"))

        cleanup_orphan(orphan, home=home)

        assert (folder / "kept.txt").read_text(encoding="utf-8") == "payload"
        assert not session.state_dir.exists()

    def test_snapshot_orphan_cleanup_removes_the_owned_root(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        cache = tmp_path / "cache"
        source = tmp_path / "source.txt"
        source.write_bytes(b"data")
        from hsync_common.filelock import lock_path_for

        from hsync_desktop.temporary_share.session import (
            cleanup_orphan,
            create_file_session,
            update_marker_phase,
        )

        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            selection_mode="files",
            source_paths=(source,),
        )
        session = create_file_session(
            plan,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
        )
        locks = session.state_dir / "locks"
        locks.mkdir(exist_ok=True)
        lock_path_for(locks, str(session.folder)).write_text("")
        update_marker_phase(session, "stopped")
        orphan = discover_orphans(cache, home=home)[0]
        assert orphan.folder_owned is True
        cleanup_orphan(orphan, home=home)
        assert not session.owned_root.exists()
        assert source.read_bytes() == b"data"

    def test_a_recovered_files_host_measures_the_snapshot(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        cache = tmp_path / "cache"
        source = tmp_path / "source.txt"
        source.write_bytes(b"0123456789")
        from hsync_common.filelock import lock_path_for

        from hsync_desktop.temporary_share.session import (
            adopt_recovered_session,
            create_file_session,
            update_marker_phase,
        )

        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            selection_mode="files",
            source_paths=(source,),
        )
        session = create_file_session(
            plan,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
        )
        locks = session.state_dir / "locks"
        locks.mkdir(exist_ok=True)
        lock_path_for(locks, str(session.folder)).write_text("")
        update_marker_phase(session, "stopped")
        orphan = discover_orphans(cache, home=home)[0]

        continued = adopt_recovered_session(orphan, cache_root=cache)

        assert continued.plan.required_bytes == 10

    def test_a_joiner_keeps_the_invite_size_on_its_session(self, tmp_path):
        from hsync_desktop.temporary_share.session import create_receive_session

        folder = tmp_path / "received"
        folder.mkdir()
        plan = TemporarySharePlan(
            role="joiner",
            direction="upload-only",
            password=PASSWORD,
            receive_folder=folder,
            required_bytes=12345,
        )

        session = create_receive_session(
            plan,
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=tmp_path,
            cache_root=tmp_path / "cache",
        )

        assert session.plan.required_bytes == 12345

    def test_default_receive_folder_naming_and_collision(self, tmp_path):
        from hsync_desktop.temporary_share.session import suggested_receive_folder

        parent = tmp_path / "Downloads"
        parent.mkdir()
        first = suggested_receive_folder(parent=parent)
        assert first.name.startswith("HSYNC ")
        first.mkdir()
        second = suggested_receive_folder(parent=parent)
        assert second != first

    def test_the_receive_folder_sits_in_the_system_downloads_folder(self):
        """The parent is the desktop's own folder, localized (e.g. ~/Scaricati).

        Qt resolves the XDG user dirs, so a hardcoded ``~/Downloads`` would put
        the folder somewhere the user does not recognise.
        """
        from PySide6.QtCore import QStandardPaths

        from hsync_desktop.temporary_share.session import (
            default_downloads_dir,
            suggested_receive_folder,
        )

        platform = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        if not platform:
            pytest.skip("Qt reports no Downloads location on this host")
        assert default_downloads_dir() == Path(platform)
        suggested = suggested_receive_folder()
        assert suggested.parent == Path(platform)
        assert suggested.name.startswith("HSYNC ")

    def test_the_downloads_folder_follows_a_localized_user_dir(self, monkeypatch):
        """A non-English XDG download directory is used verbatim."""
        import PySide6.QtCore as qtcore

        from hsync_desktop.temporary_share import session as session_module

        localized = Path("/home/tester/Scaricati")
        monkeypatch.setattr(qtcore, "QStandardPaths", _fake_standard_paths(str(localized)))

        assert session_module.default_downloads_dir() == localized
        assert session_module.suggested_receive_folder().parent == localized

    def test_the_downloads_folder_falls_back_to_the_home_folder(self, monkeypatch):
        """Only a Qt install that cannot answer at all falls back to ~/Downloads."""
        import PySide6.QtCore as qtcore

        from hsync_desktop.temporary_share import session as session_module

        monkeypatch.setattr(qtcore, "QStandardPaths", _fake_standard_paths(""))

        assert session_module.default_downloads_dir() == Path.home() / "Downloads"


class TestEngineArgs:
    @pytest.mark.parametrize(
        ("name", "expected"), [("-Studio", ["--device-name=-Studio"]), (None, [])]
    )
    def test_the_device_name_is_passed_to_the_isolated_run(self, tmp_path, name, expected):
        args = build_temporary_share_args(_session(_host_plan("upload-only"), tmp_path), name)
        assert [arg for arg in args if arg.startswith("--device-name")] == expected

    @pytest.mark.parametrize(
        ("creator_direction", "host_direction"),
        [
            ("upload-only", "upload-only"),
            ("download-only", "download-only"),
            ("bidirectional", "bidirectional"),
        ],
    )
    def test_host_args_follow_the_direction(self, tmp_path, creator_direction, host_direction):
        session = _session(_host_plan(creator_direction), tmp_path)
        args = build_temporary_share_args(session, None)
        assert "--temporary-host" in args
        assert args[args.index("--sync-direction") + 1] == host_direction
        assert "--temporary-creator-cid" not in args
        assert not any(arg.startswith("--allow-unauthenticated") for arg in args)
        for flag in ("--no-delta", "--no-serve-peer-blocks", "--no-fetch-from-peers"):
            assert flag in args

    @pytest.mark.parametrize(
        ("creator_direction", "participant_engine"),
        [
            ("upload-only", "download-only"),
            ("download-only", "upload-only"),
            ("bidirectional", "bidirectional"),
        ],
    )
    def test_joiner_args_map_the_direction(self, tmp_path, creator_direction, participant_engine):
        plan = TemporarySharePlan(
            role="joiner",
            direction=creator_direction,
            password=PASSWORD,
            share_name="hsync_" + "0123456789abcdef" * 2,
        )
        session = _session(plan, tmp_path)
        args = build_temporary_share_args(session, None)
        assert "--temporary-host" not in args
        assert args[args.index("--temporary-creator-cid") + 1] == CREATOR
        assert "--never-master" in args
        assert args[args.index("--p2p-trust") + 1] == "strict"
        assert args[args.index("--sync-direction") + 1] == participant_engine
        assert not any(arg.startswith("--allow-unauthenticated") for arg in args)

    @pytest.mark.parametrize("direction", ["upload-only", "download-only", "bidirectional"])
    def test_every_mode_keeps_deletions(self, tmp_path, direction):
        session = _session(_host_plan(direction), tmp_path)
        args = build_temporary_share_args(session, None)
        assert "--allow-deletions" not in args
        assert args[args.index("--deletion-policy") + 1] == "keep"

    def test_rendezvous_adds_the_discovery_flags(self, tmp_path):
        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            endpoints=("rdv.example.net", "rdv2.example.net:8443"),
        )
        args = build_temporary_share_args(_session(plan, tmp_path), None)
        assert "--temporary-rendezvous" in args
        servers = [args[i + 1] for i, arg in enumerate(args) if arg == "--rendezvous-server"]
        assert servers == ["rdv.example.net", "rdv2.example.net:8443"]
        assert args[args.index("--rendezvous-server-trust") + 1] == "auto"

    def test_mdns_only_args_carry_no_rendezvous(self, tmp_path):
        args = build_temporary_share_args(_session(_host_plan("upload-only"), tmp_path), None)
        assert "--temporary-rendezvous" not in args
        assert "--rendezvous-server" not in args
        assert "--rendezvous-server-trust" not in args

    def test_an_interactive_policy_becomes_auto(self):
        assert temporary_rendezvous_trust("ask") == "auto"
        assert temporary_rendezvous_trust("strict") == "strict"
        assert temporary_rendezvous_trust(None) == "auto"

    def test_the_session_key_is_never_in_argv(self, tmp_path):
        session = _session(_host_plan("download-only"), tmp_path)
        assert PASSWORD not in " ".join(build_temporary_share_args(session, None))

    def test_profile_isolates_state_and_carries_the_key(self, tmp_path):
        session = _session(_host_plan("download-only"), tmp_path)
        profile = build_launch_profile(session)
        assert profile.env["HSYNC_STATE_DIR"] == str(session.state_dir)
        assert profile.env["HSYNC_LOCKS_DIR"] == str(session.state_dir / "locks")
        assert profile.p2p_passphrase == PASSWORD
        assert PASSWORD not in repr(profile)


class TestMarkerPhases:
    def _session(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        folder = home / "Shared"
        folder.mkdir()
        cache = tmp_path / "cache"
        from hsync_desktop.temporary_share.session import create_session_in_place

        return (
            create_session_in_place(
                _host_plan("download-only"),
                folder,
                creator_cid=CREATOR,
                creator_fingerprint=FINGERPRINT,
                home=home,
                cache_root=cache,
            ),
            home,
            cache,
        )

    def test_marker_lives_in_the_temporary_shares_subdirectory(self, tmp_path):
        session, home, cache = self._session(tmp_path)
        assert session.marker_path.parent == cache / "temporary-shares"
        record = json.loads(session.marker_path.read_text())
        assert record["version"] == MARKER_VERSION
        assert record["folder_owned"] is False
        assert record["launch_phase"] == "allocated"

    def test_an_unverified_record_is_not_deletable(self, tmp_path):
        session, home, cache = self._session(tmp_path)
        from hsync_desktop.temporary_share.session import update_marker_phase

        update_marker_phase(session, "client_started")
        orphan = discover_orphans(cache, home=home)[0]
        assert orphan.deletable is False


class TestRecoveryContinue:
    def _orphan(self, tmp_path, password=PASSWORD):
        home = tmp_path / "home"
        home.mkdir()
        folder = home / "Shared"
        folder.mkdir()
        cache = tmp_path / "cache"
        from hsync_common.filelock import lock_path_for

        from hsync_desktop.temporary_share.session import (
            create_session_in_place,
            update_marker_phase,
        )

        session = create_session_in_place(
            _host_plan("download-only", password=password),
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
        )
        locks = session.state_dir / "locks"
        locks.mkdir()
        lock_path_for(locks, str(session.folder)).write_text("")
        update_marker_phase(session, "client_started")
        orphan = discover_orphans(cache, home=home)[0]
        return session, orphan, home, cache

    def test_a_crashed_host_is_continuable_with_a_new_key(self, tmp_path):
        from hsync_desktop.temporary_share.session import adopt_recovered_session

        session, orphan, home, cache = self._orphan(tmp_path)
        assert orphan.continuable is True
        continued = adopt_recovered_session(orphan, cache_root=cache)
        assert continued.folder == session.folder
        assert continued.plan.role == "host"
        assert continued.plan.direction == "download-only"
        assert continued.plan.password and continued.plan.password != PASSWORD
        assert not session.marker_path.exists()
        assert continued.marker_path.exists()

    def test_the_marker_carries_no_open_flag(self, tmp_path):
        session, _orphan, _home, _cache = self._orphan(tmp_path)
        import json

        record = json.loads(session.marker_path.read_text())
        assert "open" not in record


class TestAutoEndMarker:
    def test_marker_and_recovery_keep_the_local_auto_end_option(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        folder = home / "shared"
        folder.mkdir()
        cache = tmp_path / "cache"
        from hsync_common.filelock import lock_path_for

        from hsync_desktop.temporary_share.session import (
            adopt_recovered_session,
            create_session_in_place,
            update_marker_phase,
        )

        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            auto_end_after_sync=True,
        )

        session = create_session_in_place(
            plan,
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
        )
        record = json.loads(session.marker_path.read_text())
        assert record["auto_end_after_sync"] is True
        locks = session.state_dir / "locks"
        locks.mkdir()
        lock_path_for(locks, str(session.folder)).write_text("")
        update_marker_phase(session, "client_started")
        orphan = discover_orphans(cache, home=home)[0]
        assert orphan.auto_end_after_sync is True
        continued = adopt_recovered_session(orphan, cache_root=cache)
        assert continued.plan.auto_end_after_sync is True


class TestShareSize:
    def _plan(self, tmp_path, direction="upload-only", files=None):
        sources = files or ()
        return TemporarySharePlan(
            role="host",
            direction=direction,
            password=PASSWORD,
            selection_mode="files" if sources else "folder",
            source_paths=sources,
            receive_folder=None if sources else tmp_path,
        )

    def test_files_mode_sums_the_selected_files(self, tmp_path):
        from hsync_desktop.temporary_share.session import measure_share_bytes

        one = tmp_path / "a.bin"
        two = tmp_path / "b.bin"
        one.write_bytes(b"x" * 10)
        two.write_bytes(b"y" * 5)

        assert measure_share_bytes(self._plan(tmp_path, files=(one, two))) == 15

    def test_folder_mode_skips_the_sentinel_and_symlinks(self, tmp_path):
        from hsync_desktop.temporary_share.session import measure_share_bytes

        folder = tmp_path / "shared"
        (folder / "sub").mkdir(parents=True)
        (folder / "a.bin").write_bytes(b"x" * 10)
        (folder / "sub" / "b.bin").write_bytes(b"y" * 7)
        (folder / ".hsyncfolder").write_bytes(b"z" * 100)
        (folder / "link").symlink_to(folder / "a.bin")

        assert measure_share_bytes(self._plan(folder)) == 17

    def test_a_download_only_host_and_joiners_are_never_measured(self, tmp_path):
        from hsync_desktop.temporary_share.session import measure_share_bytes

        folder = tmp_path / "shared"
        folder.mkdir()
        (folder / "a.bin").write_bytes(b"x" * 10)

        assert measure_share_bytes(self._plan(folder, direction="download-only")) is None
        joiner = TemporarySharePlan(
            role="joiner", direction="upload-only", password=PASSWORD, receive_folder=folder
        )
        assert measure_share_bytes(joiner) is None

    def test_a_scan_over_budget_returns_none(self, tmp_path, monkeypatch):
        from hsync_desktop.temporary_share import session as session_mod

        folder = tmp_path / "shared"
        folder.mkdir()
        (folder / "a.bin").write_bytes(b"x" * 10)
        # First call sets the deadline; the next check is already past it.
        ticks = iter([0.0, 100.0])
        monkeypatch.setattr(session_mod.time, "monotonic", lambda: next(ticks))

        assert session_mod.measure_share_bytes(self._plan(folder), budget_s=1.0) is None

    def test_a_host_session_carries_the_measurement(self, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        folder = home / "shared"
        folder.mkdir()
        (folder / "a.bin").write_bytes(b"x" * 12)

        from hsync_desktop.temporary_share.session import create_session_in_place

        session = create_session_in_place(
            self._plan(folder),
            folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=tmp_path / "cache",
        )

        assert session.plan.required_bytes == 12

    def test_an_unreadable_tree_returns_no_size(self, tmp_path, monkeypatch):
        from hsync_desktop.temporary_share import session as session_mod

        folder = tmp_path / "shared"
        folder.mkdir()
        (folder / "a.bin").write_bytes(b"x" * 10)

        def _denied(_path):
            raise OSError("denied")

        monkeypatch.setattr(session_mod.os, "scandir", _denied)

        assert session_mod.measure_share_bytes(self._plan(folder)) is None


class TestInviteEndpoints:
    def _session(self, tmp_path, endpoints):
        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            endpoints=endpoints,
        )
        return _session(plan, tmp_path)

    def test_endpoints_round_trip(self, tmp_path):
        plan = decode_invite(
            encode_invite(self._session(tmp_path, ("rdv.example.net", "rdv2.example.net:8443")))
        )
        assert plan.endpoints == ("rdv.example.net", "rdv2.example.net:8443")

    def test_absent_endpoints_mean_mdns_only(self, tmp_path):
        plan = decode_invite(encode_invite(self._session(tmp_path, ())))
        assert plan.endpoints == ()

    @pytest.mark.parametrize(
        "value",
        [
            [],
            "rdv.example.net",
            ["a b"],
            ["https://rdv.example.net"],
            [f"rdv{i}.example.net" for i in range(9)],
            [1, 2],
        ],
    )
    def test_a_malformed_list_is_rejected(self, tmp_path, value):
        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
        )
        invite = encode_invite(_session(plan, tmp_path))
        body = invite[len(INVITE_PREFIX) :]
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        data = json.loads(raw)
        data["endpoints"] = value
        payload = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        tampered = INVITE_PREFIX + base64.urlsafe_b64encode(payload).decode().rstrip("=")
        with pytest.raises(InviteError) as exc:
            decode_invite(tampered)
        assert exc.value.reason == "invalid_endpoints"


class TestInviteBytes:
    def _session(self, tmp_path, required):
        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            required_bytes=required,
        )
        return _session(plan, tmp_path)

    def test_the_size_round_trips(self, tmp_path):
        plan = decode_invite(encode_invite(self._session(tmp_path, 4096)))
        assert plan.required_bytes == 4096

    def test_an_absent_size_is_none(self, tmp_path):
        plan = decode_invite(encode_invite(self._session(tmp_path, None)))
        assert plan.required_bytes is None

    @pytest.mark.parametrize("value", [-1, 1.5, True, "12", 1 << 51])
    def test_a_malformed_size_is_rejected(self, tmp_path, value):
        payload = self._payload(encode_invite(self._session(tmp_path, 1)), bytes=value)
        with pytest.raises(InviteError) as exc:
            decode_invite(self._raw(payload))
        assert exc.value.reason == "invalid_bytes"

    def _payload(self, invite, **extra):
        body = invite[len(INVITE_PREFIX) :]
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        data = json.loads(raw)
        data.update(extra)
        return data

    def _raw(self, data):
        raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        return INVITE_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")


class TestSessionFolderContent:
    """Root sentinels are internal; nested sentinels are content."""

    def test_root_sentinels_are_not_user_content(self, tmp_path):
        from hsync_desktop.temporary_share.session import has_user_content

        folder = tmp_path / "HSYNC 2026-12-15 10-00"
        folder.mkdir()
        (folder / ".hsyncfolder").write_text(str(uuid.uuid4()), encoding="utf-8")
        (folder / ".hsynckeep").write_text("", encoding="utf-8")

        assert has_user_content(folder) is False

    def test_a_nested_empty_directory_is_user_content(self, tmp_path):
        from hsync_desktop.temporary_share.session import has_user_content

        folder = tmp_path / "HSYNC 2026-12-15 10-00"
        (folder / "empty").mkdir(parents=True)
        (folder / "empty" / ".hsynckeep").write_text("", encoding="utf-8")

        assert has_user_content(folder) is True

    def test_a_malformed_folder_sentinel_is_user_content(self, tmp_path):
        from hsync_desktop.temporary_share.session import has_user_content

        folder = tmp_path / "HSYNC 2026-12-15 10-00"
        folder.mkdir()
        (folder / ".hsyncfolder").write_text("not-a-folder-id", encoding="utf-8")

        assert has_user_content(folder) is True


class TestEmptySessionSweep:
    """Abandoned ``HSYNC <date time>`` placeholders are removed at startup."""

    def _sessions_root(self, tmp_path):
        home = tmp_path / "home"
        (home / "HSYNC Sessions").mkdir(parents=True)
        return home, home / "HSYNC Sessions"

    def test_an_empty_session_folder_is_removed(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        _home, root = self._sessions_root(tmp_path)
        empty = root / "HSYNC 2026-12-15 10-00"
        empty.mkdir()

        assert sweep_empty_session_folders(home=_home) == 1
        assert not empty.exists()

    def test_a_folder_with_a_file_is_kept(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, root = self._sessions_root(tmp_path)
        kept = root / "HSYNC 2026-12-15 10-00"
        kept.mkdir()
        (kept / "note.txt").write_text("hello")

        assert sweep_empty_session_folders(home=home) == 0
        assert kept.exists()

    def test_a_sentinel_only_session_folder_is_removed(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, root = self._sessions_root(tmp_path)
        folder = root / "HSYNC 2026-12-15 10-00"
        folder.mkdir()
        (folder / ".hsyncfolder").write_text(str(uuid.uuid4()), encoding="utf-8")
        (folder / ".hsynckeep").write_text("", encoding="utf-8")

        assert sweep_empty_session_folders(home=home) == 1
        assert not folder.exists()

    def test_a_nested_empty_directory_keeps_its_session_folder(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, root = self._sessions_root(tmp_path)
        folder = root / "HSYNC 2026-12-15 10-00"
        (folder / "empty").mkdir(parents=True)
        (folder / "empty" / ".hsynckeep").write_text("", encoding="utf-8")

        assert sweep_empty_session_folders(home=home) == 0
        assert folder.is_dir()

    def test_a_stray_empty_directory_is_removed_too(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, root = self._sessions_root(tmp_path)
        stray = root / "empty-elsewhere"
        stray.mkdir()

        assert sweep_empty_session_folders(home=home) == 1
        assert not stray.exists()

    @pytest.mark.skipif(not hasattr(os, "symlink"), reason="symlinks unavailable")
    def test_a_symlink_is_never_followed(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, root = self._sessions_root(tmp_path)
        target = tmp_path / "elsewhere"
        target.mkdir()
        link = root / "HSYNC 2026-12-15 10-00"
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            pytest.skip("symlinks not permitted here")

        assert sweep_empty_session_folders(home=home) == 0
        assert link.is_symlink() and target.exists()

    def test_an_empty_generated_downloads_folder_is_removed(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, _root = self._sessions_root(tmp_path)
        downloads = tmp_path / "Downloads"
        downloads.mkdir()
        empty = downloads / "HSYNC 2026-12-15 10-00"
        empty.mkdir()

        assert sweep_empty_session_folders(home=home, downloads=downloads) == 1
        assert not empty.exists()

    def test_a_downloads_folder_with_a_file_is_kept(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, _root = self._sessions_root(tmp_path)
        downloads = tmp_path / "Downloads"
        downloads.mkdir()
        kept = downloads / "HSYNC 2026-12-15 10-00"
        kept.mkdir()
        (kept / "note.txt").write_text("hello")

        assert sweep_empty_session_folders(home=home, downloads=downloads) == 0
        assert kept.exists()

    def test_a_downloads_folder_with_a_user_name_is_kept(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, _root = self._sessions_root(tmp_path)
        downloads = tmp_path / "Downloads"
        downloads.mkdir()
        kept = downloads / "HSYNC notes"
        kept.mkdir()

        assert sweep_empty_session_folders(home=home, downloads=downloads) == 0
        assert kept.exists()

    def test_a_generated_downloads_folder_with_root_sentinels_is_removed(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, _root = self._sessions_root(tmp_path)
        downloads = tmp_path / "Downloads"
        downloads.mkdir()
        folder = downloads / "HSYNC 2026-12-15 10-00"
        folder.mkdir()
        (folder / ".hsyncfolder").write_text(str(uuid.uuid4()), encoding="utf-8")
        (folder / ".hsynckeep").write_text("", encoding="utf-8")

        assert sweep_empty_session_folders(home=home, downloads=downloads) == 1
        assert not folder.exists()

    def test_a_generated_downloads_folder_with_a_nested_empty_directory_is_kept(self, tmp_path):
        from hsync_desktop.temporary_share.session import sweep_empty_session_folders

        home, _root = self._sessions_root(tmp_path)
        downloads = tmp_path / "Downloads"
        downloads.mkdir()
        folder = downloads / "HSYNC 2026-12-15 10-00"
        (folder / "empty").mkdir(parents=True)
        (folder / "empty" / ".hsynckeep").write_text("", encoding="utf-8")

        assert sweep_empty_session_folders(home=home, downloads=downloads) == 0
        assert folder.is_dir()

    def test_a_generated_downloads_folder_with_a_live_marker_is_kept(self, tmp_path):
        from hsync_desktop.temporary_share.session import (
            create_receive_session,
            sweep_empty_session_folders,
        )

        home, _root = self._sessions_root(tmp_path)
        downloads = tmp_path / "Downloads"
        downloads.mkdir()
        receive = downloads / "HSYNC 2026-12-15 10-00"
        session = create_receive_session(
            TemporarySharePlan(role="host", direction="download-only", password=PASSWORD),
            receive,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=tmp_path / "cache",
            create=True,
        )
        assert session.folder_created is True

        assert (
            sweep_empty_session_folders(
                home=home, downloads=downloads, cache_root=tmp_path / "cache"
            )
            == 0
        )
        assert receive.is_dir()

    def test_a_folder_a_live_marker_claims_is_kept(self, tmp_path):
        from hsync_desktop.temporary_share.session import (
            create_receive_session,
            sweep_empty_session_folders,
        )

        home, _root = self._sessions_root(tmp_path)
        cache = tmp_path / "cache"
        # A receive target outside the app-managed tree: the user picks any folder.
        receive = tmp_path / "Downloads" / "HSYNC 2026-12-15 10-00"
        session = create_receive_session(
            TemporarySharePlan(role="host", direction="download-only", password=PASSWORD),
            receive,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=cache,
            create=True,
        )
        assert session.folder_created is True

        assert sweep_empty_session_folders(home=home) == 0
        assert receive.is_dir()

    def test_the_startup_sweep_runs_and_its_thread_ends(self, tmp_path, monkeypatch, qtbot):
        # Regression: the worker was referenced only by a local, so it was
        # collected before running; its thread never quit and destroying it at
        # exit aborted the app ("QThread: Destroyed while thread is still running").
        from PySide6.QtCore import QObject

        from hsync_desktop.engine import async_probe
        from hsync_desktop.temporary_share import session

        assert not async_probe._PENDING
        home, root = self._sessions_root(tmp_path)
        folder = root / "HSYNC 2026-12-15 10-00"
        folder.mkdir()
        # ``Path.home()`` reads HOME on POSIX and USERPROFILE on Windows.
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        monkeypatch.setattr(session, "default_downloads_dir", lambda: None)
        owner = QObject()

        session.start_folder_sweep(owner)

        qtbot.waitUntil(lambda: not folder.exists() and not async_probe._PENDING, timeout=5000)


class TestWindowsAcl:
    """The ACL step on Windows: no console window, readable errors, exact account."""

    @staticmethod
    def _run(monkeypatch, *, returncode=0, stderr=b""):
        import subprocess

        from hsync_desktop.temporary_share import session

        calls: list[tuple[list[str], dict]] = []

        def fake_run(args, **kwargs):
            calls.append((args, kwargs))
            return subprocess.CompletedProcess(args, returncode, b"", stderr)

        monkeypatch.setattr(session.os, "name", "nt")
        monkeypatch.setattr(subprocess, "run", fake_run)
        monkeypatch.setattr(
            "hsync_desktop.subprocess_utils.no_console_kwargs",
            lambda: {"creationflags": 0x08000000},
        )
        monkeypatch.setenv("USERDOMAIN", "THINKCENTRE")
        monkeypatch.setattr("getpass.getuser", lambda: "albert")
        return session, calls

    def test_icacls_runs_without_a_console_for_the_qualified_account(self, monkeypatch, tmp_path):
        session, calls = self._run(monkeypatch)

        session._restrict_windows_acl(tmp_path)

        args, kwargs = calls[0]
        assert args[0] == "icacls"
        assert "THINKCENTRE\\albert:(OI)(CI)F" in args
        assert kwargs["creationflags"] == 0x08000000
        assert "text" not in kwargs

    def test_a_localized_failure_is_an_oserror(self, monkeypatch, tmp_path):
        # cp850 bytes (Italian "è", "ì"): undecodable as ANSI with strict errors.
        session, _calls = self._run(
            monkeypatch, returncode=1332, stderr=b"Non \x8a stato \x8d\x81\x90"
        )

        with pytest.raises(OSError, match="could not restrict the temporary-share ACL"):
            session._restrict_windows_acl(tmp_path)


def test_a_lock_the_filesystem_cannot_probe_counts_as_held(tmp_path, monkeypatch):
    """Recovery must not remove a session it cannot prove to be over."""
    from hsync_common import filelock

    from hsync_desktop.temporary_share.session import _lock_is_free

    folder = tmp_path / "share"
    locks = tmp_path / "locks"
    locks.mkdir()
    filelock.lock_path_for(locks, str(folder)).write_text("", encoding="utf-8")
    assert _lock_is_free(tmp_path, folder) is True

    def refuse(_fd):
        raise OSError("No locks available")

    monkeypatch.setattr(filelock, "try_lock", refuse)
    assert _lock_is_free(tmp_path, folder) is False
