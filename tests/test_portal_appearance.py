# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Tests for hsync_desktop.portal_appearance (live scheme/accent changes on Linux)."""

from __future__ import annotations

import pytest
from PySide6.QtDBus import QDBusMessage

from hsync_desktop.portal_appearance import AppearanceWatcher


class _Bus:
    def __init__(self, connected: bool = True) -> None:
        self.connected = connected
        self.subscriptions: list[str] = []

    def isConnected(self) -> bool:
        return self.connected

    def connect(self, service, path, interface, name, receiver, slot) -> bool:
        self.subscriptions.append(f"{interface}.{name}")
        return True


def _setting_changed(namespace: str, key: str) -> QDBusMessage:
    msg = QDBusMessage.createSignal(
        "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings", "SettingChanged"
    )
    msg.setArguments([namespace, key, 1])
    return msg


class TestAppearanceWatcher:
    def test_it_listens_to_the_portal_settings(self, qapp):
        bus = _Bus()
        AppearanceWatcher(bus)

        assert bus.subscriptions == ["org.freedesktop.portal.Settings.SettingChanged"]

    def test_no_session_bus_means_no_subscription(self, qapp):
        bus = _Bus(connected=False)
        AppearanceWatcher(bus)

        assert bus.subscriptions == []

    @pytest.mark.parametrize("key", ["color-scheme", "accent-color"])
    def test_a_scheme_or_accent_change_is_reported(self, qapp, qtbot, key):
        watcher = AppearanceWatcher(_Bus())

        with qtbot.waitSignal(watcher.changed, timeout=100):
            watcher._on_setting_changed(_setting_changed("org.freedesktop.appearance", key))

    @pytest.mark.parametrize(
        ("namespace", "key"),
        [
            ("org.freedesktop.appearance", "contrast"),
            ("org.gnome.desktop.interface", "color-scheme"),
        ],
    )
    def test_other_settings_are_ignored(self, qapp, qtbot, namespace, key):
        watcher = AppearanceWatcher(_Bus())

        with qtbot.assertNotEmitted(watcher.changed):
            watcher._on_setting_changed(_setting_changed(namespace, key))
