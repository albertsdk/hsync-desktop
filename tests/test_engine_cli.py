# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.engine module."""

import json
import os
import sys

import pytest

from hsync_desktop.engine import (
    add_peer_pin,
    add_rendezvous_trust,
    add_server_trust,
    fetch_rendezvous_fingerprint,
    find_hsync_binary,
    get_binary_capabilities,
    get_binary_version,
    is_binary_version_compatible,
    list_peer_pins,
    list_rendezvous_trust,
    list_server_trust,
    remove_peer_pin,
    remove_rendezvous_trust,
    remove_server_trust,
    supports_peer_trust,
)
from hsync_desktop.engine.cli import _EXPECTED_VERSION
from tests._helpers import _FakeCompleted

# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.engine module."""


class TestFindHsyncBinary:
    """Test find_hsync_binary function."""

    def test_returns_string_or_none(self):
        """Should return string or None."""
        result = find_hsync_binary()
        # Either returns a path string or None
        assert result is None or isinstance(result, str)

    def test_returns_executable_path(self):
        """If not None, should be an executable path."""
        result = find_hsync_binary()
        if result:
            assert isinstance(result, str)
            # Just verify it's a non-empty string
            assert len(result) > 0

    def test_finds_binary_in_the_package_bin_dir(self, tmp_path, monkeypatch):
        """Regression: after the engine split, ``__file__`` is one level deeper
        (``hsync_desktop/engine/cli.py``); the bundled client still lives in
        ``hsync_desktop/bin/`` (the PyInstaller ``--add-data`` target), so the
        lookup must resolve against the package root, not ``engine/``."""
        from hsync_desktop.engine import cli as engine

        pkg_root = tmp_path / "hsync_desktop"
        (pkg_root / "engine").mkdir(parents=True)
        bin_name = "hsync.exe" if sys.platform == "win32" else "hsync"
        bundled = pkg_root / "bin" / bin_name
        bundled.parent.mkdir(parents=True)
        bundled.write_text("#!/bin/sh\n", encoding="utf-8")
        bundled.chmod(0o755)

        monkeypatch.setattr(engine, "__file__", str(pkg_root / "engine" / "cli.py"))
        monkeypatch.setattr(engine.shutil, "which", lambda _name: None)

        assert find_hsync_binary() == str(bundled)


class TestGetBinaryVersion:
    """Test get_binary_version function."""

    def test_parses_stdout(self, monkeypatch):
        """Should extract X.Y.Z from `hsync --version` stdout."""
        from hsync_desktop.engine import cli as engine

        monkeypatch.setattr(
            engine.subprocess, "run", lambda *a, **k: _FakeCompleted(stdout="hsync 1.2.3\n")
        )
        assert get_binary_version("/fake/hsync") == "1.2.3"

    def test_parses_stderr(self, monkeypatch):
        """Should also look in stderr for the version string."""
        from hsync_desktop.engine import cli as engine

        monkeypatch.setattr(
            engine.subprocess, "run", lambda *a, **k: _FakeCompleted(stderr="hsync 2.0.5")
        )
        assert get_binary_version("/fake/hsync") == "2.0.5"

    @pytest.mark.parametrize(
        ("output", "expected"),
        [
            ("hsync 1.2.3", "1.2.3"),
            ("hsync 1.1.0-beta.1", "1.1.0-beta.1"),
            ("hsync 1.1.0-rc.1", "1.1.0-rc.1"),
            ("hsync 1.2.3+build.7", "1.2.3+build.7"),
            ("no version here", None),
        ],
    )
    def test_keeps_the_prerelease_suffix(self, output, expected):
        """The engine version is the one the binary reports, suffix included.

        Dropping the suffix made the About window show `1.1.0` for an engine
        built as `1.1.0-beta.1`, i.e. a version different from the app's.
        """
        from hsync_desktop.engine import cli as engine

        assert engine._parse_version(output) == expected

    def test_unparseable_returns_none(self, monkeypatch):
        """Output without a version returns None."""
        from hsync_desktop.engine import cli as engine

        monkeypatch.setattr(
            engine.subprocess, "run", lambda *a, **k: _FakeCompleted(stdout="no version here")
        )
        assert get_binary_version("/fake/hsync") is None

    def test_os_error_returns_none(self, monkeypatch):
        """A failure to execute the binary returns None."""
        from hsync_desktop.engine import cli as engine

        def _raise(*a, **k):
            raise OSError("cannot exec")

        monkeypatch.setattr(engine.subprocess, "run", _raise)
        assert get_binary_version("/fake/hsync") is None

    def test_timeout_returns_none(self, monkeypatch):
        """A timeout while querying the binary returns None."""
        from hsync_desktop.engine import cli as engine

        def _raise(*a, **k):
            raise engine.subprocess.TimeoutExpired(cmd="hsync", timeout=5)

        monkeypatch.setattr(engine.subprocess, "run", _raise)
        assert get_binary_version("/fake/hsync") is None


