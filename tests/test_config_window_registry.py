# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The open-window registry the configuration windows share."""

from __future__ import annotations

import gc

from PySide6.QtWidgets import QWidget

from hsync_desktop.i18n import set_language, tr
from hsync_desktop.preferences.dialog import PreferencesDialog
from hsync_desktop.shares.dialog import SharesDialog
from hsync_desktop.widgets.config_window import ConfigurationWindow, OpenWidgets


class _Probe(QWidget):
    def __init__(self, fail: bool = False) -> None:
        super().__init__()
        self.calls = 0
        self._fail = fail

    def _apply_translations(self) -> None:
        self.calls += 1
        if self._fail:
            raise RuntimeError("Internal C++ object already deleted")


class TestOpenWidgets:
    def test_a_language_change_retranslates_every_open_widget(self, qtbot):
        registry = OpenWidgets()
        first, second = _Probe(), _Probe()
        qtbot.addWidget(first)
        qtbot.addWidget(second)
        registry.add(first)
        registry.add(second)

        set_language("de")
        try:
            assert (first.calls, second.calls) == (1, 1)
        finally:
            set_language("en")

    def test_a_widget_torn_down_by_qt_does_not_stop_the_others(self, qtbot):
        registry = OpenWidgets()
        broken, healthy = _Probe(fail=True), _Probe()
        qtbot.addWidget(broken)
        qtbot.addWidget(healthy)
        registry.add(broken)
        registry.add(healthy)

        registry.retranslate()

        assert healthy.calls == 1

    def test_a_discarded_widget_is_not_called_again(self, qtbot):
        registry = OpenWidgets()
        probe = _Probe()
        qtbot.addWidget(probe)
        registry.add(probe)
        assert probe in registry

        registry.discard(probe)
        registry.retranslate()

        assert probe not in registry
        assert probe.calls == 0

    def test_the_registry_does_not_keep_a_widget_alive(self, qtbot):
        registry = OpenWidgets()
        probe = _Probe()
        registry.add(probe)

        probe.deleteLater()
        del probe
        gc.collect()
        registry.retranslate()  # must not raise on the dead entry


class TestPerWindowKindRegistries:
    def test_each_window_class_owns_its_registry(self):
        assert PreferencesDialog.open_windows is not SharesDialog.open_windows
        assert PreferencesDialog.open_windows is not ConfigurationWindow.__dict__.get(
            "open_windows"
        )

    def test_an_open_preferences_window_follows_the_language_and_leaves_on_close(self, preferences):
        assert preferences in PreferencesDialog.open_windows
        assert preferences not in SharesDialog.open_windows

        set_language("it")
        try:
            assert preferences._lbl_language.text() == tr("settings.language")
        finally:
            set_language("en")

        preferences.close()

        assert preferences not in PreferencesDialog.open_windows
