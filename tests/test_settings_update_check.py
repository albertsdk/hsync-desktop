# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the "Check for updates at startup" preference.

The Help dialog exposes the same preference; both read and write it through
``hsync_desktop.updates`` so the two surfaces cannot disagree about either the
value or where it is stored.
"""

from __future__ import annotations

import pytest

from hsync_desktop import updates
from hsync_desktop.i18n import tr
from hsync_desktop.preferences.dialog import GENERAL_PAGE


@pytest.fixture(autouse=True)
def _shared_updates_store(monkeypatch, settings):
    # ``updates`` keeps its own QSettings handle; point it at the same store.
    monkeypatch.setattr(updates, "_settings", lambda: settings)


class TestUpdateCheckSetting:
    def test_the_toggle_lives_in_the_general_page(self, preferences):
        assert preferences._tabs.widget(GENERAL_PAGE).isAncestorOf(preferences.update_check)

    def test_the_caption_is_the_shared_updates_string(self, preferences):
        """One string for both surfaces: the Help dialog uses the same key."""
        assert preferences._lbl_update_check.text() == tr("updates.check_at_startup")

    def test_it_reflects_the_persisted_value(self, preferences, settings):
        settings.setValue("updates/check_enabled", True)

        preferences._load()

        assert preferences.update_check.isChecked() is True

    def test_saving_writes_through_the_shared_api(self, preferences, settings):
        preferences.update_check.setChecked(True)

        # Same key the Help dialog reads, so the preference is one value.
        assert updates.is_enabled() is True
        assert bool(settings.value("updates/check_enabled", False, bool)) is True

    def test_disabling_it_is_persisted_too(self, preferences):
        preferences.update_check.setChecked(True)

        preferences.update_check.setChecked(False)

        assert updates.is_enabled() is False

    def test_the_tooltip_names_the_prerelease_policy(self, preferences):
        """The operator must know alpha/beta builds are never offered."""
        assert "alpha" in preferences.update_check.toolTip().lower()