class TestRunHsyncCaptureConsole:
    """The shared probe entry point must not open a console window on Windows."""

    def test_forwards_no_console_flags(self, monkeypatch):
        from hsync_desktop.engine import cli as engine

        captured: dict[str, object] = {}

        def _fake_run(cmd, **kwargs):
            captured.update(kwargs)
            return _FakeCompleted()

        monkeypatch.setattr(engine.subprocess, "run", _fake_run)
        monkeypatch.setattr(engine, "no_console_kwargs", lambda: {"creationflags": 0x08000000})
        engine._run_hsync_capture("hsync", ["--version"])
        assert captured["creationflags"] == 0x08000000

    @pytest.mark.parametrize("probe", ["get_binary_version", "_get_binary_capabilities_raw"])
    def test_direct_probes_forward_no_console_flags(self, monkeypatch, probe):
        """Version/capability probes must not flash a console window on Windows."""
        from hsync_desktop.engine import cli as engine

        captured: dict[str, object] = {}

        def _fake_run(cmd, **kwargs):
            captured.update(kwargs)
            return _FakeCompleted()

        monkeypatch.setattr(engine.subprocess, "run", _fake_run)
        monkeypatch.setattr(engine, "no_console_kwargs", lambda: {"creationflags": 0x08000000})
        getattr(engine, probe)("hsync")
        assert captured["creationflags"] == 0x08000000


class TestIsBinaryVersionCompatible:
    """Test the is_binary_version_compatible predicate."""

    def test_same_major_is_compatible(self):
        """A version sharing the desktop's major is compatible."""
        major = _EXPECTED_VERSION.split(".")[0]
        assert is_binary_version_compatible(f"{major}.99.99") is True

    def test_different_major_is_incompatible(self):
        """A different major version is incompatible."""
        bumped = f"{int(_EXPECTED_VERSION.split('.')[0]) + 1}.0.0"
        assert is_binary_version_compatible(bumped) is False


