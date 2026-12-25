# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the Advanced-tab CLI emission (engine tuning knobs).

These pin the contract between the Advanced settings tab and the ``hsync`` CLI:
values matching the client default are omitted so the engine keeps its own
default/auto behaviour, and the mass-deletion thresholds are always clamped.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest


class _FakeQSettings:
    """Minimal QSettings stand-in driven by a plain dict."""

    def __init__(self, values: dict[str, Any]) -> None:
        self._values = values

    def value(self, key: str, default: Any = None, type_: Any = None) -> Any:
        return self._values.get(key, default)

    def contains(self, key: str) -> bool:
        return key in self._values

    def setValue(self, key: str, value: Any) -> None:
        self._values[key] = value

    def remove(self, key: str) -> None:
        self._values.pop(key, None)

    def sync(self) -> None:
        pass


def _build_args(values: dict[str, Any], *, p2p: bool = False) -> list[str]:
    from hsync_desktop.settings import cli_args

    vals = dict(values)
    vals.setdefault("p2p/enabled", p2p)
    with (
        patch.object(cli_args, "app_settings", lambda *a, **kw: _FakeQSettings(vals)),
        patch.object(cli_args, "get_bandwidth_limits", return_value=(None, None)),
    ):
        return cli_args.build_hsync_args(local_path="")


def _value_after(args: list[str], flag: str) -> str | None:
    """Return the value following *flag*, or None when the flag is absent."""
    if flag not in args:
        return None
    return args[args.index(flag) + 1]


class TestDefaults:
    """Client-matching defaults are omitted from the CLI."""

    def test_defaults_omit_tuning_flags(self):
        args = _build_args({})
        for flag in (
            "--no-autotune",
            "--max-concurrent-transfers",
            "--no-delta",
            "--delta-min-file-size",
            "--delta-min-file-size-p2p",
            "--no-mass-delete-guard",
        ):
            assert flag not in args

    def test_guard_thresholds_are_always_sent(self):
        args = _build_args({})
        assert _value_after(args, "--mass-delete-threshold") == "50"
        assert _value_after(args, "--mass-delete-percent") == "50"


class TestPerformance:
    def test_autotune_off_emits_no_autotune(self):
        assert "--no-autotune" in _build_args({"advanced/autotune": False})

    def test_max_concurrent_only_when_set(self):
        args = _build_args({"advanced/max_concurrent_transfers": 3})
        assert _value_after(args, "--max-concurrent-transfers") == "3"
        assert "--max-concurrent-transfers" not in _build_args(
            {"advanced/max_concurrent_transfers": 0}
        )

    def test_max_concurrent_is_clamped(self):
        assert (
            _value_after(
                _build_args({"advanced/max_concurrent_transfers": 99}), "--max-concurrent-transfers"
            )
            == "20"
        )


class TestEarlyTransfer:
    def test_off_by_default(self):
        assert "--early-transfer" not in _build_args({})

    def test_on_emits_the_flag(self):
        assert "--early-transfer" in _build_args({"advanced/early_transfer": True})


class TestDelta:
    def test_delta_off_emits_no_delta(self):
        assert "--no-delta" in _build_args({"advanced/delta_enabled": False})

    def test_delta_min_sizes_are_kb_to_bytes(self):
        args = _build_args(
            {
                "advanced/delta_min_file_size_kb": 512,
                "advanced/delta_min_file_size_p2p_kb": 2048,
            }
        )
        assert _value_after(args, "--delta-min-file-size") == str(512 * 1024)
        assert _value_after(args, "--delta-min-file-size-p2p") == str(2048 * 1024)

    def test_delta_min_default_size_is_omitted(self):
        args = _build_args({"advanced/delta_min_file_size_kb": 256})
        assert "--delta-min-file-size" not in args


class TestDeletionProtection:
    def test_guard_off_emits_no_mass_delete_guard(self):
        assert "--no-mass-delete-guard" in _build_args({"advanced/mass_delete_guard": False})

    def test_thresholds_are_clamped(self):
        args = _build_args(
            {
                "advanced/mass_delete_threshold": 9_999_999,
                "advanced/mass_delete_percent": 200,
            }
        )
        assert _value_after(args, "--mass-delete-threshold") == "1000000"
        assert _value_after(args, "--mass-delete-percent") == "100"

    def test_zero_disables_a_rule(self):
        args = _build_args({"advanced/mass_delete_threshold": 0})
        assert _value_after(args, "--mass-delete-threshold") == "0"


