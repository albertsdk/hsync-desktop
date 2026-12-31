# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the MainWindow trust pre-flight and trust dialogs."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from hsync_desktop.i18n import tr
from tests._helpers import _patch_all, _resolve_dialog


class TestEnsureRendezvousTrust:
    @staticmethod
    def _run(window, started: list[int]) -> None:
        window._ensure_trust(lambda: started.append(1))

    def test_skips_when_the_host_is_already_trusted(self, window, monkeypatch):

        _patch_all(
            monkeypatch,
            "list_rendezvous_trust",
            lambda binary: [{"host": "rdv.example.net", "port": 443, "fingerprint": "f" * 64}],
        )
        fetched: list[tuple] = []
        _patch_all(
            monkeypatch,
            "fetch_rendezvous_fingerprint",
            lambda *a, **k: fetched.append(a) or "f" * 64,
        )
        started: list[int] = []
        self._run(window, started)
        # A pinned host needs no network probe: the run continues immediately.
        assert started == [1]
        assert fetched == []

    def test_prompts_and_pins_when_unknown(self, window, qtbot, monkeypatch):

        _patch_all(monkeypatch, "list_rendezvous_trust", lambda binary: [])
        fetched: list[tuple] = []
        _patch_all(
            monkeypatch,
            "fetch_rendezvous_fingerprint",
            lambda *a, **k: fetched.append(a) or "a" * 64,
        )
        added: list[tuple] = []
        _patch_all(
            monkeypatch,
            "add_rendezvous_trust",
            lambda binary, host, fingerprint, port=None: added.append((host, port)) or True,
        )
        _resolve_dialog(monkeypatch, tr("dialogs.trust_accept"))
        started: list[int] = []
        self._run(window, started)
        qtbot.waitUntil(lambda: bool(started), timeout=5000)
        # The client dials 443 (bare HSYNC_RENDEZVOUS_SERVER_ENDPOINTS): the p2p listen port must
        # never be passed to the rendezvous trust commands.
        assert fetched[0][1:] == ("rdv.example.net", 443)
        assert added == [("rdv.example.net", 443)]

    def test_aborts_when_the_user_declines(self, window, qtbot, monkeypatch):

        _patch_all(monkeypatch, "list_rendezvous_trust", lambda binary: [])
        _patch_all(monkeypatch, "fetch_rendezvous_fingerprint", lambda *a, **k: "a" * 64)
        asked = _resolve_dialog(monkeypatch, tr("dialogs.trust_decline"))
        started: list[int] = []
        self._run(window, started)
        qtbot.waitUntil(lambda: bool(asked), timeout=5000)
        assert started == []

    def test_unreachable_host_continues_on_the_local_network(self, window, qtbot, monkeypatch):
        """An unreachable discovery servers degrades the run, never cancels it.

        Regression: the pre-flight abandoned every start when the configured
        rendezvous could not be probed, so a desktop client with a stale rendezvous
        server never synced even with peers on the local network.
        """

        _patch_all(monkeypatch, "list_rendezvous_trust", lambda binary: [])
        _patch_all(monkeypatch, "fetch_rendezvous_fingerprint", lambda *a, **k: None)
        warned: list[str] = []
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(a[2]))
        )
        logged: list[tuple] = []
        monkeypatch.setattr(
            window, "_append_desktop_log", lambda level, message: logged.append((level, message))
        )
        started: list[int] = []
        self._run(window, started)
        qtbot.waitUntil(lambda: bool(started), timeout=5000)
        assert started == [1], "the run must continue without the discovery server"
        assert warned == []
        assert logged and "rdv.example.net" in logged[0][1]

    def test_a_second_request_while_probing_is_ignored(self, window, qtbot, monkeypatch):

        _patch_all(monkeypatch, "list_rendezvous_trust", lambda binary: [])
        _patch_all(monkeypatch, "fetch_rendezvous_fingerprint", lambda *a, **k: "a" * 64)
        _patch_all(monkeypatch, "add_rendezvous_trust", lambda *a, **k: True)
        _resolve_dialog(monkeypatch, tr("dialogs.trust_accept"))
        started: list[int] = []
        window._ensure_trust(lambda: started.append(1))
        second: list[int] = []
        self._run(window, second)
        assert second == []
        qtbot.waitUntil(lambda: bool(started), timeout=5000)