class TestBinaryProbeCache:
    """QSettings-backed caching for the binary version/capabilities probes."""

    def _patch_settings(self, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.engine import cli as engine

        settings = QSettings(str(tmp_path / "probe.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(engine, "_probe_settings", lambda: settings)
        return settings

    def _make_binary(self, tmp_path, content: str = "x") -> str:
        bin_path = tmp_path / "hsync"
        bin_path.write_text(content)
        return str(bin_path)

    def test_version_cache_miss_then_hit(self, tmp_path, monkeypatch):
        """A stable binary is probed once; the second call is a cache hit."""
        from hsync_desktop.engine import cli as engine

        self._patch_settings(tmp_path, monkeypatch)
        path = self._make_binary(tmp_path)
        calls = {"n": 0}

        def fake_version(p):
            calls["n"] += 1
            return "1.2.3"

        monkeypatch.setattr(engine, "get_binary_version", fake_version)
        assert engine.get_binary_version_cached(path) == "1.2.3"
        assert calls["n"] == 1
        assert engine.get_binary_version_cached(path) == "1.2.3"
        assert calls["n"] == 1

    def test_version_cache_invalidated_on_size_change(self, tmp_path, monkeypatch):
        """Replacing the binary (size change) forces a fresh probe."""
        from hsync_desktop.engine import cli as engine

        self._patch_settings(tmp_path, monkeypatch)
        path = self._make_binary(tmp_path)
        calls = {"n": 0}

        def fake_version(p):
            calls["n"] += 1
            return "1.2.3"

        monkeypatch.setattr(engine, "get_binary_version", fake_version)
        engine.get_binary_version_cached(path)
        with open(path, "a") as fh:
            fh.write("more")
        engine.get_binary_version_cached(path)
        assert calls["n"] == 2

    def test_version_cache_does_not_store_none(self, tmp_path, monkeypatch):
        """A failed probe (None) is never cached."""
        from hsync_desktop.engine import cli as engine

        self._patch_settings(tmp_path, monkeypatch)
        path = self._make_binary(tmp_path)
        calls = {"n": 0}

        def fake_version(p):
            calls["n"] += 1
            return None

        monkeypatch.setattr(engine, "get_binary_version", fake_version)
        assert engine.get_binary_version_cached(path) is None
        assert engine.get_binary_version_cached(path) is None
        assert calls["n"] == 2

    def test_a_cached_value_from_an_older_schema_is_ignored(self, tmp_path, monkeypatch):
        """A same-binary entry written by an older parser is not trusted."""
        from hsync_desktop.engine import cli as engine

        self._patch_settings(tmp_path, monkeypatch)
        path = self._make_binary(tmp_path)
        calls = {"n": 0}

        def fake_version(_p):
            calls["n"] += 1
            return "1.1.0-beta.1"

        monkeypatch.setattr(engine, "get_binary_version", fake_version)
        stat = os.stat(path)
        settings = engine._probe_settings()
        settings.setValue(
            engine._VERSION_CACHE_KEY,
            json.dumps(
                {
                    "path": path,
                    "size": stat.st_size,
                    "mtime_ns": stat.st_mtime_ns,
                    "value": "1.1.0",
                }
            ),
        )

        assert engine.get_binary_version_cached(path) == "1.1.0-beta.1"
        assert calls["n"] == 1

    def test_capabilities_cache_hit_skips_probe(self, tmp_path, monkeypatch):
        """A parsed capabilities document is cached; a hit skips the subprocess."""
        from hsync_desktop.engine import cli as engine

        self._patch_settings(tmp_path, monkeypatch)
        path = self._make_binary(tmp_path)
        raw = '{"schema_version": 1, "app_version": "1.0.0"}'
        doc = {"schema_version": 1, "app_version": "1.0.0"}
        calls = {"n": 0}

        def fake_raw(p):
            calls["n"] += 1
            return raw

        monkeypatch.setattr(engine, "_get_binary_capabilities_raw", fake_raw)
        monkeypatch.setattr(engine, "parse_capabilities", lambda text: doc if text == raw else None)
        assert engine.get_binary_capabilities_cached(path) == doc
        assert calls["n"] == 1
        assert engine.get_binary_capabilities_cached(path) == doc
        assert calls["n"] == 1

    def test_binary_version_probe_cache_hit_emits_synchronously(self, tmp_path, monkeypatch):
        """A cache hit resolves without spawning a QProcess."""
        from hsync_desktop.engine import cli as engine

        self._patch_settings(tmp_path, monkeypatch)
        path = self._make_binary(tmp_path)
        monkeypatch.setattr(engine, "get_binary_version", lambda p: "3.1.4")
        engine.get_binary_version_cached(path)  # prime the cache
        received = []
        probe = engine.BinaryVersionProbe(path)
        probe.finished.connect(received.append)
        probe.start()
        assert received == ["3.1.4"]

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX shebang stub; QProcess cannot run it directly",
    )
    def test_binary_version_probe_qprocess(self, tmp_path, monkeypatch, qtbot):
        """A cache miss spawns a QProcess and emits the parsed version."""
        from hsync_desktop.engine import cli as engine

        self._patch_settings(tmp_path, monkeypatch)
        stub = tmp_path / "stub"
        stub.write_text("#!/bin/sh\necho 'hsync 9.8.7'\n")
        stub.chmod(0o755)
        probe = engine.BinaryVersionProbe(str(stub))
        with qtbot.waitSignal(probe.finished, timeout=5000) as blocker:
            probe.start()
        assert blocker.args == ["9.8.7"]

    def test_binary_version_probe_timeout(self, tmp_path, monkeypatch, qtbot):
        """A hung binary is killed and the probe degrades to an empty version."""
        from hsync_desktop.engine import cli as engine

        self._patch_settings(tmp_path, monkeypatch)
        stub = tmp_path / "stub"
        stub.write_text("#!/bin/sh\nsleep 10\n")
        stub.chmod(0o755)
        monkeypatch.setattr(engine.BinaryVersionProbe, "_VERSION_PROBE_TIMEOUT_MS", 100)
        probe = engine.BinaryVersionProbe(str(stub))
        with qtbot.waitSignal(probe.finished, timeout=3000) as blocker:
            probe.start()
        assert blocker.args == [""]


class TestGetBinaryCapabilities:
    """Test get_binary_capabilities function."""

    def test_parses_valid_document(self, monkeypatch):
        """A well-formed --capabilities-json payload is parsed into a document."""
        import json

        from hsync_common.protocol.capabilities import build_capabilities

        from hsync_desktop.engine import cli as engine

        doc = build_capabilities(
            app_version="1.2.3",
            subcommands=["p2p"],
            cli_options_by_subcommand={"p2p": ["--prefer-master"]},
        )
        monkeypatch.setattr(
            engine.subprocess, "run", lambda *a, **k: _FakeCompleted(stdout=json.dumps(doc))
        )
        parsed = get_binary_capabilities("/fake/hsync")
        assert parsed is not None
        assert parsed["cli_options"] == {"p2p": ["--prefer-master"]}

    def test_no_binary_returns_none(self, monkeypatch):
        """Missing binary yields no capabilities."""
        from hsync_desktop.engine import cli as engine

        monkeypatch.setattr(engine, "find_hsync_binary", lambda: None)
        assert get_binary_capabilities() is None

    def test_malformed_output_returns_none(self, monkeypatch):
        """Unparseable output degrades to None."""
        from hsync_desktop.engine import cli as engine

        monkeypatch.setattr(
            engine.subprocess, "run", lambda *a, **k: _FakeCompleted(stdout="not json")
        )
        assert get_binary_capabilities("/fake/hsync") is None

    def test_os_error_returns_none(self, monkeypatch):
        """A failure to execute the binary returns None."""
        from hsync_desktop.engine import cli as engine

        def _raise(*a, **k):
            raise OSError("cannot exec")

        monkeypatch.setattr(engine.subprocess, "run", _raise)
        assert get_binary_capabilities("/fake/hsync") is None

    def test_timeout_returns_none(self, monkeypatch):
        """A timeout while querying the binary returns None."""
        from hsync_desktop.engine import cli as engine

        def _raise(*a, **k):
            raise engine.subprocess.TimeoutExpired(cmd="hsync", timeout=5)

        monkeypatch.setattr(engine.subprocess, "run", _raise)
        assert get_binary_capabilities("/fake/hsync") is None


class TestFetchRendezvousFingerprint:
    """The GUI pre-flight reads a rendezvous fingerprint without trusting it."""

    def test_returns_the_last_stdout_line_on_success(self, monkeypatch):
        import types

        calls: dict[str, list[str]] = {}

        def fake_run(args, **kwargs):
            calls["args"] = args
            return types.SimpleNamespace(returncode=0, stdout="noise line\nsha256:abc\n")

        monkeypatch.setattr("hsync_desktop.engine.cli.subprocess.run", fake_run)
        assert fetch_rendezvous_fingerprint("/bin/hsync", "rdv.example.net") == "sha256:abc"
        assert calls["args"] == [
            "/bin/hsync",
            "trust",
            "rendezvous-server",
            "fingerprint",
            "rdv.example.net",
        ]

    def test_passes_the_port_when_given(self, monkeypatch):
        import types

        calls: dict[str, list[str]] = {}

        def fake_run(args, **kwargs):
            calls["args"] = args
            return types.SimpleNamespace(returncode=0, stdout="sha256:abc\n")

        monkeypatch.setattr("hsync_desktop.engine.cli.subprocess.run", fake_run)
        fetch_rendezvous_fingerprint("/bin/hsync", "rdv.example.net", 1443)
        assert calls["args"][-1] == "rdv.example.net:1443"

    def test_returns_none_on_failure_or_empty_output(self, monkeypatch):
        import types

        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: types.SimpleNamespace(returncode=1, stdout=""),
        )
        assert fetch_rendezvous_fingerprint("/bin/hsync", "h") is None

        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: types.SimpleNamespace(returncode=0, stdout="  \n"),
        )
        assert fetch_rendezvous_fingerprint("/bin/hsync", "h") is None

    def test_returns_none_when_the_binary_cannot_be_run(self, monkeypatch):
        def boom(*args, **kwargs):
            raise OSError("missing binary")

        monkeypatch.setattr("hsync_desktop.engine.cli.subprocess.run", boom)
        assert fetch_rendezvous_fingerprint("/bin/hsync", "h") is None