class TestPeerRoles:
    @pytest.mark.parametrize(
        ("key", "flag"),
        [
            ("p2p/serve_blocks", "--no-serve-peer-blocks"),
            ("p2p/fetch_from_peers", "--no-fetch-from-peers"),
            ("p2p/publish_inventory", "--no-publish-inventory"),
        ],
    )
    def test_each_role_off_emits_its_own_flag_in_p2p(self, key, flag):
        assert flag in _build_args({key: False}, p2p=True)

    def test_one_role_off_leaves_the_others_alone(self):
        args = _build_args({"p2p/serve_blocks": False}, p2p=True)
        assert "--no-serve-peer-blocks" in args
        assert "--no-fetch-from-peers" not in args
        assert "--no-publish-inventory" not in args

    @pytest.mark.parametrize(
        ("key", "flag"),
        [
            ("p2p/serve_blocks", "--no-serve-peer-blocks"),
            ("p2p/fetch_from_peers", "--no-fetch-from-peers"),
            ("p2p/publish_inventory", "--no-publish-inventory"),
        ],
    )
    def test_a_role_flag_is_absent_when_on(self, key, flag):
        assert flag not in _build_args({key: True}, p2p=True)

    @pytest.mark.parametrize(
        "flag", ["--no-serve-peer-blocks", "--no-fetch-from-peers", "--no-publish-inventory"]
    )
    def test_a_role_flag_is_not_emitted_in_server_mode(self, flag):
        args = _build_args(
            {
                "p2p/serve_blocks": False,
                "p2p/fetch_from_peers": False,
                "p2p/publish_inventory": False,
            },
            p2p=False,
        )
        assert flag not in args


class TestNoMdns:
    def test_no_mdns_on_emits_flag_in_p2p(self):
        args = _build_args(
            {"p2p/no_mdns": True, "p2p/rendezvous_server_endpoints": "rdv.example.net"},
            p2p=True,
        )
        assert "--no-mdns" in args

    def test_no_mdns_flag_absent_when_off(self):
        args = _build_args(
            {"p2p/no_mdns": False, "p2p/rendezvous_server_endpoints": "rdv.example.net"},
            p2p=True,
        )
        assert "--no-mdns" not in args

    def test_no_mdns_flag_not_emitted_in_server_mode(self):
        args = _build_args(
            {"p2p/no_mdns": True, "p2p/rendezvous_server_endpoints": "rdv.example.net"},
            p2p=False,
        )
        assert "--no-mdns" not in args

    def test_no_mdns_flag_absent_without_a_discovery_server(self):
        """The client refuses --no-mdns with no discovery server, so never emit it."""
        assert "--no-mdns" not in _build_args({"p2p/no_mdns": True}, p2p=True)


class TestBandwidthClamp:
    """Bandwidth limits are clamped to the client's [1 KB/s, 100 MB/s] range."""

    def test_save_clamps_above_the_engine_maximum(self):
        from hsync_desktop.config import BANDWIDTH_MAX_MBPS
        from hsync_desktop.settings import cli_args

        values: dict[str, Any] = {}
        with patch.object(cli_args, "app_settings", lambda *a, **k: _FakeQSettings(values)):
            cli_args.save_bandwidth_limits(1000.0, 5.0)
        assert values["network/bandwidth_upload"] == BANDWIDTH_MAX_MBPS
        assert values["network/bandwidth_download"] == 5.0

    def test_read_clamps_an_out_of_range_value(self):
        from hsync_desktop.config import BANDWIDTH_MAX_BPS
        from hsync_desktop.settings import cli_args

        values = {"network/bandwidth_upload": 1000.0, "network/bandwidth_download": 5.0}
        with patch.object(cli_args, "app_settings", lambda *a, **k: _FakeQSettings(values)):
            upload, download = cli_args.get_bandwidth_limits()
        assert upload == BANDWIDTH_MAX_BPS
        assert download == 5 * 1024 * 1024

    def test_a_corrupt_stored_cap_is_dropped_and_the_other_kept(self):
        from hsync_desktop.settings import cli_args

        values = {"network/bandwidth_upload": "fast", "network/bandwidth_download": 5.0}
        with patch.object(cli_args, "app_settings", lambda *a, **k: _FakeQSettings(values)):
            upload, download = cli_args.get_bandwidth_limits()
        assert upload is None
        assert download == 5 * 1024 * 1024
        assert "network/bandwidth_upload" not in values

    def test_saving_none_removes_the_cap(self):
        from hsync_desktop.settings import cli_args

        values: dict[str, Any] = {
            "network/bandwidth_upload": 2.0,
            "network/bandwidth_download": 3.0,
        }
        with patch.object(cli_args, "app_settings", lambda *a, **k: _FakeQSettings(values)):
            cli_args.save_bandwidth_limits(None, 4.0)
        assert "network/bandwidth_upload" not in values
        assert values["network/bandwidth_download"] == 4.0