class TestTrustDialogs:
    def test_rendezvous_changed_trust_calls_add(self, window, monkeypatch):

        _resolve_dialog(monkeypatch, tr("dialogs.trust_accept"))
        added: list[tuple] = []
        _patch_all(
            monkeypatch,
            "add_rendezvous_trust",
            lambda binary, host, fingerprint, port=None: added.append((host, port)) or True,
        )
        window._on_fingerprint_changed("rendezvous", "", "rdv.example.net:443", "a" * 64)
        assert added == [("rdv.example.net", 443)]

    def test_rendezvous_changed_forget_removes(self, window, monkeypatch):

        _resolve_dialog(monkeypatch, tr("dialogs.trust_forget"))
        removed: list[tuple] = []
        _patch_all(
            monkeypatch,
            "remove_rendezvous_trust",
            lambda binary, host, port=None: removed.append((host, port)) or True,
        )
        window._on_fingerprint_changed("rendezvous", "", "rdv.example.net:443", "a" * 64)
        assert removed == [("rdv.example.net", 443)]

    def test_rendezvous_changed_dismiss_leaves_the_pin(self, window, monkeypatch):
        # Regression: dismissing the dialog (window close → no clicked button)
        # must never run the destructive "forget" on the stored pin.

        _resolve_dialog(monkeypatch, None)
        touched: list[str] = []
        _patch_all(
            monkeypatch, "add_rendezvous_trust", lambda *a, **k: touched.append("add") or True
        )
        _patch_all(
            monkeypatch, "remove_rendezvous_trust", lambda *a, **k: touched.append("remove") or True
        )
        window._on_fingerprint_changed("rendezvous", "", "rdv.example.net:443", "a" * 64)
        assert touched == []

    def test_master_pairing_trust_pins_the_peer(self, window, monkeypatch):

        _resolve_dialog(monkeypatch, tr("dialogs.trust_accept"))
        _patch_all(monkeypatch, "supports_peer_trust", lambda *a, **k: True)
        pinned: list[tuple] = []
        _patch_all(
            monkeypatch,
            "add_peer_pin",
            lambda binary, cid, bucket, fingerprint: pinned.append((cid, fingerprint)) or True,
        )
        window._on_pairing_needed("master", "master-1", "10.0.0.2", "b" * 64)
        assert pinned == [("master-1", "b" * 64)]

    def test_the_pairing_prompt_groups_the_fingerprint_but_pins_it_unchanged(
        self, window, monkeypatch
    ):
        fingerprint = ":".join(f"{i:02x}" for i in range(32))
        shown: list[str] = []
        _resolve_dialog(monkeypatch, tr("dialogs.trust_accept"))
        monkeypatch.setattr(QMessageBox, "setText", lambda self, text: shown.append(text))
        _patch_all(monkeypatch, "supports_peer_trust", lambda *a, **k: True)
        pinned: list[str] = []
        _patch_all(
            monkeypatch,
            "add_peer_pin",
            lambda binary, cid, bucket, fp: pinned.append(fp) or True,
        )

        window._on_pairing_needed("master", "master-1", "10.0.0.2", fingerprint)

        assert "00:01:02:03:04:05:06:07\n08:09" in shown[0]
        assert pinned == [fingerprint]

    def test_the_prompt_shows_the_name_as_text_and_the_whole_id(self, window, monkeypatch):
        shown: list[str] = []
        _resolve_dialog(monkeypatch, tr("dialogs.trust_decline"))
        monkeypatch.setattr(QMessageBox, "setText", lambda self, text: shown.append(text))
        cid = "aB3dE9xZaB3dE9xZaB3dE"

        window._on_pairing_needed("master", cid, "10.0.0.2", "b" * 64, "<i>Tom & Jerry</i>")
        window._on_fingerprint_changed("master", cid, "10.0.0.2", "c" * 64, "NAS")

        assert f"‹i›Tom &amp; Jerry‹/i› · {cid}" in shown[0]
        assert "<i>" not in shown[0]
        assert f"NAS · {cid}" in shown[1]

    def test_the_prompt_text_is_selectable_rich_text(self, window, monkeypatch):
        """The fingerprint must be copyable to compare it with the other device."""
        seen: list[tuple] = []

        def fake_exec(box):
            seen.append((box.textFormat(), box.textInteractionFlags(), box.text()))
            return 0

        monkeypatch.setattr(QMessageBox, "exec", fake_exec)
        _patch_all(monkeypatch, "supports_peer_trust", lambda *a, **k: True)

        window._on_pairing_needed("master", "master-1", "10.0.0.2", "b" * 64)

        text_format, flags, text = seen[0]
        assert text_format == Qt.TextFormat.RichText
        assert flags & Qt.TextInteractionFlag.TextSelectableByMouse
        assert "<pre" in text and "b" * 64 in text

    def test_the_decline_button_names_the_outcome(self, window, monkeypatch):
        labels: list[list[str]] = []
        monkeypatch.setattr(
            QMessageBox,
            "exec",
            lambda box: labels.append([button.text() for button in box.buttons()]) or 0,
        )
        _patch_all(monkeypatch, "supports_peer_trust", lambda *a, **k: True)

        window._on_pairing_needed("master", "master-1", "10.0.0.2", "b" * 64)

        assert tr("dialogs.trust_decline") in labels[0]

    def test_pairing_needed_is_deduped_and_reprompts_on_change(self, window, monkeypatch):

        calls = _resolve_dialog(monkeypatch, tr("dialogs.trust_decline"))
        _patch_all(monkeypatch, "supports_peer_trust", lambda *a, **k: True)
        _patch_all(monkeypatch, "add_peer_pin", lambda *a, **k: True)
        window._on_pairing_needed("master", "master-1", "10.0.0.2", "b" * 64)
        window._on_pairing_needed("master", "master-1", "10.0.0.2", "b" * 64)
        assert len(calls) == 1  # repeated identical refusal is suppressed
        window._on_pairing_needed("master", "master-1", "10.0.0.2", "c" * 64)
        assert len(calls) == 2  # a changed fingerprint re-prompts

    def test_stop_clears_the_dedupe(self, window, monkeypatch):
        import hsync_desktop.main_window.start as start_mod

        monkeypatch.setattr(start_mod, "confirm", lambda *a, **k: True)
        window._should_prompt_trust("master", "master-1", "10.0.0.2", "b" * 64)
        assert window._trust_prompted
        window._on_stop()
        assert window._trust_prompted == {}


