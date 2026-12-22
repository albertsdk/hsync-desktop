# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Desktop notifications through the XDG desktop portal (Linux and the BSDs).

``QSystemTrayIcon.showMessage`` needs a tray host: GNOME on Wayland has none
without the AppIndicator extension, so every notification was lost there. The
portal's Notification interface is served by the GNOME, KDE and other portal
backends to unsandboxed apps as well. Its call, ``AddNotification(s, a{sv})``,
carries no ``uint``: PySide6 marshals a Python ``int`` as ``int32`` or
``uint16``, never ``uint32``, so ``org.freedesktop.Notifications.Notify``
cannot be called from Python at all.
"""

from __future__ import annotations

from PySide6.QtCore import SLOT, QObject, Signal, Slot
from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage
from PySide6.QtWidgets import QSystemTrayIcon

_SERVICE = "org.freedesktop.portal.Desktop"
_PATH = "/org/freedesktop/portal/desktop"
_INTERFACE = "org.freedesktop.portal.Notification"
# Not an exported ``app.`` action: the portal reports the click through
# ``ActionInvoked`` instead of activating the app over D-Bus.
_DEFAULT_ACTION = "open"
_ID_PREFIX = "hsync-"
# A portal answers in milliseconds; the cap only bounds a hung service, since
# the call runs on the UI thread so the tray can take over at once.
_CALL_TIMEOUT_MS = 1000

_PRIORITY = {
    QSystemTrayIcon.MessageIcon.Critical: "high",
    QSystemTrayIcon.MessageIcon.Warning: "normal",
    QSystemTrayIcon.MessageIcon.Information: "normal",
    QSystemTrayIcon.MessageIcon.NoIcon: "low",
}


class PortalNotifier(QObject):
    """Sends notifications through the portal and reports their clicks."""

    # One of this app's notifications was clicked (its default action).
    clicked = Signal()

    def __init__(self, bus: QDBusConnection | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._bus = bus if bus is not None else QDBusConnection.sessionBus()
        # Probed on first use, not at startup: activating the portal service
        # must never delay the window.
        self._available: bool | None = None
        self._sent = 0
        if self._bus.isConnected():
            # The stubs declare a ``bytes`` slot, but the binding accepts only the
            # ``str`` that ``SLOT`` returns (a ``bytes`` signature raises).
            self._bus.connect(  # type: ignore[call-overload]
                _SERVICE,
                _PATH,
                _INTERFACE,
                "ActionInvoked",
                self,
                SLOT("_on_action_invoked(QDBusMessage)"),
            )

    @property
    def available(self) -> bool:
        """Whether the session offers the portal's Notification interface."""
        if self._available is None:
            self._available = self._probe()
        return self._available

    def show(
        self,
        title: str,
        message: str,
        icon: QSystemTrayIcon.MessageIcon = QSystemTrayIcon.MessageIcon.Information,
    ) -> bool:
        """Send one notification; ``False`` (and unavailable from now on) on failure."""
        if not self.available:
            return False
        self._sent += 1
        notification = {
            "title": title,
            "body": message,
            "priority": _PRIORITY.get(icon, "normal"),
            "default-action": _DEFAULT_ACTION,
        }
        reply = self._call("AddNotification", [f"{_ID_PREFIX}{self._sent}", notification])
        if reply.type() != QDBusMessage.MessageType.ReplyMessage:
            self._available = False
            return False
        return True

    def _probe(self) -> bool:
        if not self._bus.isConnected():
            return False
        msg = QDBusMessage.createMethodCall(
            _SERVICE, _PATH, "org.freedesktop.DBus.Properties", "Get"
        )
        msg.setArguments([_INTERFACE, "version"])
        reply = self._bus.call(msg, QDBus.CallMode.Block, _CALL_TIMEOUT_MS)
        return reply.type() == QDBusMessage.MessageType.ReplyMessage

    def _call(self, method: str, arguments: list[object]) -> QDBusMessage:
        msg = QDBusMessage.createMethodCall(_SERVICE, _PATH, _INTERFACE, method)
        msg.setArguments(arguments)
        return self._bus.call(msg, QDBus.CallMode.Block, _CALL_TIMEOUT_MS)

    @Slot(QDBusMessage)
    def _on_action_invoked(self, message: QDBusMessage) -> None:
        # Only the ids this notifier issued are the app's own notifications.
        arguments = message.arguments()
        if arguments and str(arguments[0]).startswith(_ID_PREFIX):
            self.clicked.emit()
