# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.engine module."""

import json
import os
import signal
import subprocess
import sys

import pytest
from hsync_common.logger import format_log_line
from hsync_common.protocol.events import UiEventName, build_event
from PySide6.QtCore import QProcess, QProcessEnvironment

from hsync_desktop.crypto import store_secret
from hsync_desktop.engine import (
    EngineLaunchProfile,
    HsyncEngine,
    TransferStats,
    apply_settings_env,
    p2p_secret_env_var,
    p2p_secret_mode,
    p2p_secret_option,
    write_secret_pipe,
)
from hsync_desktop.engine import process as process_module
from hsync_desktop.engine.process import (
    _STOP_GRACE_MS,
    _STOP_SAFETY_MS,
    _signal_process_tree,
    list_process_descendants,
)
from tests._helpers import _capture


class TestTransferStats:
    """Test TransferStats dataclass."""

    def test_create_stats(self):
        """Test creating TransferStats with defaults."""
        stats = TransferStats()
        assert stats.files_sent == 0
        assert stats.files_received == 0
        assert stats.bytes_sent == 0
        assert stats.bytes_received == 0

    def test_create_stats_with_values(self):
        """Test creating TransferStats with custom values."""
        stats = TransferStats(
            bytes_sent=1000,
            bytes_received=2000,
            sent_paths={"a", "b"},
            received_paths={"c"},
        )
        assert stats.files_sent == 2
        assert stats.files_received == 1
        assert stats.bytes_sent == 1000
        assert stats.bytes_received == 2000

    def test_reset(self):
        """Test reset method."""
        stats = TransferStats(
            bytes_sent=1000,
            bytes_received=2000,
            sent_paths={"a"},
            received_paths={"b"},
        )
        stats.reset()
        assert stats.files_sent == 0
        assert stats.files_received == 0
        assert stats.bytes_sent == 0
        assert stats.bytes_received == 0

    def test_record_content_counts_distinct_paths(self):
        """The same path transferred twice is one distinct file, bytes add up."""
        stats = TransferStats()
        stats.record_content("upload", "a.txt", 100)
        stats.record_content("upload", "a.txt", 150)
        stats.record_content("upload", "b.txt", 0)
        assert stats.files_sent == 2
        assert stats.bytes_sent == 250

    def test_record_content_empty_key_keeps_bytes_only(self):
        """A transfer without a path never inflates the distinct-file count."""
        stats = TransferStats()
        stats.record_content("download", "", 42)
        assert stats.files_received == 0
        assert stats.bytes_received == 42

    def test_follow_rename_moves_identity(self):
        """A rename carries the tracked file to its new path without adding one."""
        stats = TransferStats()
        stats.record_content("upload", "old.txt", 10)
        stats.follow_rename("old.txt", "new.txt")
        assert stats.files_sent == 1
        stats.record_content("upload", "new.txt", 10)
        assert stats.files_sent == 1
        stats.record_content("upload", "other.txt", 5)
        assert stats.files_sent == 2

    def test_follow_rename_rewrites_directory_children(self):
        """Renaming a tracked directory moves its tracked descendants too."""
        stats = TransferStats()
        stats.record_content("download", "dir/a.txt", 1)
        stats.record_content("download", "dir/sub/b.txt", 1)
        stats.follow_rename("dir", "dir2")
        assert stats.files_received == 2
        assert stats.received_paths == {"dir2/a.txt", "dir2/sub/b.txt"}

    def test_follow_rename_untracked_is_noop(self):
        """A rename of an untracked path never invents a transferred file."""
        stats = TransferStats()
        stats.follow_rename("ghost.txt", "new.txt")
        assert stats.files_sent == 0
        assert stats.files_received == 0
        assert stats.sent_paths == set()

    def test_follow_rename_merge_drops_one(self):
        """Source and destination both tracked: the merge collapses to one."""
        stats = TransferStats()
        stats.record_content("upload", "old.txt", 1)
        stats.record_content("upload", "new.txt", 1)
        stats.follow_rename("old.txt", "new.txt")
        assert stats.files_sent == 1

    def test_reset_clears_sets(self):
        """Reset drops the tracked paths, not just the derived counts."""
        stats = TransferStats()
        stats.record_content("upload", "a.txt", 1)
        stats.record_content("download", "b.txt", 1)
        stats.reset()
        assert stats.sent_paths == set()
        assert stats.received_paths == set()
        assert stats.files_sent == 0
        assert stats.files_received == 0


class TestFinishedDescription:
    """``_on_finished`` reports who ended the run, not how the child exited."""

    def test_operator_stop_is_reported_as_stopped_on_a_normal_exit(self):
        """A graceful SIGTERM unwind exits 0 and must still read "stopped".

        Regression: SIGTERM used to kill the child, so a stop always arrived as
        an abnormal exit and ``_stopping`` was never the deciding signal. The
        client now closes its servers and log sinks first and ends normally, so
        the description must follow the operator's intent.
        """
        engine = HsyncEngine()
        engine._stopping = True
        finished = _capture(engine.process_finished)

        engine._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert finished == [(0, "stopped")]
        assert engine._stopping is False

    def test_a_normal_exit_without_a_stop_is_reported_as_normal(self):
        engine = HsyncEngine()
        finished = _capture(engine.process_finished)

        engine._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert finished == [(0, "normal")]

    def test_an_abnormal_exit_without_a_stop_is_reported_as_crashed(self):
        engine = HsyncEngine()
        finished = _capture(engine.process_finished)

        engine._on_finished(143, QProcess.ExitStatus.CrashExit)

        assert finished == [(143, "crashed")]


class TestStartupPhase:
    """An engine that dies before readiness is a startup failure.

    A config error exits *normally* with code 1, so ``process_finished`` alone
    cannot distinguish it from a clean stop.
    """

    def test_exit_before_ready_emits_startup_failed_with_the_tail(self):
        engine = HsyncEngine()
        failures = _capture(engine.startup_failed)
        engine._startup_tail.append("ERROR: No API key configured")

        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert failures == [(1, "ERROR: No API key configured")]

    def test_ready_event_marks_the_run_ready(self):
        engine = HsyncEngine()
        failures = _capture(engine.startup_failed)
        engine._startup_tail.append("starting")

        engine._handle_event(build_event(UiEventName.ready))

        assert engine._ready is True
        assert list(engine._startup_tail) == []
        engine._on_finished(0, QProcess.ExitStatus.NormalExit)
        assert failures == []

    def test_a_status_event_is_the_fallback_readiness_marker(self):
        """Clients that predate the explicit ``ready`` event emit ``status``."""
        engine = HsyncEngine()
        failures = _capture(engine.startup_failed)

        engine._handle_event(build_event(UiEventName.status, status="connected"))
        engine._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert engine._ready is True
        assert failures == []

    def test_a_structured_startup_error_suppresses_the_safety_net(self):
        engine = HsyncEngine()
        failures = _capture(engine.startup_failed)
        errors = _capture(engine.error_occurred)

        engine._handle_event(build_event(UiEventName.error, message="bad config", reason="startup"))
        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert errors == [("bad config", "startup", "", "")]
        assert failures == []

    def test_a_warning_event_carries_its_source(self):
        """A non-fatal engine warning becomes its own signal, never an error."""
        engine = HsyncEngine()
        warnings = _capture(engine.warning_occurred)
        errors = _capture(engine.error_occurred)

        engine._handle_event(
            build_event(
                UiEventName.warning,
                message="Rendezvous node:443 unreachable",
                source="rendezvous",
                reason="rendezvous_unreachable",
            )
        )

        assert warnings == [
            (
                "Rendezvous node:443 unreachable",
                "rendezvous",
                False,
                {"reason": "rendezvous_unreachable"},
            )
        ]
        assert errors == []

    def test_a_cleared_warning_is_reported_with_its_source(self):
        """A condition that healed is retracted, so a front-end drops its entry."""
        engine = HsyncEngine()
        cleared = _capture(engine.warning_cleared)

        engine._handle_event(build_event(UiEventName.warning_cleared, source="watcher"))

        assert cleared == [("watcher",)]

    def test_a_transient_warning_is_flagged_for_an_ephemeral_toast(self):
        engine = HsyncEngine()
        warnings = _capture(engine.warning_occurred)

        engine._handle_event(
            build_event(
                UiEventName.warning,
                message="Some real-time changes were dropped",
                source="events",
                reason="events_dropped",
                transient=True,
            )
        )

        assert warnings == [
            (
                "Some real-time changes were dropped",
                "events",
                True,
                {"reason": "events_dropped"},
            )
        ]

    def test_a_warning_carries_the_measured_numbers(self):
        """``needed``/``limit`` reach the UI so it can name a concrete remedy."""
        engine = HsyncEngine()
        warnings = _capture(engine.warning_occurred)

        engine._handle_event(
            build_event(
                UiEventName.warning,
                message="The shared folder needs more watches",
                source="watcher",
                reason="inotify_watches_exceeded",
                needed=12000,
                limit=8192,
                path="/share",
            )
        )

        assert warnings == [
            (
                "The shared folder needs more watches",
                "watcher",
                False,
                {
                    "reason": "inotify_watches_exceeded",
                    "needed": 12000,
                    "limit": 8192,
                    "path": "/share",
                },
            )
        ]

    def test_an_operator_stop_before_ready_is_not_a_startup_failure(self):
        engine = HsyncEngine()
        failures = _capture(engine.startup_failed)
        engine._stopping = True

        engine._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert failures == []


