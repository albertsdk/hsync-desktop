# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The device-name field shared by the setup wizard and the Preferences."""

from __future__ import annotations

from hsync_common.device_name import (
    DEVICE_NAME_MAX_LENGTH,
    default_device_name,
    normalize_device_name,
)
from PySide6.QtCore import Signal, Slot
from PySide6.QtWidgets import QLineEdit, QWidget

from hsync_desktop.engine import AsyncCall, DeviceInfo, find_hsync_binary, show_device

__all__ = ["DeviceNameEdit", "is_acceptable_device_name"]


def is_acceptable_device_name(text: str) -> bool:
    """Whether *text*, as typed, makes a valid device name."""
    try:
        normalize_device_name(text)
    except ValueError:
        return False
    return True


def _canonical(text: str) -> str:
    """The form the client stores for *text*; an unusable text is left as typed."""
    try:
        return normalize_device_name(text)
    except ValueError:
        return text


class DeviceNameEdit(QLineEdit):
    """A line edit filled with this device's name, never waiting for it.

    It opens with the host name, the name of an unnamed device, and takes the
    client's answer when it arrives, unless the user is already typing. ``None``
    from the client leaves the host name in place.
    """

    #: Emitted once the client answered: whether the name could be read.
    loaded = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Qt counts UTF-16 units, the limit counts characters: the validator decides.
        self.setMaxLength(2 * DEVICE_NAME_MAX_LENGTH)
        self._current = default_device_name()
        self.set_edited_name(None)
        self._call = AsyncCall(self)
        self._call.done.connect(self._on_loaded)

    @property
    def current_name(self) -> str:
        """The name this device uses now."""
        return self._current

    def request_current(self) -> None:
        """Ask the client for the name in use, off the UI thread."""
        binary = find_hsync_binary()
        if not binary:
            self.loaded.emit(False)
            return
        self._call.start(lambda: show_device(binary))

    def edited_name(self) -> str | None:
        """The name the user typed, or ``None`` when the current one stays."""
        text = _canonical(self.text())
        return text if self.isModified() and text.strip() else None

    def set_edited_name(self, name: str | None) -> None:
        """Show *name* as the user's choice; ``None`` shows the current name."""
        self.setPlaceholderText(self._current)
        self.setText(self._current if name is None else name)
        self.setModified(name is not None)

    def set_current_name(self, name: str) -> None:
        """Record *name* as the one in use, keeping what the user is typing."""
        self._current = name
        self.set_edited_name(self.text() if self.isModified() else None)

    @Slot(object)
    def _on_loaded(self, info: object) -> None:
        if isinstance(info, DeviceInfo):
            self.set_current_name(info.name)
        self.loaded.emit(isinstance(info, DeviceInfo))