class TestTrustSubprocessHelpers:
    """The known-hosts / known-peers subprocess helpers (SSH-style trust)."""

    @staticmethod
    def _ok(stdout: str) -> object:
        import types

        return types.SimpleNamespace(returncode=0, stdout=stdout)

    def test_list_rendezvous_trust_returns_entries(self, monkeypatch):
        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: self._ok('[{"host": "b", "port": 443, "fingerprint": "f"}]'),
        )
        assert list_rendezvous_trust("/bin/hsync") == [
            {"host": "b", "port": 443, "fingerprint": "f"}
        ]

    def test_list_peer_pins_returns_entries(self, monkeypatch):
        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: self._ok('[{"cid": "c", "bucket": "bk", "fingerprint": "f"}]'),
        )
        assert list_peer_pins("/bin/hsync") == [{"cid": "c", "bucket": "bk", "fingerprint": "f"}]

    def test_list_returns_none_on_bad_json(self, monkeypatch):
        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: self._ok("not json"),
        )
        assert list_rendezvous_trust("/bin/hsync") is None
        assert list_peer_pins("/bin/hsync") is None

    def test_add_and_remove_return_success_flag(self, monkeypatch):
        monkeypatch.setattr("hsync_desktop.engine.cli.subprocess.run", lambda *a, **k: self._ok(""))
        assert add_rendezvous_trust("/bin/hsync", "b", "f" * 64) is True
        assert remove_rendezvous_trust("/bin/hsync", "b") is True
        assert add_peer_pin("/bin/hsync", "c", "bk", "f" * 64) is True
        assert remove_peer_pin("/bin/hsync", "c", "bk") is True

        import types

        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: types.SimpleNamespace(returncode=1, stdout=""),
        )
        assert add_rendezvous_trust("/bin/hsync", "b", "f" * 64) is False
        assert remove_peer_pin("/bin/hsync", "c", "bk") is False

    def test_supports_peer_trust_is_permissive_without_capabilities(self, monkeypatch):
        monkeypatch.setattr(
            "hsync_desktop.engine.cli.get_binary_capabilities_cached", lambda *a: None
        )
        assert supports_peer_trust("/bin/hsync") is True

    def test_supports_peer_trust_reads_subcommands(self, monkeypatch):
        doc = {"app": "hsync", "app_version": "1.0.0", "subcommands": ["server", "p2p"]}
        monkeypatch.setattr(
            "hsync_desktop.engine.cli.get_binary_capabilities_cached", lambda *a: doc
        )
        assert supports_peer_trust("/bin/hsync") is False

        doc["subcommands"].append("trust")
        assert supports_peer_trust("/bin/hsync") is True