class _StdoutData:
    """Minimal QByteArray stand-in: ``_on_stdout`` only calls ``.data()``."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def data(self) -> bytes:
        return self._payload


class _StdoutProcess:
    """Minimal QProcess stand-in feeding one chunk to the log parser."""

    def __init__(self, text: str) -> None:
        self._text = text

    def readAllStandardOutput(self) -> _StdoutData:
        return _StdoutData(self._text.encode("utf-8"))


class _StderrProcess:
    """Minimal QProcess stand-in feeding one stderr chunk to the events parser."""

    def __init__(self, text: str) -> None:
        self._text = text

    def readAllStandardError(self) -> _StdoutData:
        return _StdoutData(self._text.encode("utf-8"))


class TestFatalExitAfterReady:
    """A fatal exit that happens *after* readiness must not stay silent.

    The client can still refuse once the run is live (the folder's instance
    lock, a trust/connectivity gate) or die on an unexpected exception, and it
    exits *normally* with the documented FATAL code — indistinguishable from a
    clean stop by the exit status alone. The startup tail is already gone, so
    the engine keeps the run's last ERROR/CRITICAL messages.
    """

    LOG_LINE = (
        "\x1b[31m2026-10-28T20:51:27.980Z - [521114] [cid] ERROR: Another hsync "
        "process is already syncing '/data/photos' (pid 42).\x1b[0m"
    )

    @staticmethod
    def _feed(engine: HsyncEngine, text: str) -> None:
        engine._process = _StdoutProcess(text)  # type: ignore[assignment]
        engine._on_stdout()

    def test_a_fatal_exit_after_ready_carries_the_last_client_error(self):
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        failures = _capture(engine.startup_failed)
        engine._handle_event(build_event(UiEventName.ready))
        self._feed(engine, self.LOG_LINE + "\n")

        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert fatal == [(1, "Another hsync process is already syncing '/data/photos' (pid 42).")]
        assert failures == []

    def test_a_critical_line_is_harvested_too(self):
        # CRITICAL is rendered bold-red by the client: the escapes must not hide
        # the level from the shared grammar either.
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        engine._handle_event(build_event(UiEventName.ready))
        self._feed(
            engine,
            "\x1b[1m\x1b[31m2026-10-28T20:51:27.980Z - [1] [cid] CRITICAL: disk full\x1b[0m\n",
        )

        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert fatal == [(1, "disk full")]

    def test_a_fatal_exit_without_a_client_error_still_reports(self):
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        engine._handle_event(build_event(UiEventName.ready))

        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert fatal == [(1, "")]

    def test_a_completed_cycle_verdict_is_not_a_fatal_exit(self):
        """Codes 2..5 describe a finished cycle, not a failure to report."""
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        engine._handle_event(build_event(UiEventName.ready))

        engine._on_finished(2, QProcess.ExitStatus.NormalExit)

        assert fatal == []

    def test_a_structured_startup_error_suppresses_the_fatal_report(self):
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        engine._handle_event(build_event(UiEventName.ready))
        engine._handle_event(build_event(UiEventName.error, message="bad config", reason="startup"))

        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert fatal == []

    def test_an_operator_stop_is_not_a_fatal_exit(self):
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        engine._handle_event(build_event(UiEventName.ready))
        engine._stopping = True

        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert fatal == []

    def test_a_crash_keeps_the_generic_crash_report(self):
        """A killed child has its own report: it must not be reported twice."""
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        engine._handle_event(build_event(UiEventName.ready))

        engine._on_finished(1, QProcess.ExitStatus.CrashExit)

        assert fatal == []

    def test_only_level_bearing_lines_are_kept(self):
        """A message that merely mentions ERROR is not an error line."""
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        engine._handle_event(build_event(UiEventName.ready))
        self._feed(
            engine,
            "2026-10-28T20:51:27.980Z - [42] [cid] WARNING: retrying after ERROR\n"
            "2026-10-28T20:51:27.981Z - [42] [cid] INFO: ERROR budget is zero\n",
        )

        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert fatal == [(1, "")]

    def test_the_last_error_wins(self):
        engine = HsyncEngine()
        fatal = _capture(engine.fatal_exit)
        engine._handle_event(build_event(UiEventName.ready))
        self._feed(
            engine,
            "2026-10-28T20:51:27.980Z - [42] [cid] ERROR: first failure\n"
            "\x1b[31m2026-10-28T20:51:28.000Z - [42] [cid] CRITICAL: second failure\x1b[0m\n",
        )

        engine._on_finished(1, QProcess.ExitStatus.NormalExit)

        assert fatal == [(1, "second failure")]


class TestStdoutBatching:
    """A whole stdout read is one signal, so the window edits the panel once.

    The engine used to emit one ``log_received`` per line; a burst (a preview
    over thousands of files) then cost one document edit per line on the UI
    thread. The payload is now the batch, joined by newlines.
    """

    @staticmethod
    def _feed(engine: HsyncEngine, text: str) -> None:
        engine._process = _StdoutProcess(text)  # type: ignore[assignment]
        engine._on_stdout()

    def test_a_multi_line_read_arrives_as_one_payload(self):
        engine = HsyncEngine()
        logs = _capture(engine.log_received)

        self._feed(engine, "first\nsecond\n\nthird\n")

        assert logs == [("first\nsecond\nthird",)]

    def test_a_blank_read_emits_nothing(self):
        engine = HsyncEngine()
        logs = _capture(engine.log_received)

        self._feed(engine, "\n   \n")

        assert logs == []


class _EnvFakeSettings:
    """Minimal QSettings stand-in for ``apply_settings_env`` (dict-backed)."""

    def __init__(self, values: dict[str, object]) -> None:
        self._values = values

    def value(self, key: str, default: object = None, type_: object = None) -> object:
        return self._values.get(key, default)


class TestApplySettingsEnv:
    """The engine injects the GUI-configured env vars into the subprocess."""

    def _env_with(self, values: dict[str, object]) -> QProcessEnvironment:
        env = QProcessEnvironment()
        apply_settings_env(env, _EnvFakeSettings(values))
        return env

    def test_ntp_hosts_inserted_when_set(self):
        env = self._env_with({"p2p/ntp_hosts": "ntp.local:123, ntp2.local"})
        assert env.value("HSYNC_NTP_HOSTS") == "ntp.local:123, ntp2.local"

    def test_ntp_hosts_blank_is_skipped(self):
        # A blank value must not insert an empty env var: the client then
        # falls back to its own defaults.
        env = self._env_with({"p2p/ntp_hosts": "   "})
        assert not env.contains("HSYNC_NTP_HOSTS")

    def test_ntp_hosts_missing_is_skipped(self):
        env = self._env_with({})
        assert not env.contains("HSYNC_NTP_HOSTS")

    def test_server_url_inserted_when_set(self):
        env = self._env_with({"connection/server_url": "https://srv.example"})
        assert env.value("HSYNC_SERVER_URL") == "https://srv.example"

    def test_rendezvous_inserted_with_upnp_choice(self):
        env = self._env_with(
            {"p2p/rendezvous_server_endpoints": "rdv.example.net", "p2p/upnp_enabled": False}
        )
        assert env.value("HSYNC_RENDEZVOUS_SERVER_ENDPOINTS") == "rdv.example.net"
        assert env.value("HSYNC_MAP_DATA_PORT") == "false"

    def test_rendezvous_defaults_upnp_on(self):
        env = self._env_with({"p2p/rendezvous_server_endpoints": "rdv.example.net"})
        assert env.value("HSYNC_MAP_DATA_PORT") == "true"

    def test_rendezvous_blank_is_skipped(self):
        env = self._env_with({"p2p/rendezvous_server_endpoints": "   "})
        assert not env.contains("HSYNC_RENDEZVOUS_SERVER_ENDPOINTS")
        assert not env.contains("HSYNC_MAP_DATA_PORT")

    def test_rendezvous_is_not_exported_in_server_mode(self):
        # Settings keeps the field when the mode switches to server: the
        # leftover must not reach (and be validated by) the server run.
        env = self._env_with(
            {"p2p/enabled": False, "p2p/rendezvous_server_endpoints": "rdv.example.net"}
        )
        assert not env.contains("HSYNC_RENDEZVOUS_SERVER_ENDPOINTS")
        assert not env.contains("HSYNC_MAP_DATA_PORT")
        assert not env.contains("HSYNC_RENDEZVOUS_SERVER_TRUST")

    def test_rendezvous_trust_defaults_to_auto(self):
        env = self._env_with({"p2p/rendezvous_server_endpoints": "rdv.example.net"})
        assert env.value("HSYNC_RENDEZVOUS_SERVER_TRUST") == "auto"

    def test_legacy_trust_values_are_normalized_to_auto(self):
        env = self._env_with({"connection/server_trust": "chain"})
        assert env.value("HSYNC_SERVER_TRUST") == "auto"
        env = self._env_with(
            {
                "p2p/rendezvous_server_endpoints": "rdv.example.net",
                "p2p/rendezvous_server_trust": "accept-new",
            }
        )
        assert env.value("HSYNC_RENDEZVOUS_SERVER_TRUST") == "auto"

    def test_server_trust_policy_is_exported(self):
        env = self._env_with({"connection/server_trust": "strict"})
        assert env.value("HSYNC_SERVER_TRUST") == "strict"

    def test_server_trust_defaults_to_auto(self):
        env = self._env_with({})
        assert env.value("HSYNC_SERVER_TRUST") == "auto"

    def test_server_pin_is_not_exported_as_env(self):
        # The pin lives in the shared server known-hosts store, not a GUI env var.
        env = self._env_with(
            {
                "connection/server_cert_fingerprint": "sha256:" + "0" * 64,
                "connection/server_trust": "strict",
            }
        )
        assert not env.contains("HSYNC_SERVER_CERT_FINGERPRINT")
        assert not env.contains("HSYNC_SERVER_FINGERPRINTS")

    def test_rendezvous_pin_is_not_exported_as_env(self):
        # The pin lives in the shared known-hosts store, not in a GUI-only env
        # var: a stale HSYNC_RENDEZVOUS_SERVER_FINGERPRINTS setting must not be sent.
        env = self._env_with(
            {
                "p2p/rendezvous_server_endpoints": "rdv.example.net",
                "p2p/rendezvous_server_fingerprints": "sha256:" + "0" * 64,
                "p2p/rendezvous_server_trust": "strict",
            }
        )
        assert not env.contains("HSYNC_RENDEZVOUS_SERVER_FINGERPRINTS")
        assert env.value("HSYNC_RENDEZVOUS_SERVER_TRUST") == "strict"

    def test_no_values_inserts_nothing(self):
        env = self._env_with({})
        assert not env.contains("HSYNC_SERVER_URL")
        assert not env.contains("HSYNC_NTP_HOSTS")
        assert not env.contains("HSYNC_RENDEZVOUS_SERVER_ENDPOINTS")

    def test_gui_value_overrides_ambient(self):
        # The GUI setting is the user's explicit choice: insert() overwrites
        # any pre-existing ambient value.
        env = QProcessEnvironment()
        env.insert("HSYNC_NTP_HOSTS", "ambient.local")
        apply_settings_env(env, _EnvFakeSettings({"p2p/ntp_hosts": "gui.local"}))
        assert env.value("HSYNC_NTP_HOSTS") == "gui.local"


class _TpSignal:
    def connect(self, *_args, **_kwargs):
        pass


class _TpProcess:
    """QProcess stand-in recording the channel mode, environment and argv."""

    def __init__(self, _parent=None):
        self.channel_mode = None
        self.env = None
        self.argv = None
        self.create_process_modifiers = []
        self.readyReadStandardOutput = _TpSignal()
        self.readyReadStandardError = _TpSignal()
        self.finished = _TpSignal()
        self.errorOccurred = _TpSignal()

    def setProcessChannelMode(self, mode):
        self.channel_mode = mode

    def setProcessEnvironment(self, env):
        self.env = env

    def setCreateProcessArgumentsModifier(self, modifier):
        self.create_process_modifiers.append(modifier)

    def start(self, _binary, args):
        self.argv = list(args)

    def waitForStarted(self, _ms):
        return True


class _TpEnv:
    """Minimal QProcessEnvironment stand-in."""

    def __init__(self):
        self.vars: dict[str, str] = {}

    @classmethod
    def systemEnvironment(cls):
        return cls()

    def insert(self, key, value):
        self.vars[key] = value

    def remove(self, key):
        self.vars.pop(key, None)

    def keys(self):
        return list(self.vars)

    def value(self, key, default=""):
        return self.vars.get(key, default)


class _TpSettings:
    """Minimal QSettings stand-in backed by a dict."""

    def __init__(self, values):
        self._values = dict(values)

    def value(self, key, default=None, type=None):  # noqa: A002 - Qt signature
        return self._values.get(key, default)

    def setValue(self, key, value):
        self._values[key] = value


class TestSubprocessTransport:
    """Secret/event transport: POSIX pipe fds, Windows environment + stderr.

    Regression: Windows cannot inherit the pipe fds the POSIX path relies on
    (``CreateProcess`` does not carry the C runtime fd table, and the
    PyInstaller one-file bootloader re-exec drops them), so a configured P2P key
    never reached the client and the sync aborted with the keyless-P2P error;
    the events channel was dead too.
    """

    @pytest.fixture
    def spawn(self, monkeypatch):
        settings = _TpSettings({"p2p/enabled": True, "p2p/key_mode": "passphrase"})
        store_secret(
            "p2p/key",
            "correct horse battery staple",
            settings=settings,
            account="shares/s1/p2p/key",
        )
        created: dict[str, _TpProcess] = {}

        def _factory(_parent=None):
            proc = _TpProcess()
            created["proc"] = proc
            return proc

        # ``start`` reads ``QProcess.ProcessChannelMode`` off the patched name.
        _factory.ProcessChannelMode = QProcess.ProcessChannelMode  # type: ignore[attr-defined]

        monkeypatch.setattr(process_module, "app_settings", lambda: settings)
        monkeypatch.setattr(process_module, "QProcess", _factory)
        monkeypatch.setattr(process_module, "QProcessEnvironment", _TpEnv)
        monkeypatch.setattr(process_module, "write_secret_pipe", lambda _secret: 99)
        monkeypatch.setattr(process_module.os, "pipe", lambda: (100, 101))
        monkeypatch.setattr(process_module.os, "set_inheritable", lambda *_a: None)
        # The engine closes the fake fds after start; never touch real ones.
        monkeypatch.setattr(process_module.os, "close", lambda *_a: None)
        monkeypatch.setattr(HsyncEngine, "_open_events_channel", lambda self, _fd: None)
        return created

    def test_windows_delivers_secret_via_env_and_events_via_stderr(self, qtbot, monkeypatch, spawn):
        monkeypatch.setattr(process_module, "_IS_WINDOWS", True)
        engine = HsyncEngine(binary_path="/fake/hsync")
        assert engine.start(["p2p", "-b", "shared", "-p", "/tmp"])

        proc = spawn["proc"]
        assert proc.channel_mode == QProcess.ProcessChannelMode.SeparateChannels
        assert "--p2p-passphrase-fd" not in proc.argv
        assert proc.argv[proc.argv.index("--events-json-fd") + 1] == "2"
        assert proc.env.vars["HSYNC_P2P_PASSPHRASE"] == "correct horse battery staple"
        assert "HSYNC_P2P_KEY" not in proc.env.vars

    def test_running_changed_reports_the_start_and_the_end(self, qtbot, monkeypatch, spawn):
        monkeypatch.setattr(process_module, "_IS_WINDOWS", False)
        engine = HsyncEngine(binary_path="/fake/hsync")
        changes = _capture(engine.running_changed)

        assert engine.start(["p2p", "-b", "shared", "-p", "/tmp"])
        # The run ends on the real Qt names.
        monkeypatch.setattr(process_module, "QProcess", QProcess)
        engine._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert changes == [(True,), (False,)]

    def test_running_changed_reports_a_stop_timeout(self, qtbot, monkeypatch, spawn):
        monkeypatch.setattr(process_module, "_IS_WINDOWS", False)
        engine = HsyncEngine(binary_path="/fake/hsync")
        assert engine.start(["p2p", "-b", "shared", "-p", "/tmp"])
        monkeypatch.setattr(engine, "_kill_process_tree", lambda: None)
        monkeypatch.setattr(HsyncEngine, "_detach_abandoned_process", staticmethod(lambda _p: None))
        changes = _capture(engine.running_changed)
        engine._stopping = True

        engine._on_stop_safety_elapsed()

        assert changes == [(False,)]

    def test_windows_snapshot_redacts_the_secret_environment(self, qtbot, monkeypatch, spawn):
        monkeypatch.setattr(process_module, "_IS_WINDOWS", True)
        engine = HsyncEngine(binary_path="/fake/hsync")
        prepared = _capture(engine.command_prepared)

        assert engine.start(["p2p", "-b", "shared", "-p", "/tmp"])

        snapshot = engine.last_launch
        assert snapshot is not None
        assert snapshot.args == tuple(spawn["proc"].argv)
        assert ("HSYNC_P2P_PASSPHRASE", "****") in snapshot.env
        assert "correct horse battery staple" not in snapshot.to_text()
        assert prepared
        assert prepared[0][0].endswith(f"(env: {len(snapshot.env)})")

    def test_posix_keeps_fd_secret_and_fd_events(self, qtbot, monkeypatch, spawn):
        monkeypatch.setattr(process_module, "_IS_WINDOWS", False)
        engine = HsyncEngine(binary_path="/fake/hsync")
        assert engine.start(["p2p", "-b", "shared", "-p", "/tmp"])

        proc = spawn["proc"]
        assert proc.channel_mode == QProcess.ProcessChannelMode.MergedChannels
        assert proc.argv[proc.argv.index("--p2p-passphrase-fd") + 1] == "99"
        assert proc.argv[proc.argv.index("--events-json-fd") + 1] == "101"
        assert "HSYNC_P2P_PASSPHRASE" not in proc.env.vars

    def test_posix_snapshot_contains_the_transport_flags_but_no_secret(
        self, qtbot, monkeypatch, spawn
    ):
        monkeypatch.setattr(process_module, "_IS_WINDOWS", False)
        engine = HsyncEngine(binary_path="/fake/hsync")

        assert engine.start(["p2p", "-b", "shared", "-p", "/tmp"])

        snapshot = engine.last_launch
        assert snapshot is not None
        assert "--p2p-passphrase-fd" in snapshot.args
        assert "--events-json-fd" in snapshot.args
        assert "HSYNC_P2P_PASSPHRASE" not in dict(snapshot.env)
        assert "correct horse battery staple" not in snapshot.to_text()

    def test_windows_stderr_channel_parses_events_and_logs_the_rest(self, qtbot):
        engine = HsyncEngine(binary_path="/fake/hsync")
        events = _capture(engine.status_changed)
        logs = _capture(engine.log_received)
        payload = (
            json.dumps(build_event(UiEventName.status, status="connected"))
            + "\n"
            + "Traceback (most recent call last):\n"
        )
        engine._process = _StderrProcess(payload)
        engine._on_events_channel_stderr()
        assert events == [("connected",)]
        assert logs == [("Traceback (most recent call last):",)]

    def test_windows_stderr_non_events_reach_failure_capture(self, qtbot):
        """Non-event stderr lines must feed the startup tail and recent errors.

        Regression: on POSIX stderr was merged into stdout and captured by
        ``_on_stdout``; the Windows stderr transport must reach the same
        collectors, or a stderr-only startup failure shows an empty reason.
        """
        engine = HsyncEngine(binary_path="/fake/hsync")
        assert not engine._ready
        payload = format_log_line("ERROR", "boom: bad option") + "\nusage: hsync\n"
        engine._process = _StderrProcess(payload)
        engine._on_events_channel_stderr()
        assert "usage: hsync" in engine._startup_tail
        assert any("boom: bad option" in message for message in engine._recent_errors)

    def test_a_launch_profile_replaces_settings_and_carries_the_secret(
        self, qtbot, monkeypatch, spawn
    ):
        """A temporary share never reads QSettings and never leaks a stale HSYNC_*."""
        leaky = _TpEnv()
        leaky.vars["HSYNC_SERVER_URL"] = "https://persistent.example"
        leaky.vars["PATH"] = "/usr/bin"
        monkeypatch.setattr(
            process_module.QProcessEnvironment, "systemEnvironment", classmethod(lambda cls: leaky)
        )
        monkeypatch.setattr(process_module, "_IS_WINDOWS", False)
        engine = HsyncEngine(binary_path="/fake/hsync")
        profile = EngineLaunchProfile(
            env={
                "HSYNC_STATE_DIR": "/tmp/share-state",
                "HSYNC_LOCKS_DIR": "/tmp/share-state/locks",
            },
            p2p_passphrase="session passphrase value",
        )
        assert engine.start(["p2p", "-b", "share", "-p", "/tmp"], profile=profile)

        proc = spawn["proc"]
        assert proc.env.vars == {
            "HSYNC_STATE_DIR": "/tmp/share-state",
            "HSYNC_LOCKS_DIR": "/tmp/share-state/locks",
            "PATH": "/usr/bin",
        }
        assert proc.argv[proc.argv.index("--p2p-passphrase-fd") + 1] == "99"
        assert "--allow-unauthenticated-p2p" not in proc.argv
        snapshot = engine.last_launch
        assert snapshot is not None
        assert ("HSYNC_STATE_DIR", "/tmp/share-state") in snapshot.env
        assert ("HSYNC_SERVER_URL", "https://persistent.example") not in snapshot.env
        assert "session passphrase value" not in proc.argv

    def test_a_profile_is_applied_without_system_environment_keys(self, qtbot, monkeypatch, spawn):
        """Sanitization only removes HSYNC_*; the platform environment survives."""
        monkeypatch.setattr(process_module, "_IS_WINDOWS", False)
        engine = HsyncEngine(binary_path="/fake/hsync")
        profile = EngineLaunchProfile(env={"HSYNC_STATE_DIR": "/tmp/state"})
        assert engine.start(["p2p", "-b", "share", "-p", "/tmp"], profile=profile)
        proc = spawn["proc"]
        assert proc.env.vars.get("HSYNC_STATE_DIR") == "/tmp/state"
        assert "HSYNC_P2P_KEY" not in proc.env.vars
        assert "HSYNC_P2P_PASSPHRASE" not in proc.env.vars

    def test_a_secretless_profile_sends_no_secret_and_no_keyless_flag(
        self, qtbot, monkeypatch, spawn
    ):
        monkeypatch.setattr(process_module, "_IS_WINDOWS", True)
        engine = HsyncEngine(binary_path="/fake/hsync")
        profile = EngineLaunchProfile(env={"HSYNC_STATE_DIR": "/tmp/state"})
        assert engine.start(["p2p", "-b", "share", "-p", "/tmp"], profile=profile)
        proc = spawn["proc"]
        assert "--p2p-passphrase-fd" not in proc.argv
        assert "HSYNC_P2P_PASSPHRASE" not in proc.env.vars
        assert "--allow-unauthenticated-p2p" not in proc.argv

    @pytest.mark.parametrize(
        ("key_mode", "option", "env_var"),
        [
            ("passphrase", "--p2p-passphrase-fd", "HSYNC_P2P_PASSPHRASE"),
            ("raw", "--p2p-key-fd", "HSYNC_P2P_KEY"),
        ],
    )
    def test_p2p_secret_mappings_agree(self, key_mode, option, env_var):
        """The fd flag and the env var must split on the same mode."""
        assert p2p_secret_option(key_mode) == option
        assert p2p_secret_env_var(key_mode) == env_var

    def test_child_gets_a_no_console_modifier(self, qtbot, monkeypatch):
        """On Windows the QProcess child is created with CREATE_NO_WINDOW.

        A ``--windowed`` parent has no console, so without the modifier the
        console client would open its own window for the whole sync.
        """
        monkeypatch.setattr(process_module, "create_no_window", lambda: 0x08000000)
        engine = HsyncEngine(binary_path="/fake/hsync")

        class _Proc:
            def __init__(self):
                self.modifiers = []

            def setCreateProcessArgumentsModifier(self, modifier):
                self.modifiers.append(modifier)

        class _Args:
            flags = 0

        proc = _Proc()
        engine._configure_no_console(proc)
        assert len(proc.modifiers) == 1
        args = _Args()
        proc.modifiers[0](args)
        assert args.flags == 0x08000000
        assert engine._create_process_modifier is proc.modifiers[0]

    def test_missing_qt_modifier_api_is_a_noop(self, qtbot):
        """A wheel without the Windows-only API must not break startup."""
        engine = HsyncEngine(binary_path="/fake/hsync")
        engine._configure_no_console(object())
        assert engine._create_process_modifier is None


class TestHandleEvent:
    """The structured events channel maps each event 1:1 to a Qt signal."""

    @pytest.fixture
    def engine(self, qtbot):
        """A HsyncEngine with a fixed binary path (no rendezvous side effects)."""
        return HsyncEngine(binary_path="/fake/hsync")

    def test_status_event(self, engine):
        out = _capture(engine.status_changed)
        engine._handle_event(build_event(UiEventName.status, status="connected"))
        assert out == [("connected",)]

    def test_peers_event_dedupes(self, engine):
        out = _capture(engine.peers_changed)
        engine._handle_event(build_event(UiEventName.peers, total=5, connected=3))
        engine._handle_event(build_event(UiEventName.peers, total=5, connected=3))
        engine._handle_event(build_event(UiEventName.peers, total=5, connected=5))
        assert out == [(3, 5), (5, 5)]

    def test_role_event_dedupes(self, engine):
        out = _capture(engine.master_changed)
        engine._handle_event(build_event(UiEventName.role, is_master=True))
        engine._handle_event(build_event(UiEventName.role, is_master=True))
        engine._handle_event(build_event(UiEventName.role, is_master=False))
        assert out == [(True,), (False,)]

    def test_the_comparison_markers_map_to_their_signals(self, engine):
        """The requester's preview pair and the serving side's pass pair stay apart."""
        started = _capture(engine.preview_started)
        ended = _capture(engine.preview_ended)
        pass_started = _capture(engine.status_pass_started)
        pass_ended = _capture(engine.status_pass_ended)

        engine._handle_event(
            build_event(
                UiEventName.comparison_start,
                comparison_id="p1",
                producer="preview",
            )
        )
        engine._handle_event(
            build_event(
                UiEventName.comparison_end,
                comparison_id="p1",
                producer="preview",
                outcome="complete",
            )
        )
        engine._handle_event(
            build_event(
                UiEventName.comparison_start,
                comparison_id="s1",
                producer="serving",
            )
        )
        engine._handle_event(
            build_event(
                UiEventName.comparison_end,
                comparison_id="s1",
                producer="serving",
                outcome="complete",
            )
        )

        assert started[0][0]["producer"] == "preview"
        assert ended[0][0]["producer"] == "preview"
        assert pass_started[0][0]["producer"] == "serving"
        assert pass_ended[0][0]["producer"] == "serving"

    def test_a_device_status_row_carries_its_comparison_id(self, engine):
        """The desktop must be able to drop a row from a superseded pass."""
        out = _capture(engine.device_status)
        engine._handle_event(
            build_event(
                UiEventName.device_status,
                peer_cid="A" * 21,
                pending_here=2,
                pending_there=1,
                held=5,
                comparison_id="p1",
            )
        )

        assert out == [("A" * 21, 2, 1, 5, "p1")]

    def test_the_applied_plan_pair_maps_to_its_signals(self, engine):
        """The applied cycle's queue is its own pair, not the preview's."""
        started = _capture(engine.preview_started)
        ended = _capture(engine.preview_ended)
        plan_started = _capture(engine.sync_plan_started)
        plan_ended = _capture(engine.sync_plan_ended)

        engine._handle_event(build_event(UiEventName.sync_plan_start))
        engine._handle_event(build_event(UiEventName.sync_plan_end))

        assert plan_started == [("",)]
        assert plan_ended == [("",)]
        assert started == []
        assert ended == []

    def test_rendezvous_event(self, engine):
        out = _capture(engine.rendezvous_changed)
        engine._handle_event(
            build_event(UiEventName.rendezvous, plan="rendezvous", rendezvous="rdv.example.net")
        )
        engine._handle_event(build_event(UiEventName.rendezvous, plan="mdns"))
        assert out == [("rendezvous", "rdv.example.net"), ("mdns", "")]

    def test_bucket_and_group_events(self, engine):
        buckets = _capture(engine.bucket_detected)
        groups = _capture(engine.group_detected)
        engine._handle_event(build_event(UiEventName.bucket, bucket="b1"))
        engine._handle_event(build_event(UiEventName.group, group="g1"))
        assert buckets == [("b1",)]
        assert groups == [("g1",)]

    def test_session_event_sets_cid(self, engine):
        engine._handle_event(build_event(UiEventName.session, cid="abc123"))
        assert engine._cid == "abc123"

    def test_server_event_extracts_hostname(self, engine):
        engine._handle_event(build_event(UiEventName.server, url="https://example.com:8443/x"))
        assert engine._server_ip == "example.com"

    def test_auth_events_emit_the_matching_signals(self, engine):
        errors = _capture(engine.auth_error_occurred)
        required = _capture(engine.auth_required_occurred)
        statuses = _capture(engine.status_changed)
        engine._handle_event(build_event(UiEventName.auth_error, message="Invalid API key"))
        engine._handle_event(build_event(UiEventName.auth_required, message="key required"))
        assert errors == [("Invalid API key", "")]
        assert required == [("key required",)]
        # Both auth failures put the UI into the error state.
        assert statuses == [("error",)]

    def test_security_rejected_event(self, engine):
        out = _capture(engine.security_rejected)
        engine._handle_event(
            build_event(
                UiEventName.security_rejected,
                op="download",
                path="../../etc/passwd",
                message="unsafe remote path rejected",
            )
        )
        assert out == [("download", "../../etc/passwd", "unsafe remote path rejected")]

    def test_transfer_download(self, engine):
        out = _capture(engine.file_transferred)
        engine._handle_event(
            build_event(UiEventName.transfer, op="download", file="f.txt", size=2048)
        )
        assert out == [("↓", "f.txt", 2048, "")]
        assert engine.stats.files_received == 1
        assert engine.stats.bytes_received == 2048

    def test_transfer_upload(self, engine):
        out = _capture(engine.file_transferred)
        engine._handle_event(
            build_event(UiEventName.transfer, op="upload", file="f.txt", size=1024)
        )
        assert out == [("↑", "f.txt", 1024, "")]
        assert engine.stats.files_sent == 1
        assert engine.stats.bytes_sent == 1024

    def test_transfer_delete(self, engine):
        out = _capture(engine.file_transferred)
        engine._handle_event(build_event(UiEventName.transfer, op="delete", file="f.txt"))
        assert out == [("✕", "f.txt", 0, "")]

    def test_rename_event(self, engine):
        out = _capture(engine.file_renamed)
        engine._handle_event(build_event(UiEventName.rename, src="old.txt", dst="new.txt"))
        assert out == [("old.txt", "new.txt")]

    def test_repeated_transfer_counts_one_file(self, engine):
        """Ten transfers of one path are one distinct file; bytes keep summing."""
        engine._handle_event(
            build_event(UiEventName.transfer, op="download", file="f.txt", size=10)
        )
        engine._handle_event(build_event(UiEventName.transfer, op="download", file="f.txt", size=5))
        assert engine.stats.files_received == 1
        assert engine.stats.bytes_received == 15

    def test_rename_then_reupload_keeps_one_file(self, engine):
        """The engine follows a rename so a later transfer is not a new file."""
        engine._handle_event(build_event(UiEventName.transfer, op="upload", file="a.txt", size=1))
        engine._handle_event(build_event(UiEventName.rename, src="a.txt", dst="b.txt"))
        engine._handle_event(build_event(UiEventName.transfer, op="upload", file="b.txt", size=1))
        assert engine.stats.files_sent == 1

    def test_absolute_path_under_root_is_one_key(self, engine):
        """An absolute transfer path and its relative sibling collapse to one."""
        engine.local_root = "/bucket"
        engine._handle_event(
            build_event(UiEventName.transfer, op="download", file="/bucket/dir/f.txt", size=1)
        )
        engine._handle_event(
            build_event(UiEventName.transfer, op="download", file="dir/f.txt", size=1)
        )
        assert engine.stats.files_received == 1

    def test_transfer_emits_a_bucket_relative_path(self, engine):
        """The UI gets the relative key, not the client's absolute path."""
        engine.local_root = "/bucket"
        out = _capture(engine.file_transferred)
        engine._handle_event(
            build_event(UiEventName.transfer, op="download", file="/bucket/dir/f.txt", size=1)
        )
        assert out == [("↓", "dir/f.txt", 1, "")]

    def test_windows_absolute_path_is_relativized(self, engine):
        """A forward-slash absolute path under a backslash root still collapses."""
        engine.local_root = "C:\\Users\\x\\hsync"
        out = _capture(engine.file_transferred)
        engine._handle_event(
            build_event(
                UiEventName.transfer,
                op="upload",
                file="C:/Users/x/hsync/sub/f.txt",
                size=1,
            )
        )
        assert out == [("↑", "sub/f.txt", 1, "")]

    def test_progress_emits_a_bucket_relative_path(self, engine):
        engine.local_root = "/bucket"
        out = _capture(engine.file_progress)
        engine._handle_event(
            build_event(
                UiEventName.progress,
                file="/bucket/dir/f.txt",
                transferred=1,
                total=2,
                op="download",
            )
        )
        assert out == [("dir/f.txt", 1, 2, "download", "", "")]

    def test_rename_emits_bucket_relative_paths(self, engine):
        engine.local_root = "/bucket"
        out = _capture(engine.file_renamed)
        engine._handle_event(
            build_event(UiEventName.rename, src="/bucket/old.txt", dst="/bucket/new.txt")
        )
        assert out == [("old.txt", "new.txt")]

    def test_transfer_failed_emits_a_bucket_relative_path(self, engine):
        engine.local_root = "/bucket"
        out = _capture(engine.transfer_failed)
        engine._handle_event(
            build_event(
                UiEventName.transfer_failed,
                op="download",
                file="/bucket/dir/f.txt",
                message="boom",
            )
        )
        assert out == [("download", "dir/f.txt", "boom", "")]

    def test_dir_created_event(self, engine):
        out = _capture(engine.directory_created)
        engine._handle_event(build_event(UiEventName.dir_created, path="newdir/"))
        assert out == [("newdir/",)]

    def test_dir_status_event(self, engine):
        """An empty directory's own verdict reaches the window under its path."""
        dirs = _capture(engine.directory_status)
        engine._handle_event(
            build_event(UiEventName.dir_status, path="docs/empty", state="to_upload")
        )
        engine._handle_event(build_event(UiEventName.dir_status, path="docs/empty", state=""))
        engine._handle_event(build_event(UiEventName.dir_status, path="", state="synced"))
        assert dirs == [("docs/empty", "to_upload", "")]

    def test_progress_event(self, engine):
        out = _capture(engine.file_progress)
        engine._handle_event(
            build_event(UiEventName.progress, file="f.txt", transferred=10, total=100)
        )
        assert out == [("f.txt", 10, 100, "", "", "")]

    def test_sync_complete_event(self, engine):
        """The cycle counters reach the window, so it reports what the engine did."""
        out = _capture(engine.sync_completed)
        engine._handle_event(
            build_event(
                UiEventName.sync_complete,
                downloaded=2,
                uploaded=1,
                deleted=1,
                renamed=1,
                skipped=3,
                failed=0,
                conflicts=1,
            )
        )
        assert out == [
            (
                {
                    "downloaded": 2,
                    "uploaded": 1,
                    "deleted": 1,
                    "renamed": 1,
                    "skipped": 3,
                    "failed": 0,
                    "conflicts": 1,
                },
            )
        ]

    def test_folder_size_event(self, engine):
        out = _capture(engine.folder_size_changed)
        engine._handle_event(
            build_event(UiEventName.folder_size, local_bytes=1024, total_bytes=4096)
        )
        assert out == [(1024, 4096)]

    def test_an_event_schema_mismatch_is_reported_once(self, engine):
        out = _capture(engine.error_occurred)
        engine._consume_event_lines(
            '{"schema_version": 2, "event": "file_status", "state": "synced"}\n'
            '{"schema_version": 2, "event": "file_status", "state": "synced"}\n'
        )
        assert len(out) == 1
        assert out[0][1:] == ("process", "schema_mismatch", "")

    def test_error_event(self, engine):
        out = _capture(engine.error_occurred)
        engine._handle_event(build_event(UiEventName.error, message="boom"))
        assert out == [("boom", "", "", "")]

    def test_error_event_carries_its_reason(self, engine):
        """A tagged error (e.g. a connection failure) keeps its reason and code."""
        out = _capture(engine.error_occurred)
        engine._handle_event(
            build_event(
                UiEventName.error, message="unreachable", reason="connection", code="refused"
            )
        )
        assert out == [("unreachable", "connection", "refused", "")]

    def test_connection_error_without_a_code_keeps_an_empty_code(self, engine):
        """An older client sends no code: the desktop must not invent one."""
        out = _capture(engine.error_occurred)
        engine._handle_event(
            build_event(UiEventName.error, message="unreachable", reason="connection")
        )
        assert out == [("unreachable", "connection", "", "")]

    def test_transfer_failed_event(self, engine):
        out = _capture(engine.transfer_failed)
        engine._handle_event(
            build_event(
                UiEventName.transfer_failed,
                op="upload",
                file="f.txt",
                message="gave up",
            )
        )
        assert out == [("upload", "f.txt", "gave up", "")]

    def test_transfer_deferred_emits_its_streak_and_window(self, engine):
        """A deferral reaches the window as facts, under the bucket-relative path."""
        engine.local_root = "/bucket"
        deferred = _capture(engine.transfer_deferred)
        failed = _capture(engine.transfer_failed)
        engine._handle_event(
            build_event(
                UiEventName.transfer_deferred,
                op="download",
                file="/bucket/dir/grew.bin",
                attempts=2,
                retry_in=2.0,
            )
        )
        assert deferred == [("download", "dir/grew.bin", 2, 2.0, "")]
        # It is not a failure: the two outcomes never mix.
        assert failed == []

    def test_sync_paused_event(self, engine):
        out = _capture(engine.sync_paused)
        engine._handle_event(
            build_event(
                UiEventName.sync_paused,
                reason="master exposes an empty bucket",
                deletes=42,
                local=100,
                side="local",
            )
        )
        assert out == [("master exposes an empty bucket", 42, 100, "local")]

    def test_path_not_found_event(self, engine):
        paths = _capture(engine.path_not_found)
        status = _capture(engine.status_changed)
        engine._handle_event(build_event(UiEventName.path_not_found, path="/missing"))
        assert paths == [("/missing",)]
        assert status == [("error",)]

    def test_master_conflict_event(self, engine):
        out = _capture(engine.master_conflict)
        engine._handle_event(
            build_event(
                UiEventName.master_conflict,
                conflict_type="conflict_lost",
                peer_cid="cid1",
                peer_address="1.2.3.4",
            )
        )
        assert out == [("conflict_lost", "cid1", "1.2.3.4")]

    def test_no_master_event(self, engine):
        out = _capture(engine.no_master_warning)
        engine._handle_event(build_event(UiEventName.no_master, elapsed=60))
        assert len(out) == 1

    def test_no_peers_event(self, engine):
        """A p2p one-shot that found no peer is surfaced as its own signal."""
        out = _capture(engine.no_peers_warning)
        engine._handle_event(build_event(UiEventName.no_peers, message="none"))
        assert out == [("none",)]

    def test_duplicate_identity_event(self, engine):
        out = _capture(engine.duplicate_identity)
        engine._handle_event(
            build_event(
                UiEventName.duplicate_identity,
                peer_cid="cid1",
                peer_address="1.2.3.4",
            )
        )
        assert out == [("cid1", "1.2.3.4")]

    def test_pairing_needed_event(self, engine):
        out = _capture(engine.pairing_needed)
        engine._handle_event(
            build_event(
                UiEventName.pairing_needed,
                scope="master",
                peer_cid="cid1",
                peer_address="1.2.3.4",
                fingerprint="a" * 64,
            )
        )
        assert out == [("master", "cid1", "1.2.3.4", "a" * 64)]

    def test_fingerprint_changed_event(self, engine):
        out = _capture(engine.fingerprint_changed)
        engine._handle_event(
            build_event(
                UiEventName.fingerprint_changed,
                scope="rendezvous",
                peer_address="rdv.example.net:443",
                fingerprint="b" * 64,
            )
        )
        assert out == [("rendezvous", "", "rdv.example.net:443", "b" * 64)]

    def test_unknown_event_is_ignored(self, engine):
        # Should not raise and should emit nothing observable.
        out = _capture(engine.status_changed)
        engine._handle_event({"schema_version": 1, "ts": "x", "event": "nope"})
        assert out == []

    def test_malformed_event_does_not_raise(self, engine):
        # A wrong-typed payload is swallowed and reported on its own signal.
        errors = _capture(engine.event_error)
        logs = _capture(engine.log_received)
        engine._handle_event({"schema_version": 1, "ts": "x", "event": "peers", "connected": "NaN"})
        assert errors and "peers" in errors[0][0]
        # The payload is not a client log line: the window renders it as its own
        # ``[EVENT ERROR]`` line, so nothing enters the raw log feed.
        assert logs == []


