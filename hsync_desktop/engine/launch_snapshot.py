# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Display model for the exact engine invocation the desktop launched.

``HsyncEngine.start`` captures a :class:`LaunchSnapshot` after the final argv is
assembled and the child environment is fixed, so the Help → "Engine command…"
dialog can show what actually ran instead of a reconstruction. Only the
``HSYNC_*`` variables the engine owns are kept; secret-bearing names are
redacted by name and their values never enter the snapshot.

The rendering leaves out the transport options
(``hsync_desktop/engine/transport.py::FD_VALUE_OPTIONS``): their values are file
descriptors of the desktop's own process, so they mean nothing outside the app.

Consumers: ``hsync_desktop.engine.process.HsyncEngine.start`` (capture),
``hsync_desktop.engine_command_dialog`` (render).
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from hsync_desktop.engine.secret_env import SECRET_ENV_NAMES
from hsync_desktop.engine.transport import EXIT_ON_STDIN_EOF_FLAG, FD_VALUE_OPTIONS
from hsync_desktop.shell_command import quote_command

REDACTED = "****"
_ENV_PREFIX = "HSYNC_"


def _visible_args(args: Sequence[str]) -> tuple[str, ...]:
    """Drop the app's own transport options and the descriptor after each one."""
    visible: list[str] = []
    skip_value = False
    for arg in args:
        if skip_value:
            skip_value = False
            continue
        if arg == EXIT_ON_STDIN_EOF_FLAG:
            continue
        if arg in FD_VALUE_OPTIONS:
            skip_value = True
            continue
        visible.append(arg)
    return tuple(visible)


@dataclass(frozen=True, slots=True)
class LaunchSnapshot:
    """The argv and environment a run was started with.

    ``args`` is the final list handed to ``QProcess.start``, including the
    ``--events-json-fd``/``--*-fd`` transport options the desktop appends;
    ``visible_args`` drops those, which is what the rendering shows. ``env``
    holds only ``HSYNC_*`` pairs, sorted, with secret values replaced by
    :data:`REDACTED`. ``started_at`` is the epoch second of the capture.
    """

    program: str
    args: tuple[str, ...]
    env: tuple[tuple[str, str], ...]
    started_at: float

    @classmethod
    def capture(
        cls,
        program: str,
        args: Sequence[str],
        env: Mapping[str, str],
        *,
        started_at: float | None = None,
    ) -> LaunchSnapshot:
        """Build a snapshot from the child's final argv and environment."""
        pairs = tuple(
            sorted(
                (key, REDACTED if key in SECRET_ENV_NAMES else value)
                for key, value in env.items()
                if key.startswith(_ENV_PREFIX)
            )
        )
        return cls(
            program=program,
            args=tuple(args),
            env=pairs,
            started_at=time.time() if started_at is None else started_at,
        )

    @property
    def visible_args(self) -> tuple[str, ...]:
        """The argv as rendered: without the desktop's transport options."""
        return _visible_args(self.args)

    def command_line(self, *, windows: bool | None = None) -> str:
        """The visible argv as one shell-quoted line (POSIX or Windows form)."""
        return quote_command(self.program, self.visible_args, windows=windows)

    def environment_block(self) -> str:
        """The ``NAME=value`` lines, empty when the run inherited no ``HSYNC_*``."""
        return "\n".join(f"{key}={value}" for key, value in self.env)

    def to_text(self) -> str:
        """The command followed by its environment, as shown in the dialog."""
        text = self.command_line()
        if self.env:
            text = f"{text}\n\nEnvironment:\n{self.environment_block()}"
        return text

    def one_line(self) -> str:
        """One log-record line: the command with CR/LF escaped and an env count."""
        line = self.command_line().replace("\r", "\\r").replace("\n", "\\n")
        if self.env:
            line = f"{line} (env: {len(self.env)})"
        return line