class TestEnsureServerTrust:
    """Server-mode pre-flight (ADR-0036)."""

    def test_skips_in_p2p_mode(self, window, monkeypatch):
        # The fixture enables p2p: server trust is not consulted. The rendezvous is
        # already pinned, so the pre-flight has nothing to probe.
        _patch_all(
            monkeypatch,
            "list_rendezvous_trust",
            lambda binary: [{"host": "rdv.example.net", "port": 443, "fingerprint": "f" * 64}],
        )
        _patch_all(monkeypatch, "list_server_trust", lambda binary: pytest.fail("must not probe"))
        started: list[int] = []
        window._ensure_trust(lambda: started.append(1))
        assert started == [1]

    def test_prompts_and_pins_when_unknown(self, window, qtbot, settings, monkeypatch):

        s = settings
        s.setValue("p2p/enabled", False)
        s.setValue("connection/server_url", "https://server.example.com:9753")
        s.setValue("connection/server_trust", "ask")
        _patch_all(monkeypatch, "list_server_trust", lambda binary: [])
        fetched: list[tuple] = []
        _patch_all(
            monkeypatch, "fetch_server_fingerprint", lambda *a, **k: fetched.append(a) or "d" * 64
        )
        added: list[tuple] = []
        _patch_all(
            monkeypatch,
            "add_server_trust",
            lambda binary, host, fingerprint, port=None: added.append((host, port)) or True,
        )
        _resolve_dialog(monkeypatch, tr("dialogs.trust_accept"))
        started: list[int] = []
        window._ensure_trust(lambda: started.append(1))
        qtbot.waitUntil(lambda: bool(started), timeout=5000)
        assert fetched[0][1:] == ("server.example.com", 9753)
        assert added == [("server.example.com", 9753)]

    def test_the_prompt_names_the_sync_server_not_a_search_server(
        self, window, qtbot, settings, monkeypatch
    ):
        """Regression: the server pre-flight reused the search-server wording."""
        s = settings
        s.setValue("p2p/enabled", False)
        s.setValue("connection/server_url", "https://server.example.com:9753")
        s.setValue("connection/server_trust", "ask")
        _patch_all(monkeypatch, "list_server_trust", lambda binary: [])
        _patch_all(monkeypatch, "fetch_server_fingerprint", lambda *a, **k: "d" * 64)
        titles: list[str] = []
        # The title as it is set: on macOS Qt gives a message box none.
        monkeypatch.setattr(QMessageBox, "setWindowTitle", lambda box, title: titles.append(title))
        monkeypatch.setattr(QMessageBox, "exec", lambda box: 0)

        window._ensure_trust(lambda: None)
        qtbot.waitUntil(lambda: bool(titles), timeout=5000)

        assert titles == [tr("dialogs.server_trust_title")]

    def test_no_url_skips(self, window, settings, monkeypatch):

        s = settings
        s.setValue("p2p/enabled", False)
        s.setValue("connection/server_url", "")
        s.setValue("connection/server_trust", "ask")
        _patch_all(monkeypatch, "list_server_trust", lambda binary: pytest.fail("must not probe"))
        started: list[int] = []
        window._ensure_trust(lambda: started.append(1))
        assert started == [1]

    def test_unreachable_server_warns_and_aborts(self, window, qtbot, settings, monkeypatch):
        """The sync server is mandatory: a dead one still cancels the run.

        Only the optional discovery servers degrades; server mode has no
        alternative path, so a refused or unreachable server keeps the run from
        starting instead of syncing nothing.
        """
        s = settings
        s.setValue("p2p/enabled", False)
        s.setValue("connection/server_url", "https://server.example.com:9753")
        s.setValue("connection/server_trust", "ask")
        _patch_all(monkeypatch, "list_server_trust", lambda binary: [])
        _patch_all(monkeypatch, "fetch_server_fingerprint", lambda *a, **k: None)
        warned: list[str] = []
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(a[2]))
        )
        started: list[int] = []
        window._ensure_trust(lambda: started.append(1))
        qtbot.waitUntil(lambda: bool(warned), timeout=5000)
        assert warned == [tr("dialogs.server_unreachable").format(host="server.example.com")]
        assert started == []

    def test_server_changed_trust_calls_add(self, window, monkeypatch):

        _resolve_dialog(monkeypatch, tr("dialogs.trust_accept"))
        added: list[tuple] = []
        _patch_all(
            monkeypatch,
            "add_server_trust",
            lambda binary, host, fingerprint, port=None: added.append((host, port)) or True,
        )
        window._on_fingerprint_changed("server", "", "server.example.com:9753", "d" * 64)
        assert added == [("server.example.com", 9753)]