class TestWriteSecretPipe:
    """Secret pipe fds must survive QProcess fork+exec (not CLOEXEC)."""

    def test_read_fd_is_inheritable_and_delivers_eof(self):
        fd = write_secret_pipe("secret-value")
        try:
            assert os.get_inheritable(fd) is True
            assert os.read(fd, 64) == b"secret-value"
            assert os.read(fd, 64) == b""
        finally:
            os.close(fd)


class TestP2pSecretOption:
    """The fd flag follows the stored secret's input mode."""

    def test_passphrase_mode_uses_the_passphrase_fd(self):
        assert p2p_secret_option("passphrase") == "--p2p-passphrase-fd"

    def test_raw_and_legacy_modes_use_the_key_fd(self):
        assert p2p_secret_option("raw") == "--p2p-key-fd"
        assert p2p_secret_option("") == "--p2p-key-fd"


class TestP2pSecretMode:
    """A secret below the client's raw-key floor can only be a shared password."""

    def test_a_secret_at_the_floor_stays_a_raw_key(self):
        from hsync_common.protocol.rdv_tokens import MIN_GROUP_KEY_CHARS

        secret = "k" * MIN_GROUP_KEY_CHARS

        assert p2p_secret_mode(secret, "raw") == "raw"

    def test_a_short_raw_secret_is_used_as_a_passphrase(self):
        """Legacy ``key_mode=raw`` with a short value must not abort the engine.

        Regression: the client rejects a raw key shorter than
        ``MIN_GROUP_KEY_CHARS``, so a stored 15-char secret started every sync
        with "group key must be at least 32 characters (got 15)" and the log
        panel never showed more than the startup lines.
        """
        assert p2p_secret_mode("shortkey15chars", "raw") == "passphrase"

    def test_a_stored_passphrase_stays_a_passphrase(self):
        assert p2p_secret_mode("k" * 64, "passphrase") == "passphrase"

    def test_a_legacy_install_without_a_mode_is_normalised(self):
        assert p2p_secret_mode("shortkey15chars", "") == "passphrase"
        assert p2p_secret_mode("k" * 64, "") == "raw"


