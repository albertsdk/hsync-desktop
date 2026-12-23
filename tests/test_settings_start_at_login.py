# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the 'Launch at login' preference.

The autostart side effect is always exercised through the ``fake_autostart``
fixture (conftest), so no test touches the real OS startup location.
"""

from __future__ import annotations

import pytest

import hsync_desktop.preferences.dialog as preferences_mod
from hsync_desktop.i18n import tr
from hsync_desktop.preferences.dialog import GENERAL_PAGE


@pytest.fixture
def quiet_warnings(monkeypatch) -> list[str]:
    warned: list[str] = []
    monkeypatch.setattr(
        preferences_mod, "show_warning", lambda *_a, **kw: warned.append(kw["text"])
    )
    return warned


class TestToggle:
    def test_label_is_translated(self, preferences):
        assert preferences._lbl_start_at_login.text() == tr("settings.start_at_login")

    def test_default_is_off(self, preferences):
        assert not preferences.start_at_login.isChecked()

    def test_toggle_lives_in_the_general_page(self, preferences):
        """Launch-at-login sits with the app preferences."""
        page = preferences._tabs.widget(GENERAL_PAGE)
        assert page.isAncestorOf(preferences.start_at_login)


class TestPersistence:
    def test_the_toggle_persists_itself(self, preferences, settings):
        preferences.start_at_login.setChecked(True)
        assert settings.value("appearance/start_at_login", False, bool) is True

    def test_load_reflects_the_os_entry(self, preferences, fake_autostart):
        fake_autostart.enabled = True
        preferences._load()
        assert preferences.start_at_login.isChecked()


class TestCommit:
    """The OS login item is written on the change, before the preference."""

    def test_enable_writes_the_login_item(self, preferences, fake_autostart, quiet_warnings):
        preferences.start_at_login.setChecked(True)
        assert fake_autostart.calls == [True]
        assert fake_autostart.enabled is True

    def test_disable_removes_the_login_item(self, preferences, fake_autostart, quiet_warnings):
        fake_autostart.enabled = True
        preferences.start_at_login.setChecked(True)
        preferences.start_at_login.setChecked(False)
        assert fake_autostart.calls == [True, False]
        assert fake_autostart.enabled is False

    def test_failure_warns_and_restores_the_toggle(
        self, preferences, fake_autostart, quiet_warnings
    ):
        fake_autostart.fail = True
        fake_autostart.enabled = False

        preferences.start_at_login.setChecked(True)

        assert quiet_warnings == [tr("warn.start_at_login_failed").format(error="denied")]
        # The OS refused, so the switch must not claim otherwise.
        assert preferences.start_at_login.isChecked() is False

    def test_failure_stores_nothing(self, preferences, fake_autostart, quiet_warnings, settings):
        fake_autostart.fail = True

        preferences.start_at_login.setChecked(True)

        assert settings.value("appearance/start_at_login", False, bool) is False

    def test_unsupported_platform_never_calls_the_backend(self, preferences, fake_autostart):
        fake_autostart.supported = False
        preferences.start_at_login.setChecked(True)
        assert fake_autostart.calls == []

    def test_unsupported_platform_disables_the_toggle(self, preferences, fake_autostart):
        fake_autostart.supported = False
        preferences._load()
        preferences._apply_tooltips()
        assert not preferences.start_at_login.isEnabled()
        assert preferences.start_at_login.toolTip() == tr("tip.start_at_login_unsupported")
