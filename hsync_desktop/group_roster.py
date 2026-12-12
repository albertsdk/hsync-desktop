"""Typed view of the authoritative P2P group roster.

The server mode reports two integers (connected/total). The P2P mode receives a
snapshot with a serving stint, a generation and per-device axes. Keeping the
snapshot as the shared :class:`hsync_common.models.presence.GroupPresence` lets
the window render the roster and its current/stale/unavailable state without
re-implementing payload validation or the per-axis counts. It is deliberately
separate from the server-mode counters.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

from hsync_common.models.presence import DevicePresence, GroupPresence

RosterState = Literal["current", "stale", "unavailable"]


@dataclass(frozen=True)
class GroupRosterView:
    """One authoritative roster snapshot and how current it is."""

    presence: GroupPresence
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
        payload = dict(presence)
        # Older/partial snapshots omit the counters; they do not affect the
        # roster display, so normalise them before the shared contract check.
        payload.setdefault("generation", 0)
        payload.setdefault("revision", 0)
        payload.setdefault("updated_at", 0.0)
        return cls(
            presence=GroupPresence.from_payload(payload),
            self_cid=self_cid,
            received_at=received_at,
        )

    @property
    def authority_cid(self) -> str:
        return self.presence.authority_cid

    @property
    def authority_instance(self) -> str:
        return self.presence.authority_instance

    @property
    def generation(self) -> int:
        return self.presence.generation

    @property
    def revision(self) -> int:
        return self.presence.revision

    @property
    def devices(self) -> Mapping[str, DevicePresence]:
        return {device.cid: device for device in self.presence.devices}

    @property
    def connected(self) -> int:
        return self.presence.connected_count

    @property
    def known(self) -> int:
        return self.presence.known_count

    @property
    def pending_inventory(self) -> bool:
        return self.presence.indexing_count > 0

    def with_state(self, state: RosterState) -> GroupRosterView:
        return replace(self, state=state)