class _FakeSignal:
    """Records ``disconnect()`` calls on the fake process signals."""

    def __init__(self) -> None:
        self.disconnects = 0

    def disconnect(self) -> None:
        self.disconnects += 1


class _FakeProcess:
    """Minimal stand-in for QProcess around the stop paths."""

    def __init__(self, *, finishes: bool = True, pid: int = 4242) -> None:
        self._finishes = finishes
        self._pid = pid
        self.terminated = 0
        self.killed = 0
        self.wait_calls: list[int] = []
        self.finished = _FakeSignal()
        self.readyReadStandardOutput = _FakeSignal()
        self.errorOccurred = _FakeSignal()

    def processId(self) -> int:
        return self._pid

    def terminate(self) -> None:
        self.terminated += 1

    def kill(self) -> None:
        self.killed += 1

    def waitForFinished(self, msecs: int) -> bool:
        self.wait_calls.append(msecs)
        return self._finishes


class TestProcessTreeSignalling:
    """Stop escalation must reach the whole process tree, not just the QProcess child.

    A PyInstaller one-file client is a bootloader whose forked payload owns the
    instance lock; signalling only the bootloader would orphan a live lock
    holder and make the next start fail with "already syncing".
    """

    @staticmethod
    def _parent_table() -> dict[int, int]:
        # 1 -> 2, 3 ; 2 -> 4 ; 4 -> 5 ; plus an unrelated subtree 7 -> 8
        return {2: 1, 3: 1, 4: 2, 5: 4, 8: 7}

    def test_descendants_are_deepest_first_and_exclude_the_root(self, monkeypatch):
        monkeypatch.setattr(process_module, "_read_process_parents", self._parent_table)

        result = list_process_descendants(1)

        assert set(result) == {2, 3, 4, 5}
        assert 1 not in result
        positions = {pid: i for i, pid in enumerate(result)}
        for parent, child in ((2, 4), (4, 5)):
            assert positions[child] < positions[parent]

    def test_descendants_ignore_unrelated_processes(self, monkeypatch):
        monkeypatch.setattr(process_module, "_read_process_parents", self._parent_table)

        assert list_process_descendants(7) == [8]
        assert list_process_descendants(99) == []
        assert list_process_descendants(5) == []

    def test_parent_table_is_empty_on_windows(self, monkeypatch):
        monkeypatch.setattr(process_module, "_IS_WINDOWS", True)

        assert process_module._read_process_parents() == {}

    def test_signal_tree_reaches_leaves_first_and_skips_missing_pids(self, monkeypatch):
        killed: list[int] = []
        monkeypatch.setattr(process_module, "_read_process_parents", self._parent_table)

        def fake_kill(target: int, signum: int) -> None:
            if target == 4:  # already exited mid-escalation
                raise ProcessLookupError
            killed.append(target)

        monkeypatch.setattr(process_module.os, "kill", fake_kill)

        _signal_process_tree(1, signal.SIGTERM)

        assert 4 not in killed
        assert set(killed) == {1, 2, 3, 5}
        positions = {pid: i for i, pid in enumerate(killed)}
        for parent, child in ((1, 2), (1, 3), (2, 5)):
            assert positions[child] < positions[parent]

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX signals; Windows uses taskkill",
    )
    def test_send_stop_signal_covers_the_child_and_its_tree(self, monkeypatch):
        fake = _FakeProcess(pid=4242)
        engine = HsyncEngine()
        engine._process = fake
        signalled: list[tuple[int, int]] = []
        monkeypatch.setattr(
            process_module,
            "_signal_process_tree",
            lambda pid, signum: signalled.append((pid, signum)),
        )

        engine._send_stop_signal()

        assert signalled == [(4242, signal.SIGTERM)]
        assert fake.terminated == 0

    def test_send_stop_signal_falls_back_to_terminate_without_a_pid(self, monkeypatch):
        fake = _FakeProcess(pid=0)
        engine = HsyncEngine()
        engine._process = fake
        monkeypatch.setattr(
            process_module,
            "_signal_process_tree",
            lambda pid, signum: pytest.fail("tree kill attempted without a pid"),
        )

        engine._send_stop_signal()

        assert fake.terminated == 1

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX SIGKILL; Windows uses taskkill",
    )
    def test_kill_process_tree_signals_the_child_and_its_descendants(self, monkeypatch):
        fake = _FakeProcess(pid=4242)
        engine = HsyncEngine()
        engine._process = fake
        signalled: list[tuple[int, int]] = []
        monkeypatch.setattr(
            process_module,
            "_signal_process_tree",
            lambda pid, signum: signalled.append((pid, signum)),
        )

        engine._kill_process_tree()

        assert signalled == [(4242, signal.SIGKILL)]
        assert fake.killed == 0  # the OS-level kill replaces QProcess.kill()

    def test_kill_process_tree_falls_back_to_kill_without_a_pid(self):
        fake = _FakeProcess(pid=0)
        engine = HsyncEngine()
        engine._process = fake

        engine._kill_process_tree()

        assert fake.killed == 1

    def test_send_stop_signal_asks_stdin_stop_on_windows(self, monkeypatch):
        fake = _FakeProcess(pid=4242)
        engine = HsyncEngine()
        engine._process = fake
        engine._running = True
        kills: list[int] = []
        commands: list[dict] = []
        monkeypatch.setattr(process_module, "_taskkill_tree", kills.append)
        monkeypatch.setattr(engine, "_send_command", commands.append)
        monkeypatch.setattr(process_module, "_IS_WINDOWS", True)

        engine._send_stop_signal()

        # A console child gets no WM_CLOSE or control event: the graceful step is
        # the stdin STOP command; taskkill is left to the grace escalation.
        assert commands == [{"cmd": "STOP"}]
        assert kills == []

    def test_allow_empty_folder_deletion_sends_the_confirmation(self, monkeypatch):
        """The confirmation reaches the client as its own one-shot command."""
        commands: list[dict] = []
        engine = HsyncEngine()
        monkeypatch.setattr(engine, "_send_command", commands.append)

        engine.allow_empty_folder_deletion()

        assert commands == [{"cmd": "ALLOW_EMPTY_FOLDER_DELETION"}]

    def test_kill_process_tree_forces_taskkill_on_windows(self, monkeypatch):
        fake = _FakeProcess(pid=4242)
        engine = HsyncEngine()
        engine._process = fake
        calls: list[int] = []
        monkeypatch.setattr(process_module, "_taskkill_tree", calls.append)
        monkeypatch.setattr(process_module, "_IS_WINDOWS", True)

        engine._kill_process_tree()

        assert calls == [4242]

    def test_taskkill_tree_builds_the_command(self, monkeypatch):
        run_calls: list[list[str]] = []
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda cmd, *a, **k: run_calls.append(list(cmd)),
        )

        process_module._taskkill_tree(4242)

        assert run_calls == [["taskkill", "/PID", "4242", "/T", "/F"]]