class TestServerTrustSubprocessHelpers:
    """The server trust helpers use the ``hsync trust server`` namespace (ADR-0036)."""

    @staticmethod
    def _ok(stdout: str = "") -> object:
        import types

        return types.SimpleNamespace(returncode=0, stdout=stdout)

    def test_list_uses_the_trust_server_namespace(self, monkeypatch):

        calls: list[list[str]] = []

        def fake_run(args, **kwargs):
            calls.append(args)
            return self._ok("[]")

        monkeypatch.setattr("hsync_desktop.engine.cli.subprocess.run", fake_run)
        assert list_server_trust("/bin/hsync") == []
        assert calls[0] == ["/bin/hsync", "trust", "server", "list", "--json"]

    def test_add_and_remove_include_the_port(self, monkeypatch):

        calls: list[list[str]] = []

        def fake_run(args, **kwargs):
            calls.append(args)
            return self._ok("")

        monkeypatch.setattr("hsync_desktop.engine.cli.subprocess.run", fake_run)
        assert add_server_trust("/bin/hsync", "h", "f" * 64, 9753) is True
        assert remove_server_trust("/bin/hsync", "h", 9753) is True
        assert calls[0] == [
            "/bin/hsync",
            "trust",
            "server",
            "add",
            "h:9753",
            "f" * 64,
        ]
        assert calls[1] == [
            "/bin/hsync",
            "trust",
            "server",
            "remove",
            "h:9753",
        ]


