# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The share check: a server-mode share is confirmed under its own row.

Renaming a share keeps the bucket (``ShareStore.rename``), so only an edit of a
connection field reaches the check. A 404 is ambiguous on the server side
(missing or no membership), so it is reported in place with an explicit
*create the share* action: the name is stored either way, because a change that
was made must not be dropped for a server that is down.
"""

from __future__ import annotations

import pytest

import hsync_desktop.settings.share_editor as settings_dialog
from hsync_desktop.engine import ProbeOutcome, ShareTrust
from hsync_desktop.i18n import tr
from hsync_desktop.probe_messages import probe_reason_text


@pytest.fixture
def server_dialog(dialog, monkeypatch):
    """A dialog in server mode pointed at a host with a key.

    ``_start_share_check`` is stubbed: no test may start the off-thread request
    (a real ``QThread`` outliving the dialog aborts the process), and the job
    itself is exercised directly. ``dialog.start_calls`` records the attempts.
    """
    started: list = []
    # Stub before touching the fields: a commit during the setup would start the
    # real check (the stored share name is non-empty), i.e. a network call from a
    # thread that outlives the dialog.
    monkeypatch.setattr(dialog, "_start_share_check", lambda: started.append(True))
    dialog.start_calls = started
    dialog.mode_server.setChecked(True)
    dialog.server_url.setText("https://host")
    dialog.api_key.setText("key")
    dialog.http_timeout.setValue(5)
    # The connection this dialog "opened with": a later commit compares to it.
    dialog._connection_loaded = dialog._connection_signature()
    started.clear()  # the setup's own commits are not the test's checks
    return dialog


class TestWhenTheCheckRuns:
    """The check confirms a connection the user is changing, nothing else.

    Storing a preference must not touch the network: a share whose server is
    unreachable used to block every save.
    """

    def test_an_unedited_connection_is_not_checked(self, server_dialog):
        server_dialog._connection_loaded = server_dialog._connection_signature()

        server_dialog._commit_connection()

        assert server_dialog.start_calls == []
        assert server_dialog._share_row.isHidden()

    def test_an_edited_bucket_is_checked(self, server_dialog):
        server_dialog._connection_loaded = server_dialog._connection_signature()
        server_dialog.bucket.setText("other")

        server_dialog._commit_connection()

        assert server_dialog.start_calls == [True]

    def test_an_edited_key_is_checked(self, server_dialog):
        server_dialog._connection_loaded = server_dialog._connection_signature()
        server_dialog.api_key.setText("rotated")

        server_dialog._commit_connection()

        assert server_dialog.start_calls == [True]

    def test_p2p_mode_never_checks(self, server_dialog):
        server_dialog.mode_direct.setChecked(True)

        assert server_dialog._share_check_job() is None

    def test_a_missing_key_skips_the_check(self, server_dialog):
        server_dialog.api_key.setText("")

        assert server_dialog._share_check_job() is None

    def test_an_unset_server_skips_the_check(self, server_dialog):
        server_dialog.server_url.setText("")

        assert server_dialog._share_check_job() is None

    def test_the_job_follows_the_edited_name(self, server_dialog, monkeypatch):
        seen: dict[str, object] = {}

        def fake_check(base_url, bucket, api_key, *, trust, timeout):
            seen.update(base=base_url, bucket=bucket, key=api_key)
            return ProbeOutcome(True, 200)

        monkeypatch.setattr(settings_dialog, "check_share_access", fake_check)
        server_dialog.bucket.setText("new")

        job = server_dialog._share_check_job()

        assert job is not None
        assert job() == ProbeOutcome(True, 200)
        assert seen == {"base": "https://host", "bucket": "new", "key": "key"}


class TestOutcome:
    """Every answer is rendered under the share name; the value is already stored."""

    def test_a_confirmed_share_clears_the_row(self, server_dialog):
        server_dialog._on_share_check_done(ProbeOutcome(True, 200))

        assert server_dialog._share_row.isHidden()
        assert server_dialog._lbl_share_error.text() == ""

    def test_a_first_sighting_reports_the_pinned_fingerprint(self, server_dialog):
        server_dialog._on_share_check_done(
            ProbeOutcome(True, 200, fingerprint="AB:CD", pinned=True)
        )

        assert not server_dialog._share_row.isHidden()
        assert "AB:CD" in server_dialog._lbl_share_hint.text()

    def test_a_missing_share_offers_the_create_action(self, server_dialog):
        server_dialog._on_share_check_done(ProbeOutcome(False, 404, reason="share_missing"))

        assert server_dialog._lbl_share_error.text() == tr("settings.bucket_probe.missing")
        assert not server_dialog.btn_create_share.isHidden()
        assert server_dialog.bucket.property("error") is True

    def test_a_quota_refusal_names_the_limit(self, server_dialog):
        server_dialog._on_share_check_done(ProbeOutcome(False, 403, reason="create_quota", limit=3))

        assert server_dialog._lbl_share_error.text() == tr("settings.bucket_probe.quota").replace(
            "{max}", "3"
        )
        assert server_dialog.btn_create_share.isHidden()

    def test_a_name_another_account_holds_asks_for_another_name(self, server_dialog):
        server_dialog._on_share_check_done(ProbeOutcome(False, 409, reason="create_name_taken"))

        assert server_dialog._lbl_share_error.text() == tr("settings.bucket_probe.name_taken")
        assert server_dialog.btn_create_share.isHidden()

    def test_the_server_wait_is_named_in_minutes(self, server_dialog):
        server_dialog._on_share_check_done(
            ProbeOutcome(False, 429, reason="create_try_later", retry_after_s=61)
        )

        assert server_dialog._lbl_share_error.text() == tr(
            "settings.bucket_probe.try_later_minutes"
        ).replace("{minutes}", "2")

    def test_a_failed_creation_is_reported(self, server_dialog):
        server_dialog._on_share_check_done(ProbeOutcome(False, 403, reason="create_failed"))

        assert server_dialog._lbl_share_error.text() == tr("settings.bucket_probe.create_failed")

    def test_a_rejected_key_is_reported(self, server_dialog):
        server_dialog._on_share_check_done(ProbeOutcome(False, 401, reason="unauthorized"))

        assert server_dialog._lbl_share_error.text() == probe_reason_text("unauthorized")

    def test_an_unreachable_server_only_reports(self, server_dialog, settings):
        server_dialog.bucket.setText("new")
        server_dialog._applier.flush()

        server_dialog._on_share_check_done(ProbeOutcome(False, None, reason="unreachable"))

        # The name the user typed stays stored and is explained, not dropped.
        assert settings.value("sync/bucket", "", str) == "new"
        assert server_dialog._lbl_share_error.text() == probe_reason_text("unreachable")


class TestCreateAction:
    def test_the_action_creates_the_probed_share(self, server_dialog, monkeypatch):
        started: list = []
        monkeypatch.setattr(server_dialog._probe, "start", lambda job: started.append(job))
        monkeypatch.setattr(
            settings_dialog,
            "provision_share_bucket",
            lambda *_a, **_k: ProbeOutcome(True, 201),
        )
        server_dialog._share_check_args = (
            "https://host",
            "new",
            "key",
            ShareTrust(policy="none"),
            5.0,
        )

        server_dialog._on_create_share()

        assert started
        assert started[0]() == ProbeOutcome(True, 201)
        assert server_dialog._lbl_share_hint.text() == tr("common.checking")


class TestTestButtonsDuringAProbe:
    """One probe at a time: an inert button says so instead of ignoring the click."""

    def test_a_running_probe_disables_both_test_buttons(self, dialog):
        dialog._restore_test_buttons()
        before = (
            dialog.btn_test_connection.isEnabled(),
            dialog.btn_test_rendezvous.isEnabled(),
        )

        dialog._probe_target = "share"
        dialog._restore_test_buttons()

        assert not dialog.btn_test_connection.isEnabled()
        assert not dialog.btn_test_rendezvous.isEnabled()

        dialog._probe_target = None
        dialog._restore_test_buttons()

        assert (
            dialog.btn_test_connection.isEnabled(),
            dialog.btn_test_rendezvous.isEnabled(),
        ) == before

    def test_a_test_probe_disables_both_buttonrows(self, dialog, monkeypatch):
        """One probe at a time: the other button greys out too, with its own label."""
        monkeypatch.setattr(dialog._probe, "start", lambda job: None)

        dialog._start_probe("server", lambda: ProbeOutcome(True, 200))

        assert not dialog.btn_test_connection.isEnabled()
        assert not dialog.btn_test_rendezvous.isEnabled()
        assert dialog.btn_test_connection.text() == tr("common.checking")
