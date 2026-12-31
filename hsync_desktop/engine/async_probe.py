# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Async wrapper that runs a blocking probe off the UI thread.

Each job runs on a daemon Python thread, and a generation counter keeps a result
from an abandoned request from being delivered. Not a ``QThread``: a job blocks
for as long as its network or subprocess timeout and cannot be interrupted, and
Qt aborts the process when a running ``QThread`` is destroyed, so quitting during
a probe would crash. A daemon thread never delays or breaks the exit.

Consumers: the setup wizard connection page, the Settings "Test Connection"
actions, the trusted-keys "read from server" action and the MainWindow trust
pre-flight. Every blocking probe (``engine/probes.py`` HTTP calls and the
``engine/cli.py`` fingerprint subprocesses) must run here: on the UI thread it
freezes the window and the desktop environment reports the app as unresponsive.
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

__all__ = ["AsyncCall", "AsyncProbe", "ProbeOutcome"]

# Jobs still in flight. Module-level so that the signal source of a job whose
# owner (a dialog or the main window) is destroyed outlives the blocking call.
_PENDING: set[_Job] = set()


@dataclass(frozen=True, slots=True)
class ProbeOutcome:
    """The result of a probe job, ready for the UI to render."""

    ok: bool
    status: int | None = None
    fingerprint: str = ""
    reason: str = ""
    #: Non-fingerprint payload a probe may report (e.g. the version found by the
    #: release check); empty for probes that only enrich ``status``/``reason``.
    value: str = ""
    #: A server-imposed cap the probe hit (the per-account bucket quota), so the
    #: UI can name the limit instead of a generic failure.
    limit: int | None = None
    #: Seconds the server asked to wait before retrying (its ``Retry-After``).
    retry_after_s: int | None = None
    #: True when the probe stored a first-sighting (TOFU) server pin.
    pinned: bool = False


class _Job(QObject):
    """One blocking job on its own thread; ``finished`` reaches the GUI thread.

    The object itself stays in the GUI thread, so both connections to
    ``finished`` are queued there. The two runners differ only in what a failed
    job yields (a probe reports an error outcome, a generic call yields
    ``None``), which the ``on_error`` factory supplies.
    """

    finished = Signal(int, object)  # generation, result

    def __init__(
        self, job: Callable[[], object], generation: int, *, on_error: Callable[[], object]
    ) -> None:
        super().__init__()
        self._job = job
        self._generation = generation
        self._on_error = on_error

    def start(self) -> None:
        """Run the job; connect ``finished`` first."""
        _PENDING.add(self)
        self.finished.connect(self._release)
        threading.Thread(target=self._run, name="hsync-desktop-probe", daemon=True).start()

    def _run(self) -> None:
        try:
            result = self._job()
        except Exception:  # jobs must never crash the UI
            result = self._on_error()
        # At exit Qt may already have deleted this object: nobody is listening.
        with contextlib.suppress(RuntimeError):
            self.finished.emit(self._generation, result)

    @Slot()
    def _release(self) -> None:
        _PENDING.discard(self)


class _ThreadedRunner(QObject):
    """Runs one job at a time; a new ``start`` (or ``cancel``) drops the old result.

    Owns the part that must never diverge between the two runners: the generation
    counter, which keeps an abandoned job's result from being delivered.
    """

    done = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._generation = 0

    def _start_job(self, job: Callable[[], object], on_error: Callable[[], object]) -> None:
        self.cancel()
        pending = _Job(job, self._generation, on_error=on_error)
        pending.finished.connect(self._deliver)
        pending.start()

    def cancel(self) -> None:
        """Drop the result of the job in flight, which ends on its own."""
        self._generation += 1

    @Slot(int, object)
    def _deliver(self, generation: int, result: Any) -> None:
        if generation == self._generation:
            self.done.emit(result)


class AsyncProbe(_ThreadedRunner):
    """Runs one probe at a time; a new ``start`` (or ``cancel``) drops the old result."""

    def start(self, job: Callable[[], ProbeOutcome]) -> None:
        self._start_job(job, lambda: ProbeOutcome(False, reason="error"))


class AsyncCall(_ThreadedRunner):
    """Runs one off-thread job at a time; a new ``start`` (or ``cancel``) drops the old result.

    Generic sibling of ``AsyncProbe`` for a blocking call that returns an
    arbitrary object (e.g. counting the trash through a ``hsync`` subprocess).
    """

    def start(self, job: Callable[[], object]) -> None:
        self._start_job(job, lambda: None)
