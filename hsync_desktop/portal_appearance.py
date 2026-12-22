# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Live desktop scheme and accent changes through the XDG desktop portal.

On Linux the app runs under the hardened ``generic`` platform theme
(``main.py::_harden_linux_gsettings``), so ``QStyleHints.colorSchemeChanged``
never fires: "System default" was resolved once at launch. The portal's
Settings interface announces the change on every desktop that serves it (GNOME,
KDE and others); the values themselves are still read from the host settings
(``themes.detect_system_theme``, ``themes._linux_desktop_accent``).
"""

from __future__ import annotations

from PySide6.QtCore import SLOT, QObject, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusMessage

_SERVICE = "org.freedesktop.portal.Desktop"
_PATH = "/org/freedesktop/portal/desktop"
_INTERFACE = "org.freedesktop.portal.Settings"
_NAMESPACE = "org.freedesktop.appearance"
_KEYS = frozenset({"color-scheme", "accent-color"})


class AppearanceWatcher(QObject):
    """Emits ``changed`` when the desktop scheme or accent changes."""

    changed = Signal()

    def __init__(self, bus: QDBusConnection | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._bus = bus if bus is not None else QDBusConnection.sessionBus()
        if self._bus.isConnected():
            # The stubs declare a ``bytes`` slot, but the binding accepts only the
            # ``str`` that ``SLOT`` returns (see ``portal_notifications``).
            self._bus.connect(  # type: ignore[call-overload]
                _SERVICE,
                _PATH,
                _INTERFACE,
                "SettingChanged",
                self,
                SLOT("_on_setting_changed(QDBusMessage)"),
            )

    @Slot(QDBusMessage)
    def _on_setting_changed(self, message: QDBusMessage) -> None:
        arguments = message.arguments()
        if len(arguments) >= 2 and arguments[0] == _NAMESPACE and arguments[1] in _KEYS:
            self.changed.emit()
