# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Tests for the platform-specific command quoting used by the dialog."""

from __future__ import annotations

from hsync_desktop.shell_command import quote_command


class TestQuoteCommand:
    def test_posix_uses_shlex_join(self):
        line = quote_command("hsync", ["-p", "/tmp/a b"], windows=False)

        assert line == "hsync -p '/tmp/a b'"

    def test_powershell_single_quotes_every_argument(self):
        line = quote_command("hsync", ["-p", "C:\\Users\\me\\R&D"], windows=True)

        assert line == "hsync '-p' 'C:\\Users\\me\\R&D'"

    def test_powershell_doubles_embedded_single_quotes(self):
        line = quote_command("hsync", ["it's"], windows=True)

        assert line == "hsync 'it''s'"

    def test_powershell_uses_the_call_operator_for_a_quoted_program(self):
        line = quote_command("C:\\Program Files\\hsync.exe", ["p2p"], windows=True)

        assert line == "& 'C:\\Program Files\\hsync.exe' 'p2p'"

    def test_a_plain_program_name_stays_bare(self):
        assert quote_command("hsync", ["p2p"], windows=True) == "hsync 'p2p'"
