# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the async probe runner (``engine/async_probe.py``).

The runner is what keeps a blocking probe (an HTTPS call or a client CLI
subprocess) from freezing the window: these tests pin the delivery, the
cancellation and the superseding behaviour the UI relies on.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest
import shiboken6

from hsync_desktop.engine.async_probe import _PENDING, AsyncProbe, ProbeOutcome


def _probe_with_recorder() -> tuple[AsyncProbe, list]:
    probe = AsyncProbe()
    results: list = []
    probe.done.connect(results.append)
    return probe, results


def _slow(outcome: ProbeOutcome, delay: float = 0.2):
    """A job that blocks for *delay*, like a probe waiting on the network."""

    def job() -> ProbeOutcome:
        time.sleep(delay)
        return outcome

    return job


class TestAsyncProbe:
    def test_delivers_the_job_result(self, qtbot):
        probe, results = _probe_with_recorder()
        probe.start(lambda: ProbeOutcome(True, 200))
        qtbot.waitUntil(lambda: bool(results), timeout=5000)
        assert results == [ProbeOutcome(True, 200)]

    def test_a_raising_job_becomes_an_error_outcome(self, qtbot):
        probe, results = _probe_with_recorder()

        def boom() -> ProbeOutcome:
            raise RuntimeError("probe crashed")

        probe.start(boom)
        qtbot.waitUntil(lambda: bool(results), timeout=5000)
        assert results == [ProbeOutcome(False, reason="error")]

    def test_cancel_drops_a_pending_result(self, qtbot):
        probe, results = _probe_with_recorder()
        probe.start(_slow(ProbeOutcome(True)))
        probe.cancel()
        # The cancelled job keeps blocking in its thread: its signal source must
        # stay referenced until it finishes.
        assert _PENDING
        qtbot.waitUntil(lambda: not _PENDING, timeout=5000)
        qtbot.wait(50)
        assert results == []

    def test_a_new_start_supersedes_the_pending_probe(self, qtbot):
        probe, results = _probe_with_recorder()
        probe.start(_slow(ProbeOutcome(False)))
        probe.start(lambda: ProbeOutcome(True))
        qtbot.waitUntil(lambda: bool(results), timeout=5000)
        qtbot.waitUntil(lambda: not _PENDING, timeout=5000)
        assert results == [ProbeOutcome(True)]

    def test_the_result_is_delivered_on_the_gui_thread(self, qtbot):
        probe = AsyncProbe()
        threads: list[tuple[str, int]] = []
        probe.done.connect(lambda _result: threads.append(("done", threading.get_ident())))

        def job() -> ProbeOutcome:
            threads.append(("job", threading.get_ident()))
            return ProbeOutcome(True)

        probe.start(job)
        qtbot.waitUntil(lambda: len(threads) == 2, timeout=5000)
        seen = dict(threads)
        assert seen["done"] == threading.get_ident()
        assert seen["job"] != threading.get_ident()

    def test_an_owner_destroyed_during_the_job_is_never_called(self, qtbot):
        probe, results = _probe_with_recorder()
        probe.start(_slow(ProbeOutcome(True)))
        shiboken6.delete(probe)
        qtbot.waitUntil(lambda: not _PENDING, timeout=5000)
        assert results == []


_QUIT_DURING_A_PROBE = """
import sys, threading
from PySide6.QtCore import QCoreApplication, QTimer
from hsync_desktop.engine.async_probe import AsyncProbe

app = QCoreApplication([])
probe = AsyncProbe()
started = threading.Event()

def job():
    started.set()
    threading.Event().wait(60)

probe.start(job)
assert started.wait(10)
if sys.argv[1] == "cancelled":
    probe.cancel()
QTimer.singleShot(0, app.quit)
sys.exit(app.exec())
"""


@pytest.mark.parametrize("state", ["running", "cancelled"])
def test_quitting_during_a_probe_exits_cleanly_and_at_once(state):
    """Regression: the blocked ``QThread`` aborted the app when it was destroyed at exit."""
    result = subprocess.run(
        [sys.executable, "-c", _QUIT_DURING_A_PROBE, state],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert (result.returncode, result.stderr) == (0, "")
