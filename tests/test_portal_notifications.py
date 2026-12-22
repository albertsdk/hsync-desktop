# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Tests for hsync_desktop.portal_notifications (notifications without a tray host)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PySide6.QtDBus import QDBusMessage
from PySide6.QtWidgets import QSystemTrayIcon

from hsync_desktop.notifications import NotificationManager
from hsync_desktop.portal_notifications import PortalNotifier


class _Bus:
    """A session bus that records calls and answers from a script."""

    def __init__(self, *, connected: bool = True, probe_ok: bool = True, add_ok: bool = True):
        self.connected = connected
        self.probe_ok = probe_ok
        self.add_ok = add_ok
        self.calls: list[tuple[str, str, list]] = []
        self.subscriptions: list[str] = []

    def isConnected(self) -> bool:
        return self.connected

    def connect(self, service, path, interface, name, receiver, slot) -> bool:
        self.subscriptions.append(f"{interface}.{name}")
        return True

    def call(self, msg: QDBusMessage, *_args) -> QDBusMessage:
        self.calls.append((msg.interface(), msg.member(), msg.arguments()))
        ok = self.probe_ok if msg.member() == "Get" else self.add_ok
        if ok:
            return msg.createReply([])
        return msg.createErrorReply("org.freedesktop.DBus.Error.UnknownInterface", "missing")

    def added(self) -> list[list]:
        return [args for _iface, member, args in self.calls if member == "AddNotification"]


def _action_invoked(notification_id: str) -> QDBusMessage:
    msg = QDBusMessage.createSignal(
        "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Notification", "ActionInvoked"
    )
    msg.setArguments([notification_id, "open", []])
    return msg


class TestPortalNotifier:
    def test_a_notification_carries_its_text_and_a_click_action(self, qapp):
        bus = _Bus()
        notifier = PortalNotifier(bus)

        assert notifier.show("Title", "Body", QSystemTrayIcon.MessageIcon.Critical) is True

        [(notification_id, payload)] = bus.added()
        assert notification_id.startswith("hsync-")
        assert payload == {
            "title": "Title",
            "body": "Body",
            "priority": "high",
            "default-action": "open",
        }

    def test_each_notification_has_its_own_id(self, qapp):
        bus = _Bus()
        notifier = PortalNotifier(bus)

        notifier.show("a", "a")
        notifier.show("b", "b")

        ids = [args[0] for args in bus.added()]
        assert len(set(ids)) == 2

    def test_the_portal_is_probed_on_first_use_not_at_startup(self, qapp):
        bus = _Bus()
        notifier = PortalNotifier(bus)

        assert bus.calls == []
        assert notifier.available is True
        assert bus.calls[0][:2] == ("org.freedesktop.DBus.Properties", "Get")

    def test_no_portal_means_no_call(self, qapp):
        bus = _Bus(probe_ok=False)
        notifier = PortalNotifier(bus)

        assert notifier.show("Title", "Body") is False
        assert bus.added() == []

    def test_a_refused_notification_retires_the_portal(self, qapp):
        bus = _Bus(add_ok=False)
        notifier = PortalNotifier(bus)

        assert notifier.show("first", "x") is False
        assert notifier.show("second", "x") is False

        # The second one is not even tried: the tray takes over for good.
        assert len(bus.added()) == 1

    def test_without_a_session_bus_nothing_is_attempted(self, qapp):
        bus = _Bus(connected=False)
        notifier = PortalNotifier(bus)

        assert notifier.available is False
        assert bus.subscriptions == []
        assert bus.calls == []

    def test_a_click_on_its_own_notification_is_reported(self, qapp, qtbot):
        bus = _Bus()
        notifier = PortalNotifier(bus)
        assert bus.subscriptions == ["org.freedesktop.portal.Notification.ActionInvoked"]
        notifier.show("Title", "Body")
        [(notification_id, _payload)] = bus.added()

        with qtbot.waitSignal(notifier.clicked, timeout=100):
            notifier._on_action_invoked(_action_invoked(notification_id))

    def test_another_apps_click_is_ignored(self, qapp, qtbot):
        notifier = PortalNotifier(_Bus())

        with qtbot.assertNotEmitted(notifier.clicked):
            notifier._on_action_invoked(_action_invoked("org.example.other-7"))


class TestNotificationRouting:
    """The portal comes first; the tray balloon is the fallback."""

    @staticmethod
    def _tray(visible: bool = True) -> MagicMock:
        tray = MagicMock(spec=QSystemTrayIcon)
        tray.isVisible.return_value = visible
        return tray

    def test_the_portal_is_used_when_available(self, qapp):
        tray = self._tray()
        bus = _Bus()
        manager = NotificationManager(tray, portal=PortalNotifier(bus))

        manager.notify("Title", "Body")

        assert len(bus.added()) == 1
        tray.showMessage.assert_not_called()

    def test_the_portal_reaches_the_user_with_no_tray_host(self, qapp, monkeypatch):
        """GNOME on Wayland without AppIndicator: the icon is "visible" but nowhere."""
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
        tray = self._tray(visible=True)
        bus = _Bus()
        manager = NotificationManager(tray, portal=PortalNotifier(bus))

        manager.notify("Title", "Body")

        assert len(bus.added()) == 1

    @pytest.mark.parametrize("probe_ok", [False, True], ids=["no-portal", "portal-refuses"])
    def test_the_tray_takes_over_when_the_portal_fails(self, qapp, probe_ok):
        tray = self._tray()
        manager = NotificationManager(
            tray, portal=PortalNotifier(_Bus(probe_ok=probe_ok, add_ok=False))
        )

        manager.notify("Title", "Body")

        tray.showMessage.assert_called_once()

    def test_a_tray_without_a_host_gets_no_balloon(self, qapp, monkeypatch):
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
        tray = self._tray(visible=True)
        manager = NotificationManager(tray)

        manager.notify("Title", "Body")

        tray.showMessage.assert_not_called()

    def test_the_pause_silences_the_portal_too(self, qapp):
        bus = _Bus()
        manager = NotificationManager(self._tray(), portal=PortalNotifier(bus))
        manager.pause_for(60)

        manager.notify("Title", "Body")

        assert bus.added() == []