class TestTunableBounds:
    """Clamps and omissions that used to be literals next to the flag."""

    def test_a_missing_stability_delay_emits_no_flag(self):
        """Absent means the client default, not the dialog's ``DEFAULT_STABILITY_DELAY``."""
        assert "--stability-delay" not in _build_args({})

    def test_an_auto_stability_delay_emits_no_flag(self):
        assert "--stability-delay" not in _build_args({"sync/stability_delay": 0})

    def test_a_stored_stability_delay_is_clamped(self):
        from hsync_desktop.config import STABILITY_DELAY_MAX

        args = _build_args({"sync/stability_delay": 10_000})
        assert _value_after(args, "--stability-delay") == str(STABILITY_DELAY_MAX)

    def test_concurrent_transfers_are_capped_at_the_shared_maximum(self):
        from hsync_common.defaults import MAX_CONCURRENT_TRANSFERS_MAX

        args = _build_args({"advanced/max_concurrent_transfers": 500})
        assert _value_after(args, "--max-concurrent-transfers") == str(MAX_CONCURRENT_TRANSFERS_MAX)
        assert "--max-concurrent-transfers" not in _build_args({})

    def test_the_rendezvous_timeout_is_clamped_to_the_spin_box_range(self):
        from hsync_desktop.config import DEFAULT_RENDEZVOUS_TIMEOUT, RENDEZVOUS_TIMEOUT_MAX

        assert _value_after(_build_args({}, p2p=True), "--peer-rendezvous-timeout") == str(
            DEFAULT_RENDEZVOUS_TIMEOUT
        )
        args = _build_args({"p2p/rendezvous_timeout": 9999}, p2p=True)
        assert _value_after(args, "--peer-rendezvous-timeout") == str(RENDEZVOUS_TIMEOUT_MAX)

    def test_the_mass_delete_guard_values_are_clamped(self):
        from hsync_desktop.config import MASS_DELETE_PERCENT_MAX, MASS_DELETE_THRESHOLD_MAX

        args = _build_args(
            {"advanced/mass_delete_threshold": 10**9, "advanced/mass_delete_percent": 400}
        )
        assert _value_after(args, "--mass-delete-threshold") == str(MASS_DELETE_THRESHOLD_MAX)
        assert _value_after(args, "--mass-delete-percent") == str(MASS_DELETE_PERCENT_MAX)

    def test_an_invalid_group_falls_back_to_the_default_group(self):
        from hsync_desktop.config import DEFAULT_GROUP

        args = _build_args({"p2p/group": "bad group"}, p2p=True)
        assert _value_after(args, "--group") == DEFAULT_GROUP


class TestSelectionInheritance:
    """A scoped Send/Receive now inherits the tuning flags (no incompatibility)."""

    def test_selection_keeps_advanced_flags(self):
        from hsync_desktop.settings import cli_args

        values = {
            "p2p/enabled": True,
            "advanced/autotune": False,
            "advanced/mass_delete_guard": False,
        }
        with (
            patch.object(cli_args, "app_settings", lambda *a, **kw: _FakeQSettings(values)),
            patch.object(cli_args, "get_bandwidth_limits", return_value=(None, None)),
            patch.object(cli_args, "build_hsync_args", wraps=cli_args.build_hsync_args) as _wrapped,
        ):
            args = cli_args.build_selection_args("", "sub", "upload-only")

        assert "--no-autotune" in args
        assert "--no-mass-delete-guard" in args
        assert "--prefer-master" not in args


class TestLoggingFlags:
    """The Advanced-tab logging toggles map onto the client's output flags."""

    def test_verbose_emits_the_short_flag(self):
        """Detailed log output is the client's ``-v`` (DEBUG level)."""
        assert "-v" in _build_args({"output/verbose": True})

    def test_verbose_is_off_by_default(self):
        assert "-v" not in _build_args({})

    def test_log_file_and_verbose_travel_together(self):
        """The file mirrors the log; the panel keeps reading stdout."""
        args = _build_args({"output/verbose": True, "output/logfile": "/tmp/hsync.log"})

        assert "-v" in args
        assert _value_after(args, "--log-file") == str(Path("/tmp/hsync.log").resolve())


class TestSubdirFilter:
    """``--subdir`` is bucket-relative: the persisted filter must never be resolved."""

    def test_relative_subfolder_is_passed_verbatim(self):
        assert (
            _value_after(_build_args({"sync/filter_path": "media/sub"}), "--subdir") == "media/sub"
        )

    def test_backslashes_are_normalised(self):
        assert (
            _value_after(_build_args({"sync/filter_path": "media\\sub"}), "--subdir") == "media/sub"
        )

    def test_a_trailing_slash_is_trimmed(self):
        assert _value_after(_build_args({"sync/filter_path": "media/"}), "--subdir") == "media"

    def test_dot_and_empty_components_are_dropped(self):
        for raw, expected in (
            ("./media", "media"),
            ("media/.", "media"),
            ("media//sub", "media/sub"),
        ):
            assert _value_after(_build_args({"sync/filter_path": raw}), "--subdir") == expected

    def test_absolute_paths_fail_closed(self):
        for value in ("/home/u/bucket", "C:\\bucket", "C:bucket", "\\\\server\\share"):
            with pytest.raises(ValueError):
                _build_args({"sync/filter_path": value})

    def test_traversal_fails_closed(self):
        with pytest.raises(ValueError):
            _build_args({"sync/filter_path": "a/../b"})

    def test_empty_value_emits_nothing(self):
        assert _value_after(_build_args({"sync/filter_path": "   "}), "--subdir") is None

    def test_filter_is_not_absolutised(self):
        """Regression: the value used to be resolved against the process CWD."""
        assert _value_after(_build_args({"sync/filter_path": "photos"}), "--subdir") == "photos"
