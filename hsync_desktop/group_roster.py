"""Typed view of the authoritative P2P group roster.

The server mode reports two integers (connected/total). The P2P mode receives a
snapshot with a serving stint, a generation and per-device axes. Keeping the
snapshot in this typed view lets the window render the roster and its
current/stale/unavailable state without re-interpreting raw dicts in every
handler. It is deliberately separate from the server-mode counters.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

RosterState = Literal["current", "stale", "unavailable"]


@dataclass(frozen=True)
class GroupRosterView:
    """One authoritative roster snapshot and how current it is."""

    authority_cid: str
    authority_instance: str
    generation: int
    revision: int
    devices: Mapping[str, Mapping[str, Any]]
    self_cid: str
    received_at: float
    state: RosterState = "current"

    @classmethod
    def from_presence(
        cls,
        presence: Mapping[str, Any],
        *,
        self_cid: str = "",
        received_at: float = 0.0,
    ) -> GroupRosterView:
        raw = presence.get("devices")
        devices: dict[str, Mapping[str, Any]] = {}
        if isinstance(raw, list):
            for device in raw:
                if isinstance(device, Mapping) and device.get("cid"):
                    devices[str(device["cid"])] = device
        try:
            generation = int(presence.get("generation") or 0)
        except (TypeError, ValueError):
            generation = 0
        try:
            revision = int(presence.get("revision") or 0)
        except (TypeError, ValueError):
            revision = 0
        return cls(
            authority_cid=str(presence.get("authority_cid") or ""),
            authority_instance=str(presence.get("authority_instance") or ""),
            generation=generation,
            revision=revision,
            devices=devices,
            self_cid=self_cid,
            received_at=received_at,
        )

    @property
    def connected(self) -> int:
        return sum(1 for device in self.devices.values() if device.get("connection") == "connected")

    @property
    def known(self) -> int:
        return len(self.devices)

    @property
    def pending_inventory(self) -> bool:
        return any(
            device.get("connection") == "connected"
            and str(device.get("inventory") or "") == "pending"
            for device in self.devices.values()
        )

    def with_state(self, state: RosterState) -> GroupRosterView:
        return replace(self, state=state)
