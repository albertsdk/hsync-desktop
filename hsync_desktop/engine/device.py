# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""This device's name, read and saved through the client (``hsync device``).

The name belongs to the installation and the client owns its file, so the GUI
never stores a copy. A rename reaches the other devices when the next sync starts.
"""

from __future__ import annotations

from dataclasses import dataclass

from hsync_common.device_name import is_valid_device_name

from hsync_desktop.engine.cli import _capture_json, _run_hsync_success

__all__ = ["DeviceInfo", "rename_device", "show_device"]


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """The name in use and the persistent device ID (``None`` until p2p creates it)."""

    name: str
    device_id: str | None = None


def show_device(binary: str) -> DeviceInfo | None:
    """Return this device's identity (``hsync device show --json``), or ``None``."""
    payload = _capture_json(binary, ["device", "show", "--json"], 15.0)[1]
    if not isinstance(payload, dict):
        return None
    name, device_id = payload.get("name"), payload.get("device_id")
    if not isinstance(name, str) or not is_valid_device_name(name):
        return None
    return DeviceInfo(name=name, device_id=device_id if isinstance(device_id, str) else None)


def rename_device(binary: str, name: str) -> bool:
    """Save this device's name (``hsync device rename``); True on success."""
    # ``--`` keeps a name that starts with a dash from being read as an option.
    return _run_hsync_success(binary, ["device", "rename", "--", name])
