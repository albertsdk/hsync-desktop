# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Fail-closed behaviour around secrets, TLS, shutdown and destructive prompts."""

from __future__ import annotations

import signal
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QMessageBox

from hsync_desktop.app_settings import app_settings
from hsync_desktop.engine import ProbeOutcome
from hsync_desktop.engine.process import HsyncEngine
from tests._helpers import make_share_editor


@pytest.fixture
def no_share_check(monkeypatch):
    """Keep the editor's automatic share check off the network."""
    monkeypatch.setattr(
        "hsync_desktop.settings.share_editor.check_share_access",
        lambda *_a, **_k: ProbeOutcome(True, 200),
    )


@pytest.mark.parametrize(("mode", "key"), [("p2p", "p2p/key"), ("server", "connection/api_key")])
def test_an_unreadable_secret_blocks_the_start(qtbot, monkeypatch, mode, key):
    from PySide6.QtCore import QProcess

    app_settings().setValue(key, "keyring::shares/gone")
    started: list = []
    monkeypatch.setattr(QProcess, "start", lambda *a: started.append(a))
    engine = HsyncEngine("hsync")
    errors: list[str] = []
    engine.error_occurred.connect(lambda message, *_a: errors.append(message))

    assert engine.start([mode]) is False

    assert not started
    assert errors
    app_settings().remove(key)


def test_the_engine_is_told_to_stop_with_its_parent(qtbot, monkeypatch):
    from PySide6.QtCore import QProcess

    started: list = []
    monkeypatch.setattr(QProcess, "start", lambda _proc, _bin, args: started.append(args))
    monkeypatch.setattr(QProcess, "waitForStarted", lambda *_a: False)
    engine = HsyncEngine("hsync")

    engine.start(["p2p"])

    assert "--exit-on-stdin-eof" in started[0]
    assert "--exit-on-stdin-eof" not in engine.last_launch.command_line()


def test_disabling_the_server_check_asks_before_keeping_an_api_key(
    qtbot, monkeypatch, no_share_check
):
    editor = make_share_editor(qtbot)
    editor.mode_server.setChecked(True)
    editor.server_url.setText("https://example.org")
    editor.api_key.setText("hs_a_b")
    editor._applier.flush()
    asked: list = []
    monkeypatch.setattr(
        "hsync_desktop.settings.share_editor.confirm",
        lambda *_a, **_k: asked.append(1) or False,
    )
    editor.server_trust.setCurrentIndex(editor.server_trust.findData("none"))

    assert asked
    assert editor.server_trust.currentData() != "none"


def test_macos_open_with_passes_the_path_as_an_argument(qtbot, monkeypatch):
    from hsync_desktop.file_panel import transfer_table as tt
    from hsync_desktop.file_panel.models import FileTransfer

    table = tt.FileTransferTable()
    qtbot.addWidget(table)
    table.set_base_directory("/base")
    calls: list[list[str]] = []
    monkeypatch.setattr(tt.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(tt.subprocess, "Popen", lambda argv, **_k: calls.append(argv))
    name = 'x" & (do shell script "id") & "'

    table.open_with(FileTransfer(filepath=name, direction="↓", size=1))

    assert calls[0][-1] == str(Path("/base") / name)
    assert not any(name in part for part in calls[0][:-1])


def test_emptying_the_trash_defaults_to_no(qtbot, monkeypatch):
    from hsync_desktop import trash_dialog

    dialog = MagicMock()
    dialog._busy = False
    dialog._table.rowCount.return_value = 1
    asked: list = []
    monkeypatch.setattr(
        trash_dialog.QMessageBox,
        "question",
        lambda *a, **_k: asked.append(a) or QMessageBox.StandardButton.No,
    )

    trash_dialog.TrashDialog._on_empty(dialog)

    assert asked[0][-1] == QMessageBox.StandardButton.No
    assert not dialog._start.called


@pytest.mark.parametrize("signame", ["SIGTERM", "SIGHUP"])
def test_a_termination_signal_shuts_down_without_prompting(qtbot, signame):
    from PySide6.QtWidgets import QApplication

    from hsync_desktop import main

    if not hasattr(signal, signame):
        pytest.skip(f"no {signame} on this platform")
    signum = getattr(signal, signame)
    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signum)}
    window = MagicMock()
    try:
        signal.signal(signum, signal.SIG_DFL)
        main._install_shutdown_handlers(QApplication.instance(), window)
        signal.raise_signal(signum)
        qtbot.waitUntil(lambda: window.shutdown_unattended.called, timeout=2000)
    finally:
        for number, handler in saved.items():
            signal.signal(number, handler)
    assert not window._quit.called


def test_a_blocking_job_leaves_the_ui_responsive_and_can_be_cancelled(qtbot):
    import threading

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QWidget

    from hsync_desktop.widgets.blocking import run_in_worker

    parent = QWidget()
    qtbot.addWidget(parent)
    cancel = threading.Event()
    QTimer.singleShot(50, cancel.set)

    # The timer can only fire if the GUI loop keeps running while the job blocks.
    assert run_in_worker(parent, lambda: cancel.wait(5), label="x", cancel=cancel) is True


def test_declining_the_identity_warning_restores_the_previous_policy(
    qtbot, monkeypatch, no_share_check
):
    editor = make_share_editor(qtbot)
    editor.mode_server.setChecked(True)
    editor.server_url.setText("https://example.org")
    editor.api_key.setText("hs_a_b")
    editor._applier.flush()
    editor.server_trust.setCurrentIndex(editor.server_trust.findData("strict"))
    monkeypatch.setattr("hsync_desktop.settings.share_editor.confirm", lambda *_a, **_k: False)

    editor.server_trust.setCurrentIndex(editor.server_trust.findData("none"))

    assert editor.server_trust.currentData() == "strict"
