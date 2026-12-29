# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""Run a long filesystem job off the GUI thread behind a modal progress dialog.

Consumers: ``hsync_desktop.main_window.temporary_share`` (snapshot and removal).
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QProgressDialog, QWidget

from hsync_desktop.i18n import tr

__all__ = ["run_in_worker"]

# Jobs finishing within this delay never flash a dialog.
_QUIET_SECONDS = 0.2
_POLL_MS = 50


class _ProgressDialog(QProgressDialog):
    """A progress dialog that only closes when the job it stands for can stop."""

    cancellable = False

    def reject(self) -> None:
        if self.cancellable:
            super().reject()


def run_in_worker[T](
    parent: QWidget,
    job: Callable[[], T],
    *,
    label: str,
    cancel: threading.Event | None = None,
    status: Callable[[], tuple[str, int, int]] | None = None,
) -> T:
    """Return ``job()``, run on a worker thread while the GUI stays responsive.

    ``cancel`` adds a working Cancel button: the job must observe the event.
    ``status`` returns ``(label, value, maximum)``; without it the bar is busy.
    Whatever the job raises is raised here. If the application quits meanwhile,
    the job is cancelled and joined, so it never outlives the window.
    """
    results: list[T] = []
    errors: list[BaseException] = []

    def _run() -> None:
        try:
            results.append(job())
        except BaseException as exc:  # handed to the caller's thread
            errors.append(exc)

    worker = threading.Thread(target=_run, name="hsync-desktop-job", daemon=True)
    worker.start()
    worker.join(_QUIET_SECONDS)

    if worker.is_alive():
        dialog = _ProgressDialog(label, tr("btn.cancel"), 0, 0, parent)
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialog.setAutoReset(False)
        dialog.setAutoClose(False)
        if cancel is None:
            dialog.setCancelButton(None)
        else:
            dialog.cancellable = True
            dialog.canceled.connect(cancel.set)

        loop = QEventLoop()

        def _poll() -> None:
            if not worker.is_alive():
                loop.quit()
            elif status is not None:
                text, value, maximum = status()
                dialog.setLabelText(text)
                dialog.setMaximum(maximum)
                dialog.setValue(value)

        timer = QTimer()
        timer.timeout.connect(_poll)
        timer.start(_POLL_MS)
        dialog.show()
        loop.exec()
        timer.stop()
        if worker.is_alive() and cancel is not None:
            cancel.set()
        worker.join()
        dialog.cancellable = True
        dialog.close()
        dialog.deleteLater()

    if errors:
        raise errors[0]
    return results[0]
