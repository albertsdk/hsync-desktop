# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Build the portable command a user could run outside the desktop.

The desktop launches the client with pipe file descriptors (secrets, events
channel), which do not exist on another machine. This module instead derives a
runnable template from the current settings: the CLI arguments that carry only
settings (no ``--events-json-fd``/``--*-fd``), a dotenv file with the
``HSYNC_*`` values the client reads from the environment, and a placeholder for
the credential, loaded with the client's own ``--env-file`` option.

The credential is resolved with the engine's own ``load_secret`` +
``p2p_secret_mode`` only to choose the variable (a legacy short raw key is sent
as a passphrase, an unreadable entry is keyless); the value never enters the
returned template.

Consumers: ``hsync_desktop.main_window.actions.ActionsMixin._show_engine_command``
and ``hsync_desktop.engine_command_dialog``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QProcessEnvironment, QSettings

from hsync_desktop.crypto import load_secret
from hsync_desktop.engine.process import (
    KEYLESS_P2P_FLAG,
    apply_settings_env,
    p2p_secret_env_var,
    p2p_secret_mode,
)
from hsync_desktop.engine.secret_env import API_KEY_ENV_VAR, SECRET_PLACEHOLDERS
from hsync_desktop.shell_command import quote_command

ENV_FILE_NAME = "hsync.env"
_ENV_PREFIX = "HSYNC_"


@dataclass(frozen=True, slots=True)
class ManualCommand:
    """A command template and its dotenv file, both safe to copy."""

    command_line: str
    env_file: str
    keyless: bool
    secret_var: str


def build_manual_command(
    args: Sequence[str],
    settings: QSettings,
    *,
    program: str = "hsync",
    windows: bool | None = None,
) -> ManualCommand:
    """Return the portable command derived from *settings* and the CLI *args*.

    *args* must come from ``settings.cli_args.build_hsync_args``: it carries the
    settings-derived flags and never the desktop's transport options.
    """
    argv = list(args)
    mode = argv[0] if argv else ""

    env = QProcessEnvironment()
    apply_settings_env(env, settings)
    keys = env.keys() if hasattr(env, "keys") else []
    env_pairs = sorted((key, env.value(key)) for key in keys if key.startswith(_ENV_PREFIX))

    secret_var = ""
    keyless = False
    if mode == "server":
        secret_var = API_KEY_ENV_VAR
    elif mode == "p2p":
        # Resolve the credential exactly like the engine: a legacy short raw key
        # travels as a passphrase, and a missing/unreadable entry is keyless.
        # The value only selects the variable; it is never stored or rendered.
        p2p_key = load_secret("p2p/key", settings=settings)
        if p2p_key:
            stored_mode = str(settings.value("p2p/key_mode", "raw", str)) or "raw"
            secret_var = p2p_secret_env_var(p2p_secret_mode(p2p_key, stored_mode))
        else:
            keyless = True
            argv.append(KEYLESS_P2P_FLAG)

    lines = [f"{key}={value}" for key, value in env_pairs]
    if secret_var:
        lines.append(f'{secret_var}="{SECRET_PLACEHOLDERS[secret_var]}"')
    env_file = "\n".join(lines)

    argv += ["--env-file", ENV_FILE_NAME]
    return ManualCommand(
        command_line=quote_command(program, argv, windows=windows),
        env_file=env_file,
        keyless=keyless,
        secret_var=secret_var,
    )