class TestAuthErrorPrompt:
    """A missing/incorrect p2p password re-prompts for it (never a dead-end),
    and the prompt is guarded against re-entrant events."""

    @staticmethod
    def _fake_dialog(result: int, on_exec=None):
        class _Dialog:
            DialogCode = type("DialogCode", (), {"Accepted": 1})

            def __init__(self, parent=None):
                pass

            def exec(self):
                if on_exec:
                    on_exec()
                return result

        return _Dialog

    def test_accept_retries_with_the_new_password(self, window, monkeypatch):
        import hsync_desktop.main_window.trust as trust

        monkeypatch.setattr(trust, "P2PKeyDialog", self._fake_dialog(1))
        retried: list[int] = []
        monkeypatch.setattr(window, "_retry_after_auth_fix", lambda: retried.append(1))
        window._on_auth_error("Invalid API key")
        assert retried == [1]
        assert window._auth_prompt_active is False

    def test_cancel_resets_the_ui(self, window, monkeypatch):
        import hsync_desktop.main_window.trust as trust

        monkeypatch.setattr(trust, "P2PKeyDialog", self._fake_dialog(0))
        reset: list[int] = []
        monkeypatch.setattr(window, "_reset_ui_stopped", lambda: reset.append(1))
        window._on_auth_error("Invalid API key")
        assert reset == [1]
        assert window._auth_prompt_active is False

    def test_reentrant_events_are_ignored(self, window, monkeypatch):
        import hsync_desktop.main_window.trust as trust

        opened: list[int] = []

        def _nested():
            opened.append(1)
            window._on_auth_error("nested while the prompt is open")

        monkeypatch.setattr(trust, "P2PKeyDialog", self._fake_dialog(0, on_exec=_nested))
        monkeypatch.setattr(window, "_reset_ui_stopped", lambda: None)
        window._on_auth_error("first")
        assert opened == [1]  # the nested call was ignored while the prompt was open


class TestCredentialPromptsOwner:
    """The startup credential prompts store the secret under the active share."""

    @pytest.fixture
    def active_share(self, monkeypatch, settings, tmp_path):
        import hsync_desktop.settings.credential_dialogs as dialogs
        from hsync_desktop.shares import ShareStore

        monkeypatch.setattr(dialogs, "app_settings", lambda *a, **k: settings)
        settings.setValue("path/local", str(tmp_path / "team"))
        store = ShareStore(settings)
        store.ensure_first_share()
        return store.active_id()

    def test_the_api_key_prompt_writes_the_share_account(self, qtbot, settings, active_share):
        import hsync_desktop.crypto as crypto
        from hsync_desktop.settings.credential_dialogs import ApiKeyDialog

        dlg = ApiKeyDialog()
        qtbot.addWidget(dlg)
        dlg._store_secret("api-secret")

        account = f"shares/{active_share}/connection/api_key"
        assert settings.value("connection/api_key") == f"keyring::{account}"
        assert crypto._keyring.entries[("hsync-desktop", account)] == "api-secret"
        assert ("hsync-desktop", "connection/api_key") not in crypto._keyring.entries

    def test_the_password_prompt_writes_the_share_account(
        self, qtbot, settings, active_share, monkeypatch
    ):
        import hsync_desktop.crypto as crypto
        from hsync_desktop.settings.credential_dialogs import P2PKeyDialog

        dlg = P2PKeyDialog()
        qtbot.addWidget(dlg)
        monkeypatch.setattr(dlg, "_maybe_remind_rdv_key_update", lambda _key: None)
        dlg._store_secret("correct horse battery staple")

        account = f"shares/{active_share}/p2p/key"
        assert settings.value("p2p/key") == f"keyring::{account}"
        assert ("hsync-desktop", "p2p/key") not in crypto._keyring.entries