class TestResetSyncState:
    """`hsync state reset` wrapper: JSON parsing, error text, capability gate."""

    def _patch(self, monkeypatch, result):
        from hsync_desktop.engine import cli as engine

        calls: list[list[str]] = []

        def fake_run(args, **kwargs):
            calls.append(args)
            return result

        monkeypatch.setattr(engine.subprocess, "run", fake_run)
        return calls

    def test_parses_the_json_summary(self, monkeypatch):
        calls = self._patch(
            monkeypatch,
            _FakeCompleted(
                stdout=(
                    '{"found": true, "versions_deleted": 12, '
                    '"tombstones_deleted": 3, "quarantined": ""}'
                )
            ),
        )

        from hsync_desktop.engine import reset_sync_state

        result = reset_sync_state("/bin/hsync", "/data/photos")

        assert calls[0] == [
            "/bin/hsync",
            "state",
            "reset",
            "--folder",
            "/data/photos",
            "--quarantine",
            "--json",
        ]
        assert result.ok is True
        assert result.found is True
        assert (result.versions, result.tombstones) == (12, 3)
        assert result.quarantined is False

    def test_empty_state_is_a_successful_noop(self, monkeypatch):
        self._patch(monkeypatch, _FakeCompleted(stdout='{"found": false}'))

        from hsync_desktop.engine import reset_sync_state

        result = reset_sync_state("/bin/hsync", "/data/photos")

        assert result.ok is True
        assert result.found is False

    def test_failure_carries_the_client_message(self, monkeypatch):
        self._patch(
            monkeypatch,
            _FakeCompleted(
                stderr="Another hsync process is already syncing '/data/photos' (pid 42).",
                returncode=1,
            ),
        )

        from hsync_desktop.engine import reset_sync_state

        result = reset_sync_state("/bin/hsync", "/data/photos")

        assert result.ok is False
        assert "already syncing" in result.message

    def test_malformed_json_is_a_failure(self, monkeypatch):
        self._patch(monkeypatch, _FakeCompleted(stdout="not json"))

        from hsync_desktop.engine import reset_sync_state

        assert reset_sync_state("/bin/hsync", "/data/photos").ok is False

    def test_quarantined_db_is_reported(self, monkeypatch):
        """An unreadable DB moved aside (``--quarantine``) is a successful reset."""
        self._patch(
            monkeypatch,
            _FakeCompleted(
                stdout=(
                    '{"found": true, "versions_deleted": 0, "tombstones_deleted": 0, '
                    '"quarantined": "/data/photos/.hsync-state.corrupt"}'
                )
            ),
        )

        from hsync_desktop.engine import reset_sync_state

        result = reset_sync_state("/bin/hsync", "/data/photos")

        assert result.ok is True
        assert result.quarantined is True

    def test_os_error_is_a_failure(self, monkeypatch):
        from hsync_desktop.engine import cli as engine

        def _raise(*a, **k):
            raise OSError("cannot exec")

        monkeypatch.setattr(engine.subprocess, "run", _raise)

        from hsync_desktop.engine import reset_sync_state

        assert reset_sync_state("/bin/hsync", "/data/photos").ok is False


