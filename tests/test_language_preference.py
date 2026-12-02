# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The language preference: the host language at install, the choice afterwards.

Two promises the interface makes: a fresh install speaks the host language, and a
language picked in Settings is still there the next time the app starts.
"""

from __future__ import annotations

from collections.abc import Generator

import pytest
from PySide6.QtCore import QSettings

import hsync_desktop.i18n as i18n


@pytest.fixture()
def store(tmp_path, monkeypatch) -> Generator[QSettings]:
    """An isolated preference store plus the host language the app detects."""
    import hsync_desktop.settings.dialog as dialog_mod

    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(i18n, "QSettings", lambda *a, **k: settings)
    monkeypatch.setattr(dialog_mod, "QSettings", lambda *a, **k: settings)
    monkeypatch.setattr(i18n, "_current_lang", "en")
    yield settings
    settings.sync()


def _host_language(monkeypatch, code: str) -> None:
    monkeypatch.setattr(i18n, "_detect_system_language", lambda: code)


class TestHostLanguageAtInstall:
    """With no stored preference the app speaks — and names — the host language."""

    def test_a_fresh_install_uses_the_host_language(self, store, monkeypatch):
        _host_language(monkeypatch, "it")

        i18n.init_language()

        assert i18n.get_language() == "it"
        # Absence means "follow the system": nothing is pinned on first run.
        assert store.value("appearance/language", "") == ""

    def test_the_automatic_entry_names_the_language_it_resolves_to(self, store, monkeypatch):
        _host_language(monkeypatch, "it")
        i18n.init_language()

        assert i18n.auto_entry_label().endswith("Italiano")


class TestPreferenceRoundTrip:
    """A language picked in Settings survives the restart."""

    def test_saving_the_choice_persists_and_applies_it(self, store, monkeypatch):
        _host_language(monkeypatch, "it")
        i18n.init_language()

        i18n.set_language("de")

        assert i18n.get_language() == "de"
        assert store.value("appearance/language", "", str) == "de"
        store.sync()
        # A restart starts from the English default of a fresh process.
        monkeypatch.setattr(i18n, "_current_lang", "en")

        i18n.init_language()

        assert i18n.get_language() == "de"

    def test_the_choice_wins_over_a_different_host_language(self, store, monkeypatch):
        _host_language(monkeypatch, "it")
        i18n.init_language()
        i18n.set_language("ja")
        store.sync()
        monkeypatch.setattr(i18n, "_current_lang", "en")

        _host_language(monkeypatch, "fr")
        i18n.init_language()

        assert i18n.get_language() == "ja"

    def test_going_back_to_the_system_follows_the_host_again(self, store, monkeypatch):
        _host_language(monkeypatch, "it")
        i18n.init_language()
        i18n.set_language("pl")

        i18n.set_language(i18n.AUTO_LANGUAGE)

        assert i18n.get_language() == "it"
        assert store.value("appearance/language", "", str) == i18n.AUTO_LANGUAGE

    def test_an_unsupported_code_is_refused(self, store, monkeypatch):
        _host_language(monkeypatch, "it")
        i18n.init_language()

        i18n.set_language("klingon")

        assert i18n.get_language() == "it"
        assert store.value("appearance/language", "", str) == ""


class TestDialogSelection:
    """The dialog shows the stored preference, so applying it again is a no-op."""

    def test_the_saved_language_is_preselected(self, qtbot, store, monkeypatch):
        from hsync_desktop.settings.dialog import SettingsDialog

        _host_language(monkeypatch, "it")
        i18n.init_language()
        i18n.set_language("de")
        store.sync()
        monkeypatch.setattr(i18n, "_current_lang", "en")

        dlg = SettingsDialog()
        qtbot.addWidget(dlg)

        assert dlg.lang_combo.currentData() == "de"

    def test_a_fresh_install_preselects_the_automatic_entry(self, qtbot, store, monkeypatch):
        from hsync_desktop.settings.dialog import SettingsDialog

        _host_language(monkeypatch, "it")
        i18n.init_language()

        dlg = SettingsDialog()
        qtbot.addWidget(dlg)

        assert dlg.lang_combo.currentData() == i18n.AUTO_LANGUAGE
        assert dlg.lang_combo.itemText(0).endswith("Italiano")
