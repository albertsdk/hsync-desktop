# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.settings.cli_args p2p argument emission.

These tests cover the contract between the desktop settings UI and the
``hsync`` CLI binary, including the one-shot / continuous sync alignment
across all clients (CLI, Desktop, Android): ``--once`` is the single
one-shot selector emitted when continuous sync is disabled.
"""

from __future__ import annotations

import os
import stat
from typing import Any
from unittest.mock import patch

import pytest


class _FakeQSettings:
    """Minimal QSettings stand-in driven by a plain dict."""

    def __init__(self, values: dict[str, Any]) -> None:
        self._values = values

    def value(self, key: str, default: Any = None, type_: Any = None) -> Any:
        # QSettings(key, default, type) coerces to *type_*; for our tests the
        # stored value already has the right Python type, so just return it.
        return self._values.get(key, default)

    def contains(self, key: str) -> bool:
        return key in self._values


def _build_args(values: dict[str, Any], local_path: str = "") -> list[str]:
    """Run build_hsync_args with QSettings backed by *values*.

    *local_path* is empty by default so that the path validation branch is
    skipped (we are only interested in the p2p section).
    """
    from hsync_desktop.settings import cli_args

    with (
        patch.object(cli_args, "app_settings", lambda *a, **kw: _FakeQSettings(values)),
        patch.object(cli_args, "get_bandwidth_limits", return_value=(None, None)),
    ):
        return cli_args.build_hsync_args(local_path=local_path)


class TestContinuousMapping:
    """Continuous mode is the client default: no -w exists anymore."""

    def test_continuous_default_emits_no_flag(self):
        """sync/continuous True (default) must not emit any mode flag."""
        args = _build_args({"sync/continuous": True})

        assert "-w" not in args
        assert "--once" not in args

    def test_continuous_false_emits_once(self):
        """sync/continuous False maps to the one-shot --once flag."""
        args = _build_args({"sync/continuous": False})

        assert "--once" in args
        assert "-w" not in args


class TestSimulationMode:
    """Simulation Mode is a preview-only one-shot, never a waiting session."""

    def test_simulation_forces_dry_run_and_one_shot(self):
        args = _build_args({"sync/continuous": True, "sync/dry_run": True})

        assert "-n" in args
        assert args.count("--once") == 1

    def test_simulation_does_not_duplicate_once(self):
        args = _build_args({"sync/continuous": False, "sync/dry_run": True})

        assert args.count("--once") == 1
        assert "-n" in args

    def test_simulation_off_keeps_the_continuous_session(self):
        args = _build_args({"sync/continuous": True, "sync/dry_run": False})

        assert "--once" not in args
        assert "-n" not in args


class TestP2PSectionConsistency:
    """Cross-flag consistency of the p2p argument block."""

    def test_p2p_block_emits_expected_flags_when_fully_enabled(self):
        """A fully populated p2p config produces all expected flags exactly once."""
        args = _build_args(
            {
                "p2p/enabled": True,
                "p2p/port": 9000,
                "p2p/rendezvous_timeout": 15,
                "p2p/group": "test-group",
                "sync/continuous": False,  # emits --once
                "p2p/prefer_master": True,  # emits --prefer-master
            }
        )

        # Each p2p flag appears exactly once.
        for flag in (
            "p2p",
            "--listen-port",
            "--peer-rendezvous-timeout",
            "--group",
            "--once",
            "--prefer-master",
        ):
            assert args.count(flag) == 1, f"Expected exactly one occurrence of {flag}"

        # Argument values follow their flag.
        assert args[args.index("--listen-port") + 1] == "9000"
        assert args[args.index("--peer-rendezvous-timeout") + 1] == "15"
        assert args[args.index("--group") + 1] == "test-group"

    def test_a_filtered_share_never_prefers_the_primary_role(self):
        """The client refuses --prefer-master together with --subdir."""
        args = _build_args(
            {"p2p/enabled": True, "p2p/prefer_master": True, "sync/filter_path": "docs"}
        )

        assert args[args.index("--subdir") + 1] == "docs"
        assert "--prefer-master" not in args

    def test_one_shot_and_prefer_master_are_independent(self):
        """The --once and --prefer-master flags do not influence each other."""
        # one-shot enabled, prefer_master off
        args_a = _build_args(
            {"p2p/enabled": True, "sync/continuous": False, "p2p/prefer_master": False}
        )
        assert "--once" in args_a
        assert "--prefer-master" not in args_a

        # continuous enabled, prefer_master on
        args_b = _build_args(
            {"p2p/enabled": True, "sync/continuous": True, "p2p/prefer_master": True}
        )
        assert "--once" not in args_b
        assert "--prefer-master" in args_b


class TestP2PGroupOptional:
    """An empty p2p group means "no group", not "resurrect a group name".

    The client's ``--group`` is optional and the group is a strict partition key
    (peers without a group match only other peers without one), so clearing the
    field must stop emitting a group; only a missing key falls back to the
    default group the UI seeds on a fresh install.
    """

    def test_empty_group_omits_the_flag(self):
        args = _build_args({"p2p/enabled": True, "p2p/group": ""})

        assert "--group" not in args

    def test_whitespace_only_group_omits_the_flag(self):
        args = _build_args({"p2p/enabled": True, "p2p/group": "   "})

        assert "--group" not in args

    def test_missing_key_falls_back_to_the_default_group(self):
        args = _build_args({"p2p/enabled": True})

        assert args[args.index("--group") + 1] == "my-group"

    def test_valid_group_is_passed_through_and_stripped(self):
        args = _build_args({"p2p/enabled": True, "p2p/group": "  team-a  "})

        assert args[args.index("--group") + 1] == "team-a"

    def test_group_is_not_emitted_in_server_mode(self):
        args = _build_args({"p2p/enabled": False, "p2p/group": "team-a"})

        assert "--group" not in args


class TestNeverMasterFlag:
    """Coverage for the --never-master user-facing setting."""

    def test_never_master_default_omits_flag(self):
        """With p2p enabled and never_master left at default, no flag is emitted."""
        args = _build_args({"p2p/enabled": True})

        assert "--never-master" not in args

    def test_never_master_false_omits_flag(self):
        """Explicit never_master=False must not emit --never-master."""
        args = _build_args({"p2p/enabled": True, "p2p/never_master": False})

        assert "--never-master" not in args

    def test_never_master_true_emits_flag(self):
        """Explicit never_master=True must emit --never-master exactly once."""
        args = _build_args({"p2p/enabled": True, "p2p/never_master": True})

        assert args.count("--never-master") == 1

    def test_never_master_flag_not_emitted_when_p2p_disabled(self):
        """p2p disabled: never-master flag must be skipped with the rest of the block."""
        args = _build_args({"p2p/enabled": False, "p2p/never_master": True})

        assert args[0] == "server"
        assert "--never-master" not in args


class TestP2PTrustFlag:
    """Coverage for the --p2p-trust (new-primary trust policy) setting."""

    def test_default_emits_auto(self):
        """With p2p enabled and no stored policy the GUI default (auto) is sent."""
        args = _build_args({"p2p/enabled": True})

        assert args[args.index("--p2p-trust") + 1] == "auto"

    def test_explicit_policies_are_emitted(self):
        """Each supported policy is forwarded exactly once, unchanged."""
        for policy in ("auto", "ask", "strict"):
            args = _build_args({"p2p/enabled": True, "p2p/trust": policy})

            assert args.count("--p2p-trust") == 1
            assert args[args.index("--p2p-trust") + 1] == policy

    def test_unsupported_policies_fall_back_to_auto(self):
        """A value the master check does not accept falls back to the default."""
        for policy in ("chain", "accept-new", "bogus"):
            args = _build_args({"p2p/enabled": True, "p2p/trust": policy})

            assert args[args.index("--p2p-trust") + 1] == "auto"

    def test_flag_not_emitted_when_p2p_disabled(self):
        """p2p disabled: the trust policy is skipped with the rest of the block."""
        args = _build_args({"p2p/enabled": False, "p2p/trust": "strict"})

        assert args[0] == "server"
        assert "--p2p-trust" not in args


class TestRendezvousTransportFlag:
    """Coverage for --rendezvous-transport (RFC 8305 dual-transport selector)."""

    def test_default_emits_auto(self):
        """With p2p enabled and no stored value the shared default (auto) is sent."""
        args = _build_args({"p2p/enabled": True})

        assert args[args.index("--rendezvous-transport") + 1] == "auto"

    def test_explicit_transports_are_emitted(self):
        """Each supported transport is forwarded exactly once, unchanged."""
        for transport in ("auto", "quic", "tcp"):
            args = _build_args({"p2p/enabled": True, "p2p/rendezvous_transport": transport})

            assert args.count("--rendezvous-transport") == 1
            assert args[args.index("--rendezvous-transport") + 1] == transport

    def test_unknown_stored_value_falls_back_to_default(self):
        """A hand-edited value outside the shared vocabulary is never forwarded."""
        args = _build_args({"p2p/enabled": True, "p2p/rendezvous_transport": "sctp"})

        assert args[args.index("--rendezvous-transport") + 1] == "auto"

    def test_flag_not_emitted_when_p2p_disabled(self):
        """p2p disabled: the transport is skipped with the rest of the block."""
        args = _build_args({"p2p/enabled": False, "p2p/rendezvous_transport": "tcp"})

        assert args[0] == "server"
        assert "--rendezvous-transport" not in args


class TestPeriodicFullCheckFlag:
    """``-i`` is always explicit: "Disabled" must really disable the check."""

    def test_the_default_is_the_engine_default(self):
        from hsync_common import defaults

        args = _build_args({})

        assert args[args.index("-i") + 1] == str(defaults.RESYNC_DEFAULT)

    def test_zero_is_forwarded_as_an_explicit_disable(self):
        """Omitting the flag would let the client fall back to its 300 s default."""
        args = _build_args({"sync/resync": 0})

        assert args[args.index("-i") + 1] == "0"

    def test_a_short_interval_snaps_to_the_floor(self):
        from hsync_common import defaults

        args = _build_args({"sync/resync": 5})

        assert args[args.index("-i") + 1] == str(defaults.RESYNC_MIN)


class TestIgnorePatterns:
    """Coverage for --ignore-pattern emission."""

    def test_ignore_patterns_default_omits_flag(self):
        """Empty/missing ignore patterns must not emit --ignore-pattern."""
        args = _build_args({})

        assert "--ignore-pattern" not in args

    def test_ignore_patterns_empty_string_omits_flag(self):
        """Whitespace-only patterns must not emit --ignore-pattern."""
        args = _build_args({"sync/ignore_patterns": "   "})

        assert "--ignore-pattern" not in args

    def test_ignore_patterns_value_emits_flag(self):
        """A non-empty patterns string is emitted as repeated --ignore-pattern flags."""
        args = _build_args({"sync/ignore_patterns": "*.log,/build/,/dist/"})

        assert args.count("--ignore-pattern") == 3
        values = [args[i + 1] for i, a in enumerate(args) if a == "--ignore-pattern"]
        assert values == ["*.log", "/build/", "/dist/"]


class TestMaxDownloadSizeFlag:
    """--max-inbound-size passthrough (absolute anti-bomb cap)."""

    def test_default_value_emitted(self):
        """Without a stored value the desktop default (10 GB) is passed."""
        args = _build_args({})

        idx = args.index("--max-inbound-size")
        assert args[idx + 1] == "10240"

    def test_stored_value_emitted(self):
        args = _build_args({"sync/max_inbound_size": 51200})

        idx = args.index("--max-inbound-size")
        assert args[idx + 1] == "51200"

    def test_value_clamped_to_valid_range(self):
        args = _build_args({"sync/max_inbound_size": 99_000_000})

        idx = args.index("--max-inbound-size")
        assert args[idx + 1] == "10000000"


class TestServerUrlViaEnvOnly:
    """The server endpoint is env-only: the client CLI takes the bare host and
    has no URL flag, so a stored server_url must never hit the command line
    (engine.apply_settings_env exports it as HSYNC_SERVER_URL instead)."""

    def test_server_mode_emits_no_url_flag(self):
        """p2p disabled + stored URL: neither the URL nor any -s/--server flag
        is emitted (the endpoint travels via HSYNC_SERVER_URL)."""
        args = _build_args(
            {
                "p2p/enabled": False,
                "connection/server_url": "https://hsync.example.com:9753",
            }
        )

        assert args[0] == "server"
        assert "https://hsync.example.com:9753" not in args

    def test_zero_means_disabled_and_is_emitted(self):
        args = _build_args({"sync/max_inbound_size": 0})

        idx = args.index("--max-inbound-size")
        assert args[idx + 1] == "0"


class TestDeletionPolicyEmission:
    """The policy always reaches the engine, with a safe fallback."""

    def test_default_policy_is_emitted_explicitly(self):
        args = _build_args({})

        idx = args.index("--deletion-policy")
        assert args[idx + 1] == "propagate"

    def test_keep_policy_is_emitted(self):
        args = _build_args({"sync/deletion_policy": "keep"})

        idx = args.index("--deletion-policy")
        assert args[idx + 1] == "keep"

    def test_unknown_stored_value_falls_back_to_the_default(self):
        args = _build_args({"sync/deletion_policy": "nope"})

        idx = args.index("--deletion-policy")
        assert args[idx + 1] == "propagate"

    def test_get_deletion_policy_reads_the_setting(self):
        from hsync_desktop.settings import cli_args

        with patch.object(
            cli_args,
            "app_settings",
            lambda *a, **kw: _FakeQSettings({"sync/deletion_policy": "keep"}),
        ):
            assert cli_args.get_deletion_policy() == "keep"

    def test_get_deletion_policy_defaults_when_unset(self):
        from hsync_desktop.settings import cli_args

        with patch.object(cli_args, "app_settings", lambda *a, **kw: _FakeQSettings({})):
            assert cli_args.get_deletion_policy() == "propagate"


class TestClientCapabilitiesParity:
    """Every long flag the desktop emits must be advertised by hsync-client.

    Guards the ``--allow-deletions``-style drift: a flag removed or renamed
    in hsync-client must fail here before it fails at runtime with exit 2.
    The advertised sets mirror ``hsync p2p --help`` / ``hsync server --help``
    (client 1.0.3); short flags (``-b -p -i -n -v``) and trust-subcommand
    flags (``--json``) are asserted by shape, not by membership.
    """

    _P2P_ADVERTISED = frozenset(
        {
            "--allow-deletions",
            "--allow-unauthenticated-p2p",
            "--allow-unauthenticated-writes",
            "--rendezvous-server-fingerprint",
            "--rendezvous-server-tofu",
            "--rendezvous-server-trust",
            "--rendezvous-transport",
            "--bucket",
            "--ca-cert",
            "--delta-min-file-size",
            "--delta-min-file-size-p2p",
            "--peer-rendezvous-timeout",
            "--dry-run",
            "--env-file",
            "--events-json-fd",
            "--prefer-master",
            "--group",
            "--http-timeout",
            "--deletion-policy",
            "--ignore-pattern",
            "--insecure",
            "--interval",
            "--limit-download",
            "--limit-upload",
            "--listen-port",
            "--log-file",
            "--mass-delete-guard",
            "--mass-delete-percent",
            "--mass-delete-threshold",
            "--max-concurrent-transfers",
            "--max-inbound-size",
            "--max-wait-timeout",
            "--min-free-disk-space",
            "--never-master",
            "--p2p-trust",
            "--no-autotune",
            "--color",
            "--no-compression",
            "--no-delta",
            "--no-mass-delete-guard",
            "--no-serve-peer-blocks",
            "--no-fetch-from-peers",
            "--no-publish-inventory",
            "--once",
            "--path",
            "--port",
            "--quiet",
            "--retry-delay",
            "--stability-delay",
            "--subdir",
            "--sync-direction",
            "--map-data-port",
            "--no-mdns",
            "--verbose",
        }
    )

    _SERVER_ADVERTISED = frozenset(
        {
            "--allow-deletions",
            "--api-key-fd",
            "--bucket",
            "--ca-cert",
            "--delta-min-file-size",
            "--delta-min-file-size-p2p",
            "--dry-run",
            "--env-file",
            "--events-json-fd",
            "--http-timeout",
            "--deletion-policy",
            "--ignore-pattern",
            "--insecure",
            "--interval",
            "--limit-download",
            "--limit-upload",
            "--log-file",
            "--mass-delete-guard",
            "--mass-delete-percent",
            "--mass-delete-threshold",
            "--max-concurrent-transfers",
            "--max-inbound-size",
            "--max-wait-timeout",
            "--min-free-disk-space",
            "--no-autotune",
            "--color",
            "--no-compression",
            "--no-delta",
            "--no-mass-delete-guard",
            "--once",
            "--path",
            "--port",
            "--quiet",
            "--retry-delay",
            "--server-fingerprint",
            "--server-tofu",
            "--server-trust",
            "--stability-delay",
            "--subdir",
            "--sync-direction",
            "--verbose",
        }
    )

    _ENGINE_P2P_FLAGS = (
        "--p2p-key-fd",
        "--allow-unauthenticated-p2p",
        "--events-json-fd",
    )

    _ENGINE_SERVER_FLAGS = ("--api-key-fd", "--events-json-fd")

    _SHORT_OR_EXTERNAL = frozenset({"-b", "-p", "-i", "-n", "-v", "--json"})

    def test_p2p_args_are_advertised(self):
        args = _build_args({"p2p/enabled": True})
        long_flags = {
            a.split("=", 1)[0]
            for a in args
            if a.startswith("--") and a not in self._SHORT_OR_EXTERNAL
        }
        assert long_flags <= self._P2P_ADVERTISED | frozenset(self._ENGINE_P2P_FLAGS)

    def test_server_args_are_advertised(self):
        args = _build_args({"p2p/enabled": False})
        long_flags = {
            a.split("=", 1)[0]
            for a in args
            if a.startswith("--") and a not in self._SHORT_OR_EXTERNAL
        }
        assert long_flags <= self._SERVER_ADVERTISED | frozenset(self._ENGINE_SERVER_FLAGS)

    def test_gated_map_data_port_flag_matches_client(self):
        assert "--map-data-port" in self._P2P_ADVERTISED
        assert "--no-map-data-port" not in self._P2P_ADVERTISED


class TestClientPaletteFlag:
    """The panel renders the client's own palette, so the flag is always sent."""

    def test_color_always_is_passed_to_the_engine(self):
        args = _build_args({})

        assert "--color=always" in args
        assert "--no-color" not in args


class TestDefaultMode:
    """A fresh install (no stored p2p/enabled) starts in p2p mode."""

    def test_p2p_is_the_default_subcommand(self):
        assert _build_args({})[0] == "p2p"

    def test_stored_server_mode_is_honoured(self):
        assert _build_args({"p2p/enabled": False})[0] == "server"


@pytest.mark.skipif(os.name != "posix", reason="0600 enforcement is POSIX-only")
class TestSecureConfigFile:
    """Coverage for secure_config_file() (QSettings world-readable hardening)."""

    def test_secure_config_file_restricts_to_owner_only(self, qapp, tmp_path, monkeypatch):
        """After secure_config_file() the settings file is mode 0600."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.settings import cli_args

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        store.setValue("probe", "value")
        store.sync()
        path = store.fileName()
        assert path and os.path.exists(path)
        # secure_config_file() opens the app's own store: hand it this file.
        monkeypatch.setattr(cli_args, "app_settings", lambda *a, **k: store)
        # Simulate the umask-derived world-readable default.
        os.chmod(path, 0o644)

        cli_args.secure_config_file()

        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