def test_restore_all_forwards_the_batch_and_reads_the_counts(monkeypatch):
    """One call puts the whole folder back: `hsync trash restore --all --json`."""
    import subprocess

    from hsync_desktop.engine import cli as engine_cli

    payload = json.dumps(
        {
            "folder": "/share",
            "status": "ok",
            "restored": 7,
            "skipped": 1,
            "failed": 0,
            "bytes": 2048,
            "dry_run": False,
            "problems": {"docs/b.txt": "destination-exists"},
        }
    )
    seen: list[list[str]] = []

    def _capture(binary, args, timeout):
        seen.append(list(args))
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=payload, stderr="")

    monkeypatch.setattr(engine_cli, "_run_hsync_capture", _capture)

    result = engine_cli.restore_all_from_trash("hsync", "/share", direction="upload-only")

    assert seen == [
        ["trash", "restore", "--folder", "/share", "--all", "--direction", "upload-only", "--json"]
    ]
    assert (result.ok, result.restored, result.skipped, result.failed) == (True, 7, 1, 0)


def test_restore_all_keeps_the_counts_on_a_non_zero_exit(monkeypatch):
    """An unusable stored copy exits non-zero, but the batch still reports."""
    import subprocess

    from hsync_desktop.engine import cli as engine_cli

    payload = json.dumps({"status": "ok", "restored": 1, "skipped": 0, "failed": 1})

    monkeypatch.setattr(
        engine_cli,
        "_run_hsync_capture",
        lambda *a, **k: subprocess.CompletedProcess(
            args=[], returncode=1, stdout=payload, stderr=""
        ),
    )

    result = engine_cli.restore_all_from_trash("hsync", "/share")

    assert (result.ok, result.restored, result.failed) == (False, 1, 1)


def test_restore_all_is_a_failure_when_the_client_prints_no_json(monkeypatch):
    import subprocess

    from hsync_desktop.engine import cli as engine_cli

    monkeypatch.setattr(
        engine_cli,
        "_run_hsync_capture",
        lambda *a, **k: subprocess.CompletedProcess(
            args=[], returncode=2, stdout="", stderr="boom"
        ),
    )

    result = engine_cli.restore_all_from_trash("hsync", "/share")

    assert (result.ok, result.message) == (False, "boom")


def test_list_trash_reads_payload_present(monkeypatch):
    """`payload_present: false` reaches the dialog, which disables the restore."""
    import subprocess

    from hsync_desktop.engine import cli as engine_cli

    payload = json.dumps(
        [
            {"path": "gone.txt", "size": 3, "deleted_at": 1_700_000_000, "payload_present": False},
            {"path": "kept.txt", "size": 5, "deleted_at": 1_700_000_100},
        ]
    )
    monkeypatch.setattr(
        engine_cli,
        "_run_hsync_capture",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=[], returncode=0, stdout=payload, stderr=""
        ),
    )

    result = engine_cli.list_trash("hsync", "/share")

    assert result.ok is True
    assert [(entry.path, entry.payload_present) for entry in result.entries] == [
        ("gone.txt", False),
        ("kept.txt", True),
    ]


def test_trash_add_reads_the_batch_report_in_one_call(monkeypatch):
    """A selection travels in one ``hsync trash add``; the report drives the rows."""
    import subprocess

    from hsync_desktop.engine import cli as engine_cli

    calls: list[list[str]] = []
    payload = json.dumps(
        {
            "added": ["/share/a.txt", "/share/b.txt"],
            "failed": [{"path": "/share/c.txt", "message": "Cannot move ...: boom."}],
        }
    )

    def fake_run(binary, args, timeout):
        calls.append([binary, *args])
        return subprocess.CompletedProcess(args=[], returncode=1, stdout=payload, stderr="")

    monkeypatch.setattr(engine_cli, "_run_hsync_capture", fake_run)

    result = engine_cli.trash_add("hsync", "/share", ["/share/a.txt", "/share/b.txt"])

    assert len(calls) == 1
    assert calls[0] == [
        "hsync",
        "trash",
        "add",
        "--folder",
        "/share",
        "/share/a.txt",
        "/share/b.txt",
        "--json",
    ]
    assert (result.ok, result.added) == (True, ("/share/a.txt", "/share/b.txt"))
    assert result.failed == (("/share/c.txt", "Cannot move ...: boom."),)