class TestStopEscalation:
    """``request_stop`` never blocks; the timers escalate and settle the run."""

    @staticmethod
    def _engine_with(fake: _FakeProcess) -> HsyncEngine:
        engine = HsyncEngine()
        engine._process = fake
        engine._running = True
        return engine

    def test_request_stop_signals_and_returns_without_waiting(self, monkeypatch):
        fake = _FakeProcess()
        engine = self._engine_with(fake)
        signaled: list[int] = []
        monkeypatch.setattr(engine, "_send_stop_signal", lambda: signaled.append(1))

        engine.request_stop()

        assert engine._stopping is True
        assert signaled == [1]
        assert fake.wait_calls == []  # never blocks the caller
        assert engine._stop_grace_timer.isActive()

    def test_a_second_request_is_ignored(self, monkeypatch):
        fake = _FakeProcess()
        engine = self._engine_with(fake)
        signaled: list[int] = []
        monkeypatch.setattr(engine, "_send_stop_signal", lambda: signaled.append(1))

        engine.request_stop()
        engine.request_stop()

        assert signaled == [1]

    def test_grace_elapsed_kills_and_arms_the_safety(self, monkeypatch):
        fake = _FakeProcess()
        engine = self._engine_with(fake)
        engine._stopping = True
        killed: list[int] = []
        monkeypatch.setattr(engine, "_kill_process_tree", lambda: killed.append(1))

        engine._on_stop_grace_elapsed()

        assert killed == [1]
        assert engine._stop_safety_timer.isActive()

    def test_safety_elapsed_declares_the_run_stopped(self, monkeypatch):
        fake = _FakeProcess()
        engine = self._engine_with(fake)
        engine._stopping = True
        # The safety path ends the run with a final tree kill: a unit test must
        # never signal a real pid.
        monkeypatch.setattr(process_module, "_signal_process_tree", lambda pid, signum: None)
        timed_out = _capture(engine.stop_timeout)

        engine._on_stop_safety_elapsed()

        assert timed_out == [()]  # signal with no arguments
        assert engine.is_running is False
        assert engine._process is None
        assert engine._stopping is False
        assert engine.status == "disconnected"
        # The abandoned handle must not settle a later run.
        assert fake.finished.disconnects == 1
        assert fake.readyReadStandardOutput.disconnects == 1
        assert fake.errorOccurred.disconnects == 1

    def test_finished_clears_the_escalation_timers(self):
        engine = HsyncEngine()
        engine._running = True
        engine._stop_grace_timer.start()
        engine._stop_safety_timer.start()

        engine._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert engine._stop_grace_timer.isActive() is False
        assert engine._stop_safety_timer.isActive() is False

    def test_stop_and_wait_kills_a_child_that_ignores_sigterm(self, monkeypatch):
        fake = _FakeProcess(finishes=False)
        engine = self._engine_with(fake)
        monkeypatch.setattr(engine, "_send_stop_signal", lambda: None)
        killed: list[int] = []
        monkeypatch.setattr(engine, "_kill_process_tree", lambda: killed.append(1))

        engine.stop_and_wait()

        assert killed == [1]
        assert fake.wait_calls == [_STOP_GRACE_MS, _STOP_SAFETY_MS]

    def test_stop_and_wait_returns_once_the_child_exits(self, monkeypatch):
        fake = _FakeProcess(finishes=True)
        engine = self._engine_with(fake)
        monkeypatch.setattr(engine, "_send_stop_signal", lambda: None)

        engine.stop_and_wait()

        assert fake.killed == 0
        assert fake.wait_calls == [_STOP_GRACE_MS]
        assert engine._stop_grace_timer.isActive() is False
