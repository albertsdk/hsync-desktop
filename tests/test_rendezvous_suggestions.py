# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Known discovery servers: configured ones first, trusted ones when listed."""

from __future__ import annotations

from PySide6.QtWidgets import QLineEdit

import hsync_desktop.widgets.rendezvous_suggestions as suggestions_mod
from hsync_desktop.i18n import tr
from hsync_desktop.widgets.rendezvous_suggestions import (
    RendezvousSuggestions,
    add_rendezvous_suggestions,
    merge_rendezvous_endpoints,
    refresh_suggestions_tooltip,
)


class TestMerge:
    def test_configured_first_then_trusted_not_already_listed(self):
        merged = merge_rendezvous_endpoints(
            ("rdv", "b.example.net:8443"),
            [
                {"host": "RDV", "port": 443},  # same server as the bare configured "rdv"
                {"host": "c.example.net", "port": 443},
                {"host": "b.example.net", "port": 8443},
            ],
        )
        assert merged == ("rdv", "b.example.net:8443", "c.example.net:443")

    def test_trusted_ipv6_is_bracketed(self):
        assert merge_rendezvous_endpoints((), [{"host": "2001:db8::1", "port": 443}]) == (
            "[2001:db8::1]:443",
        )

    def test_unusable_entries_are_skipped(self):
        merged = merge_rendezvous_endpoints(
            ("not a host",),
            [
                {"host": "", "port": 443},
                {"host": "a.example.net", "port": "443"},
                {"port": 443},
                {"host": "bad host", "port": 443},
            ],
        )
        assert merged == ()

    def test_nothing_known(self):
        assert merge_rendezvous_endpoints((), []) == ()


class TestRendezvousSuggestions:
    def test_without_a_client_only_the_configured_servers(self, qtbot):
        known = RendezvousSuggestions(("rdv.example.net",), None)
        assert known.endpoints() == ("rdv.example.net",)

    def test_the_trusted_servers_join_when_the_client_lists_them(self, qtbot, monkeypatch):
        monkeypatch.setattr(
            suggestions_mod, "_trusted_entries", lambda _binary: [{"host": "rdv", "port": 443}]
        )
        known = RendezvousSuggestions(("a.example.net",), "/fake/hsync")
        with qtbot.waitSignal(known.changed, timeout=5000) as blocker:
            pass
        assert blocker.args == [("a.example.net", "rdv:443")]
        assert known.endpoints() == ("a.example.net", "rdv:443")

    def test_a_failed_listing_keeps_the_configured_servers(self, qtbot):
        known = RendezvousSuggestions(("a.example.net",), None)
        with qtbot.assertNotEmitted(known.changed):
            known._on_trusted(None)
        assert known.endpoints() == ("a.example.net",)

    def test_cancel_drops_a_pending_listing(self, qtbot, monkeypatch):
        monkeypatch.setattr(
            suggestions_mod, "_trusted_entries", lambda _binary: [{"host": "rdv", "port": 443}]
        )
        known = RendezvousSuggestions((), "/fake/hsync")
        known.cancel()
        with qtbot.assertNotEmitted(known.changed, wait=200):
            pass
        assert known.endpoints() == ()


class TestField:
    def _field(self, qtbot, *configured: str) -> tuple[QLineEdit, RendezvousSuggestions]:
        field = QLineEdit()
        qtbot.addWidget(field)
        known = RendezvousSuggestions(configured, None, field)
        return field, known

    def test_typing_filters_the_known_servers(self, qtbot):
        field, _known = self._field(qtbot, "rdv.example.net", "other.example.org")
        add_rendezvous_suggestions(field, _known)
        completer = field.completer()
        completer.setCompletionPrefix("EXAMPLE.ORG")
        assert completer.completionCount() == 1
        assert completer.currentCompletion() == "other.example.org"

    def test_the_inline_action_follows_the_list(self, qtbot):
        field, known = self._field(qtbot)
        action = add_rendezvous_suggestions(field, known)
        assert not action.isVisible()

        known._on_trusted([{"host": "rdv", "port": 443}])

        assert action.isVisible()
        assert field.completer().model().stringList() == ["rdv:443"]

    def test_the_inline_action_opens_the_whole_list(self, qtbot):
        field, known = self._field(qtbot, "a.example.net", "b.example.net")
        field.setText("zzz")
        field.show()
        qtbot.waitExposed(field)
        action = add_rendezvous_suggestions(field, known)

        action.trigger()

        completer = field.completer()
        assert completer.completionCount() == 2
        assert completer.popup().isVisible()

    def test_tooltip_follows_the_preference(self, qtbot):
        field, known = self._field(qtbot, "a.example.net")
        action = add_rendezvous_suggestions(field, known)
        assert action.toolTip() == tr("rendezvous.suggestions.show")

        refresh_suggestions_tooltip(action, tooltips_enabled=False)

        assert action.toolTip() == ""
        assert action.text() == ""


class TestConsumers:
    """Settings and the setup wizard offer the configured and the trusted servers."""

    @staticmethod
    def _trust_rdv(monkeypatch) -> None:
        monkeypatch.setattr(
            suggestions_mod, "_trusted_entries", lambda _binary: [{"host": "rdv", "port": 443}]
        )
        monkeypatch.setattr(suggestions_mod, "find_hsync_binary", lambda: "/fake/hsync")

    def test_settings_field(self, qtbot, monkeypatch, settings):
        from hsync_desktop.settings import SettingsDialog
        from tests._helpers import _patch_settings_qsettings

        self._trust_rdv(monkeypatch)
        settings.setValue("p2p/enabled", True)
        settings.setValue("p2p/rendezvous_server_endpoints", "a.example.net")
        _patch_settings_qsettings(monkeypatch, settings)
        dlg = SettingsDialog()
        qtbot.addWidget(dlg)
        model = dlg.p2p_rendezvous.completer().model()

        qtbot.waitUntil(lambda: model.rowCount() == 2, timeout=5000)
        assert model.stringList() == ["a.example.net", "rdv:443"]
        assert dlg._p2p_rendezvous_suggest.isVisible()

    def test_setup_wizard_field_reads_the_wizard_settings(self, qtbot, monkeypatch, settings):
        from hsync_desktop.wizard import SetupWizard

        self._trust_rdv(monkeypatch)
        settings.setValue("p2p/enabled", True)
        settings.setValue("p2p/rendezvous_server_endpoints", "a.example.net")
        wizard = SetupWizard(settings=settings)
        qtbot.addWidget(wizard)
        field = wizard.connection_page.rendezvous_server
        model = field.completer().model()

        qtbot.waitUntil(lambda: model.rowCount() == 2, timeout=5000)
        assert model.stringList() == ["a.example.net", "rdv:443"]