def test_trash_add_with_no_paths_never_spawns_the_client(monkeypatch):
    from hsync_desktop.engine import cli as engine_cli

    def fail(*_a, **_k):
        raise AssertionError("no subprocess for an empty batch")

    monkeypatch.setattr(engine_cli, "_run_hsync_capture", fail)

    result = engine_cli.trash_add("hsync", "/share", [])

    assert (result.ok, result.added, result.failed) == (True, (), ())


def test_trash_add_is_a_failure_when_the_client_prints_no_report(monkeypatch):
    import subprocess

    from hsync_desktop.engine import cli as engine_cli

    monkeypatch.setattr(
        engine_cli,
        "_run_hsync_capture",
        lambda *a, **k: subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="boom"
        ),
    )

    result = engine_cli.trash_add("hsync", "/share", ["/share/a.txt"])

    assert (result.ok, result.message) == (False, "boom")


class TestSharedCliReports:
    """The desktop parses the client's --json reports through the shared models.

    These payloads are produced by ``hsync_common.protocol.cli_report`` (the
    client serialises the same classes), so a field rename in one side fails
    here instead of drifting silently between the two processes.
    """

    @staticmethod
    def _ok(stdout: str):
        return _FakeCompleted(stdout=stdout, returncode=0)

    def test_state_reset_reads_the_shared_report(self, monkeypatch):
        from dataclasses import asdict

        from hsync_common.protocol.cli_report import ResetReport

        from hsync_desktop.engine.cli import reset_sync_state

        report = ResetReport(folder="/data", found=True, versions_deleted=7, tombstones_deleted=2)
        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: self._ok(json.dumps(asdict(report))),
        )

        result = reset_sync_state("/bin/hsync", "/data")

        assert (result.ok, result.found, result.versions, result.tombstones) == (
            True,
            True,
            7,
            2,
        )

    def test_trash_list_reads_the_shared_rows(self, monkeypatch):
        from hsync_common.protocol.cli_report import TrashListRow

        from hsync_desktop.engine.cli import list_trash

        rows = [
            TrashListRow(entry_id="e1", path="a.txt", size=3, deleted_at=10).to_payload(),
            TrashListRow(entry_id="e2", path="b.txt", payload_present=False).to_payload(),
        ]
        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: self._ok(json.dumps(rows)),
        )

        result = list_trash("/bin/hsync", "/data")

        assert result.ok is True
        assert [row.path for row in result.entries] == ["a.txt", "b.txt"]
        assert result.entries[1].payload_present is False

    def test_trash_add_reads_the_shared_report(self, monkeypatch):
        from hsync_common.protocol.cli_report import TrashAddReport

        from hsync_desktop.engine.cli import trash_add

        payload = TrashAddReport(added=("a.txt",), failed=(("b.txt", "denied"),)).to_payload()
        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: self._ok(json.dumps(payload)),
        )

        result = trash_add("/bin/hsync", "/data", ["a.txt", "b.txt"])

        assert result.ok is True
        assert result.added == ("a.txt",)
        assert result.failed == (("b.txt", "denied"),)

    def test_empty_trash_reads_the_shared_report(self, monkeypatch):
        from dataclasses import asdict

        from hsync_common.protocol.cli_report import EmptyReport

        from hsync_desktop.engine.cli import empty_trash

        monkeypatch.setattr(
            "hsync_desktop.engine.cli.subprocess.run",
            lambda *a, **k: self._ok(json.dumps(asdict(EmptyReport(removed=4, freed=2048)))),
        )

        result = empty_trash("/bin/hsync", "/data")

        assert (result.ok, result.removed, result.freed) == (True, 4, 2048)
