# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Tests for the engine launch snapshot used by the command dialog."""

from __future__ import annotations

import hsync_desktop.engine.launch_snapshot as snapshot_module
from hsync_desktop.engine.launch_snapshot import (
    REDACTED,
    SECRET_ENV_NAMES,
    LaunchSnapshot,
)
from hsync_desktop.engine.process import p2p_secret_env_var
from hsync_desktop.engine.transport import FD_VALUE_OPTIONS


class TestCapture:
    def test_keeps_only_hsync_pairs_sorted_and_redacts_secrets(self):
        snapshot = LaunchSnapshot.capture(
            "/opt/hsync",
            ["p2p", "-b", "shared"],
            {
                "PATH": "/usr/bin",
                "HSYNC_SERVER_URL": "https://srv.example",
                "HSYNC_P2P_PASSPHRASE": "sentinel-secret",
                "HSYNC_API_KEY": "api-secret",
                "HSYNC_NTP_HOSTS": "pool.ntp.org",
            },
            started_at=1234.5,
        )

        assert snapshot.env == (
            ("HSYNC_API_KEY", REDACTED),
            ("HSYNC_NTP_HOSTS", "pool.ntp.org"),
            ("HSYNC_P2P_PASSPHRASE", REDACTED),
            ("HSYNC_SERVER_URL", "https://srv.example"),
        )
        assert snapshot.started_at == 1234.5
        assert "sentinel-secret" not in snapshot.to_text()
        assert "api-secret" not in snapshot.to_text()

    def test_defaults_the_start_time_to_now(self, monkeypatch):
        monkeypatch.setattr(snapshot_module.time, "time", lambda: 42.0)

        snapshot = LaunchSnapshot.capture("hsync", ["p2p"], {})

        assert snapshot.started_at == 42.0

    def test_every_secret_env_name_is_covered(self):
        from hsync_desktop.engine.secret_env import SECRET_PLACEHOLDERS

        assert {
            "HSYNC_API_KEY",
            p2p_secret_env_var("passphrase"),
            p2p_secret_env_var("raw"),
        } == SECRET_ENV_NAMES
        assert set(SECRET_PLACEHOLDERS) == SECRET_ENV_NAMES


class TestRendering:
    def test_command_line_quotes_posix_paths(self):
        snapshot = LaunchSnapshot.capture("/opt/hsync", ["p2p", "-p", "/home/me/My Files"], {})

        line = snapshot.command_line(windows=False)

        assert "'/home/me/My Files'" in line
        assert line.startswith("/opt/hsync p2p")

    def test_command_line_uses_the_windows_quoting_rules(self):
        snapshot = LaunchSnapshot.capture(
            "C:\\Program Files\\HSYNC\\hsync.exe",
            ["p2p", "-p", "C:\\Users\\me\\My Files"],
            {},
        )

        line = snapshot.command_line(windows=True)

        assert line.startswith("& 'C:\\Program Files\\HSYNC\\hsync.exe'")
        assert "'-p'" in line
        assert "'C:\\Users\\me\\My Files'" in line

    def test_to_text_adds_the_environment_block(self):
        snapshot = LaunchSnapshot.capture(
            "hsync",
            ["p2p"],
            {"HSYNC_SERVER_URL": "https://srv.example", "HSYNC_API_KEY": "secret"},
            started_at=1.0,
        )

        text = snapshot.to_text()

        assert text.startswith(snapshot.command_line())
        assert "Environment:" in text
        assert "HSYNC_SERVER_URL=https://srv.example" in text
        assert f"HSYNC_API_KEY={REDACTED}" in text

    def test_to_text_omits_the_environment_block_when_empty(self):
        snapshot = LaunchSnapshot.capture("hsync", ["p2p"], {}, started_at=1.0)

        assert snapshot.to_text() == snapshot.command_line()

    def test_one_line_escapes_newlines_and_counts_the_environment(self):
        snapshot = LaunchSnapshot.capture(
            "hsync",
            ["p2p", "-p", "/tmp/a\nb"],
            {"HSYNC_SERVER_URL": "https://srv.example"},
            started_at=1.0,
        )

        line = snapshot.one_line()

        assert "\n" not in line
        assert "\\n" in line
        assert line.endswith("(env: 1)")


class TestVisibleArgs:
    """The rendering drops the options carrying the desktop's own descriptors."""

    ARGS = (
        "p2p",
        "-b",
        "shared",
        "-p",
        "/data",
        "--p2p-passphrase-fd",
        "7",
        "--p2p-key-fd",
        "9",
        "--api-key-fd",
        "11",
        "--events-json-fd",
        "13",
    )

    def test_the_recorded_argv_keeps_the_transport_options(self):
        snapshot = LaunchSnapshot.capture("hsync", self.ARGS, {}, started_at=1.0)

        assert snapshot.args == self.ARGS

    def test_the_rendering_omits_each_option_and_its_descriptor(self):
        snapshot = LaunchSnapshot.capture("hsync", self.ARGS, {}, started_at=1.0)

        assert snapshot.visible_args == ("p2p", "-b", "shared", "-p", "/data")
        for text in (snapshot.command_line(), snapshot.to_text(), snapshot.one_line()):
            for option in FD_VALUE_OPTIONS:
                assert option not in text
            for descriptor in ("7", "9", "11", "13"):
                assert descriptor not in text

    def test_a_public_flag_stays_visible(self):
        snapshot = LaunchSnapshot.capture(
            "hsync",
            ["p2p", "--allow-unauthenticated-p2p", "--events-json-fd", "5"],
            {},
            started_at=1.0,
        )

        assert snapshot.visible_args == ("p2p", "--allow-unauthenticated-p2p")
        assert "--allow-unauthenticated-p2p" in snapshot.command_line()
