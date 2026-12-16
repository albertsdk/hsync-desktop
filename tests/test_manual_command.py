# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Tests for the portable engine command template."""

from __future__ import annotations

import pytest

import hsync_desktop.engine.manual_command as manual_module
from hsync_desktop.engine.manual_command import ENV_FILE_NAME, build_manual_command
from hsync_desktop.engine.process import KEYLESS_P2P_FLAG


class _Settings:
    """Minimal QSettings stand-in for ``apply_settings_env`` and key lookups."""

    def __init__(self, values: dict[str, object]) -> None:
        self._values = dict(values)

    def value(self, key, default=None, _value_type=None):
        return self._values.get(key, default)


SERVER_ARGS = ["server", "-b", "shared", "-p", "/data/shared"]
P2P_ARGS = ["p2p", "-b", "shared", "-p", "/data/shared"]
LONG_RAW_KEY = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(autouse=True)
def stored_secret(monkeypatch):
    """Resolve the credential without touching the OS keyring."""
    holder = {"value": ""}
    monkeypatch.setattr(manual_module, "load_secret", lambda *args, **kwargs: holder["value"])
    return holder


class TestBuildManualCommand:
    def test_server_template_carries_the_url_trust_and_api_key_placeholder(self):
        manual = build_manual_command(
            SERVER_ARGS,
            _Settings(
                {
                    "p2p/enabled": False,
                    "connection/server_url": "https://srv.example:9753",
                    "connection/server_trust": "strict",
                }
            ),
            windows=False,
        )

        assert "--env-file" in manual.command_line
        assert ENV_FILE_NAME in manual.command_line
        assert "HSYNC_SERVER_URL=https://srv.example:9753" in manual.env_file
        assert "HSYNC_SERVER_TRUST=strict" in manual.env_file
        assert 'HSYNC_API_KEY="YOUR_API_KEY"' in manual.env_file
        assert manual.secret_var == "HSYNC_API_KEY"
        assert not manual.keyless

    def test_p2p_passphrase_mode_uses_the_passphrase_placeholder(self, stored_secret):
        stored_secret["value"] = "correct horse battery staple"

        manual = build_manual_command(
            P2P_ARGS,
            _Settings({"p2p/enabled": True, "p2p/key_mode": "passphrase"}),
            windows=False,
        )

        assert 'HSYNC_P2P_PASSPHRASE="YOUR_SHARED_PASSWORD"' in manual.env_file
        assert "HSYNC_P2P_KEY=" not in manual.env_file
        assert manual.secret_var == "HSYNC_P2P_PASSPHRASE"

    def test_p2p_raw_mode_uses_the_group_key_placeholder(self, stored_secret):
        stored_secret["value"] = LONG_RAW_KEY

        manual = build_manual_command(
            P2P_ARGS,
            _Settings({"p2p/enabled": True, "p2p/key_mode": "raw"}),
            windows=False,
        )

        assert 'HSYNC_P2P_KEY="YOUR_GROUP_KEY"' in manual.env_file
        assert "HSYNC_P2P_PASSPHRASE=" not in manual.env_file
        assert manual.secret_var == "HSYNC_P2P_KEY"

    def test_a_short_legacy_raw_secret_is_sent_as_a_passphrase(self, stored_secret):
        stored_secret["value"] = "short but valid"

        manual = build_manual_command(
            P2P_ARGS,
            _Settings({"p2p/enabled": True, "p2p/key_mode": "raw"}),
            windows=False,
        )

        assert manual.secret_var == "HSYNC_P2P_PASSPHRASE"
        assert 'HSYNC_P2P_PASSPHRASE="YOUR_SHARED_PASSWORD"' in manual.env_file
        assert "HSYNC_P2P_KEY=" not in manual.env_file

    def test_an_unreadable_secret_is_keyless(self):
        manual = build_manual_command(
            P2P_ARGS,
            _Settings({"p2p/enabled": True, "p2p/key_mode": "passphrase"}),
            windows=False,
        )

        assert KEYLESS_P2P_FLAG in manual.command_line
        assert manual.keyless
        assert manual.secret_var == ""
        assert "HSYNC_P2P_PASSPHRASE" not in manual.env_file
        assert "HSYNC_P2P_KEY" not in manual.env_file

    def test_never_carries_the_desktop_transport_options(self):
        manual = build_manual_command(
            P2P_ARGS,
            _Settings({"p2p/enabled": True, "p2p/key_mode": "passphrase"}),
            windows=False,
        )

        assert "--events-json-fd" not in manual.command_line
        assert "events-json-fd" not in manual.command_line
        assert "-fd" not in manual.command_line
        assert KEYLESS_P2P_FLAG in manual.command_line

    def test_quotes_a_path_with_spaces(self):
        manual = build_manual_command(
            ["p2p", "-b", "shared", "-p", "/home/me/My Files"],
            _Settings({"p2p/enabled": True, "p2p/key_mode": "passphrase"}),
            windows=False,
        )

        assert "'/home/me/My Files'" in manual.command_line

    def test_uses_the_windows_quoting_rules_when_asked(self):
        manual = build_manual_command(
            ["p2p", "-b", "shared", "-p", "C:\\Users\\me\\R&D"],
            _Settings({"p2p/enabled": True, "p2p/key_mode": "passphrase"}),
            windows=True,
        )

        assert manual.command_line.startswith("hsync ")
        assert "'C:\\Users\\me\\R&D'" in manual.command_line
