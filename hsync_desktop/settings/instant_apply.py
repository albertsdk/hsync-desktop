# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Apply a settings field as soon as its value is complete and valid.

The settings window has no OK/Apply pair: every control commits on its own
trigger, so a preference is never left pending in a form nobody confirmed. This
module owns the *when* (one table of :class:`FieldSpec`) and the *how it fails*
(a rejected value is reported inline and never stored), while ``SettingsDialog``
keeps the per-area persistence, because only it knows its widgets.

Triggers, chosen from the widget type and the spec's ``mode``:

* toggles, combo boxes and spin boxes commit immediately — their value is
  already deliberate when the signal fires;
* a text field commits on ``editingFinished`` (``EDITING``) or after a short
  pause in typing (``TYPING``). ``flush()`` commits a pending value when the
  window closes, so typing then closing with the title-bar X loses nothing.

Secrets are committed on ``EDITING`` only: every commit of an API/p2p key is a
credential-store write, and a half-typed key must never reach the store.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QDoubleSpinBox,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from hsync_desktop.widgets.validation import InlineError, set_field_error

# How long a text field may keep changing before its value is committed: long
# enough to finish a word, short enough that the value never looks ignored.
TEXT_DEBOUNCE_MS = 600

IMMEDIATE = "immediate"
EDITING = "editing"
TYPING = "typing"


@dataclass(frozen=True)
class FieldSpec:
    """One settings field: when it commits, what it writes, how it fails.

    ``validate`` returns the localized message to show (``None`` when the value
    is acceptable). A rejected value is never stored and is left in the field
    under a red border, so the user can finish what they were typing instead of
    losing it to an automatic restore; the stored value is the last one that
    passed.
    """

    triggers: tuple[QWidget, ...]
    area: str
    commit: Callable[[], None]
    validate: Callable[[], str | None] | None = None
    error_label: InlineError | None = None
    mode: str = IMMEDIATE


class SettingsApplier(QObject):
    """Run each field's ``validate → commit`` cycle on its own trigger.

    ``applied`` carries the area whose persistence changed, so the window
    re-applies only what that area owns (theme and fonts for the appearance,
    the path display for a connection, …).
    """

    applied = Signal(str)

    def __init__(self, specs: Iterable[FieldSpec], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._specs = list(specs)
        self._pending: list[FieldSpec] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(TEXT_DEBOUNCE_MS)
        self._timer.timeout.connect(self._commit_pending)
        for spec in self._specs:
            self._connect(spec)

    # ── Wiring ────────────────────────────────────────────────────────────

    def _connect(self, spec: FieldSpec) -> None:
        """Hook every trigger widget to *spec*'s trigger rule."""
        for trigger in spec.triggers:
            if spec.mode == TYPING and isinstance(trigger, QLineEdit):
                trigger.textChanged.connect(lambda _text, s=spec: self._queue(s))
            elif spec.mode == EDITING and isinstance(trigger, QLineEdit):
                trigger.editingFinished.connect(lambda s=spec: self._commit(s))
            elif isinstance(trigger, QComboBox):
                trigger.currentIndexChanged.connect(lambda _index, s=spec: self._commit(s))
            elif isinstance(trigger, (QSpinBox, QDoubleSpinBox)):
                trigger.valueChanged.connect(lambda _value, s=spec: self._commit(s))
            elif isinstance(trigger, QAbstractButton):
                trigger.toggled.connect(lambda _checked, s=spec: self._commit(s))

    def _queue(self, spec: FieldSpec) -> None:
        """Hold a still-changing text value until the typing pause ends."""
        if spec not in self._pending:
            self._pending.append(spec)
        self._timer.start()

    def _commit_pending(self) -> None:
        pending, self._pending = self._pending, []
        self._timer.stop()
        for spec in pending:
            self._commit(spec)

    def flush(self) -> None:
        """Apply the values a close would otherwise drop.

        Called when the window closes: a value still waiting for its typing
        pause is committed, and so is a field that was left edited but never
        left with the keyboard (clicking the title-bar X destroys the widgets
        without an ``editingFinished``). A field whose value did not change
        writes the same bytes back.
        """
        self._commit_pending()
        for spec in self._specs:
            if spec.mode == EDITING:
                self._commit(spec)

    def commit_now(self, widget: QWidget) -> None:
        """Commit the spec whose trigger is *widget*, right now.

        An action that fills a field on the user's behalf (the folder browser)
        produces a complete value, so it is stored immediately instead of waiting
        for a focus change that may never come.
        """
        for spec in self._specs:
            if widget in spec.triggers:
                self._commit(spec)
                return

    # ── Commit ────────────────────────────────────────────────────────────

    def _commit(self, spec: FieldSpec) -> None:
        message = spec.validate() if spec.validate is not None else None
        if message:
            self._show_error(spec, message)
            return
        self._show_error(spec, "")
        spec.commit()
        self.applied.emit(spec.area)

    @staticmethod
    def _show_error(spec: FieldSpec, message: str) -> None:
        if spec.error_label is not None:
            set_field_error(spec.triggers[0], spec.error_label, message)
