# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Isolated launch inputs for one engine run (temporary sharing).

The normal desktop run derives its environment from ``QSettings`` and the
credential store. A temporary share must not: its state is ephemeral, it has no
persistent key and its passphrase is generated for one session. An
:class:`EngineLaunchProfile` carries exactly the environment and secret that
run needs, so :meth:`hsync_desktop.engine.process.HsyncEngine.start` can start
the child without reading any desktop setting.

Consumers: ``hsync_desktop.main_window.temporary_share`` builds the profile from
a session; ``hsync_desktop.engine.process.HsyncEngine.start`` applies it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

__all__ = ["EngineLaunchProfile"]


@dataclass(frozen=True, slots=True)
class EngineLaunchProfile:
    """Environment and p2p secret for a profile-driven run.

    ``env`` replaces the inherited ``HSYNC_*`` variables (they are removed, then
    these are inserted). A temporary-share profile always carries a
    ``p2p_passphrase`` (the session key); when present it is delivered through
    the platform's secret transport and is never placed in ``repr``, argv or the
    log.
    """

    env: Mapping[str, str] = field(default_factory=dict)
    p2p_passphrase: str | None = field(default=None, repr=False)
