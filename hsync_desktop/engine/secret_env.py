# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Canonical names and display placeholders for the credential environment.

The transport (`hsync_desktop/engine/process.py`), the redaction of an actual
launch (`hsync_desktop/engine/launch_snapshot.py`) and the portable template
(`hsync_desktop/engine/manual_command.py`) all need the same set. Keeping it in
one module means a new or renamed secret variable cannot silently bypass
redaction or get the wrong placeholder.

Consumers: the three modules above; the coverage test in
``tests/test_engine_launch_snapshot.py``.
"""

from __future__ import annotations

API_KEY_ENV_VAR = "HSYNC_API_KEY"
P2P_PASSPHRASE_ENV_VAR = "HSYNC_P2P_PASSPHRASE"
# The client's raw group-key variable: the desktop never sends it, and removes
# an exported one from the child environment.
P2P_KEY_ENV_VAR = "HSYNC_P2P_KEY"

SECRET_PLACEHOLDERS = {
    API_KEY_ENV_VAR: "YOUR_API_KEY",
    P2P_PASSPHRASE_ENV_VAR: "YOUR_SHARED_PASSWORD",
}
SECRET_ENV_NAMES = frozenset(SECRET_PLACEHOLDERS)
