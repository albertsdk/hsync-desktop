# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Registry of the transport channels the desktop opens for the client.

Secrets and status events travel over the app's own file descriptors (POSIX) or,
for secrets only, the child environment (Windows). Each option below takes one
value: a descriptor of the desktop's process, meaningless outside the app — the
client declares them ``hidden``. Keeping the names in one module prevents the
transport (`hsync_desktop/engine/process.py`) and the rendering of a launch
(`hsync_desktop/engine/launch_snapshot.py`) from drifting apart.

Consumers: ``hsync_desktop.engine.process`` (builds the argv) and
``hsync_desktop.engine.launch_snapshot`` (leaves them out of what it renders).
"""

from __future__ import annotations

API_KEY_FD_OPTION = "--api-key-fd"
P2P_KEY_FD_OPTION = "--p2p-key-fd"
P2P_PASSPHRASE_FD_OPTION = "--p2p-passphrase-fd"
EVENTS_JSON_FD_OPTION = "--events-json-fd"

FD_VALUE_OPTIONS = frozenset(
    (API_KEY_FD_OPTION, P2P_KEY_FD_OPTION, P2P_PASSPHRASE_FD_OPTION, EVENTS_JSON_FD_OPTION)
)
