# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Async wrapper that runs a blocking probe off the UI thread.

Mirrors ``file_panel/workers.py::DirectoryScanWorker`` (a ``QObject`` with a
``@Slot() run()`` moved onto a ``QThread``) and adds a generation counter so a
result from an abandoned request is never delivered.

Consumers: the setup wizard connection page, the Settings "Test Connection"
actions, the trusted-keys "read from server" action and the MainWindow trust
pre-flight. Every blocking probe (``engine/probes.py`` HTTP calls and the
``engine/cli.py`` fingerprint subprocesses) must run here: on the UI thread it
freezes the window and the desktop environment reports the app as unresponsive.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from PySide6.QtCore import QObject, QThread, Signal, Slot

__all__ = ["AsyncCall", "AsyncProbe", "ProbeOutcome"]

# Probes still in flight, keyed by their thread. Module-level so that a cancelled
# probe whose owner (a dialog or the main window) is destroyed keeps its thread
# and worker referenced until the blocking call returns: destroying a running
# QThread, or a QObject that lives in another thread, aborts the process.
_PENDING: dict[QThread, QObject] = {}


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


class _JobWorker(QObject):
    """Runs one blocking job off the UI thread and emits its result.

    One worker for both runners: they differ only in what a failed job yields
    (a probe reports an error outcome, a generic call yields ``None``), which the
    ``on_error`` factory supplies.
    """

    finished = Signal(object)

    def __init__(self, job: Callable[[], object], *, on_error: Callable[[], object]) -> None:
        super().__init__()
        self._job = job
        self._on_error = on_error
        self.cancelled = False
        self.generation = 0

    def cancel(self) -> None:
        self.cancelled = True

    @Slot()
    def run(self) -> None:
        try:
            result = self._job()
        except Exception:  # pragma: no cover - jobs must never crash the UI
            result = self._on_error()
        if not self.cancelled:
            self.finished.emit(result)


class _ThreadedRunner(QObject):
    """Runs one job at a time; a new ``start`` (or ``cancel``) drops the old result.

    Owns the parts that must never diverge between the two runners: the generation
    counter (an abandoned job's result is never delivered), the ``_PENDING``
    reference that keeps a cancelled thread alive until its blocking call returns,
    and the cancel path.
    """

    done = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: _JobWorker | None = None
        self._generation = 0

    def _start_job(self, job: Callable[[], object], on_error: Callable[[], object]) -> None:
        self.cancel()
        self._generation += 1
        thread = QThread()
        worker = _JobWorker(job, on_error=on_error)
        worker.generation = self._generation
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._deliver)
        worker.finished.connect(thread.quit)
        thread.finished.connect(lambda retired=thread: _PENDING.pop(retired, None))
        self._thread = thread
        self._worker = worker
        _PENDING[thread] = worker
        thread.start()

    def cancel(self) -> None:
        self._generation += 1
        if self._worker is not None:
            self._worker.cancel()
        if self._thread is not None:
            self._thread.quit()
        self._thread = None
        self._worker = None

    @Slot(object)
    def _deliver(self, result: Any) -> None:
        worker = cast(_JobWorker | None, self.sender())
        if worker is not None and worker.generation == self._generation:
            self.done.emit(result)


class AsyncProbe(_ThreadedRunner):
    """Runs one probe at a time; a new ``start`` (or ``cancel``) drops the old result."""

    def start(self, job: Callable[[], ProbeOutcome]) -> None:
        self._start_job(job, lambda: ProbeOutcome(False, reason="error"))


class AsyncCall(_ThreadedRunner):
    """Runs one off-thread job at a time; a new ``start`` (or ``cancel``) drops the old result.

    Generic sibling of ``AsyncProbe`` for a blocking call that returns an
    arbitrary object (e.g. counting the trash through a ``hsync`` subprocess),
    sharing the same ``_PENDING`` lifecycle so a cancelled call whose owner is
    destroyed keeps its thread referenced until the call returns.
    """

    def start(self, job: Callable[[], object]) -> None:
        self._start_job(job, lambda: None)
