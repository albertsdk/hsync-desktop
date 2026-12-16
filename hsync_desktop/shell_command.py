# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Quote a command line for display, in the form of the host shell.

This is presentation-only: the text is meant to be shown or copied, never
executed by the desktop. On POSIX the form is ``shlex.join`` (copy-pasteable into
a POSIX shell). On Windows it is PowerShell syntax: every argument is single
quoted, with an embedded ``'`` doubled, and a program that needs quoting is
prefixed with the call operator ``&``. ``subprocess.list2cmdline`` is deliberately
not used: it quotes for ``CreateProcess``, not for ``cmd.exe``/PowerShell, so a
path containing ``&`` would split into a second command.

Callers that must be deterministic in tests pass ``windows`` explicitly instead
of relying on the host platform.
"""

from __future__ import annotations

import re
import shlex
import sys
from collections.abc import Sequence

_IS_WINDOWS = sys.platform == "win32"
# A bare PowerShell command name: no whitespace or shell metacharacter. A path
# that needs quoting becomes a string expression, so it takes the call operator.
_SAFE_POWERSHELL_PROGRAM = re.compile(r"^[A-Za-z0-9_.:\\/-]+$")


def _quote_powershell(token: str) -> str:
    """Return *token* as a PowerShell single-quoted string (no expansion)."""
    return "'" + token.replace("'", "''") + "'"


def quote_command(program: str, args: Sequence[str], *, windows: bool | None = None) -> str:
    """Return *program* and *args* as one shell-quoted command string."""
    if windows is None:
        windows = _IS_WINDOWS
    if not windows:
        return shlex.join([program, *args])
    quoted_program = _quote_powershell(program)
    program_repr = program if _SAFE_POWERSHELL_PROGRAM.fullmatch(program) else f"& {quoted_program}"
    return " ".join([program_repr, *(_quote_powershell(arg) for arg in args)])
