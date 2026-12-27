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

A field whose value still equals the one last committed is **skipped**: its
``current`` callable is compared against the value recorded after the last
successful commit, so closing an untouched window costs no persistence write
and a credential store is never poked for a secret that did not change.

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

# Marks a spec whose current value was never recorded: it must commit like a
# changed field, so the skip can never drop the first write of a value.
_UNSET = object()


@dataclass(frozen=True)
class FieldSpec:
    """One settings field: when it commits, what it writes, how it fails.

    ``validate`` returns the localized message to show (``None`` when the value
    is acceptable). A rejected value is never stored and is left in the field
    under a red border, so the user can finish what they were typing instead of
    losing it to an automatic restore; the stored value is the last one that
    passed.

    ``current`` returns the field's value as it is right now (a comparable
    scalar, or a tuple for a multi-widget spec). When supplied, a commit whose
    value still matches the last applied one is skipped, so the close-time
    ``flush`` and a repeated trigger never rewrite an unchanged field.

    ``normalize`` formats a text trigger before validation and storage (for
    example trimming it, or canonicalizing a comma-separated list). Running it
    first means ``current``, the validator and the persisted value all see the
    same rules. A comma-separated field may use a live variant that keeps a
    trailing separator while the user is still adding an entry; the area
    writer stores its canonical form.
    """

    triggers: tuple[QWidget, ...]
    area: str
    commit: Callable[[], None]
    validate: Callable[[], str | None] | None = None
    error_label: InlineError | None = None
    mode: str = IMMEDIATE
    current: Callable[[], object] | None = None
    normalize: Callable[[str], str] | None = None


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
        self._applied: dict[int, object] = {}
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
        without an ``editingFinished``).

        An ``EDITING`` field whose value still matches the last applied one is
        skipped outright: re-validating it would re-canonicalize and re-ask, and
        re-writing it would cost a settings write (and, for a secret, two
        credential-store round-trips) on every close for nothing.
        """
        self._commit_pending()
        for spec in self._specs:
            if spec.mode == EDITING and not self._unchanged(spec):
                self._commit(spec)

    def _unchanged(self, spec: FieldSpec) -> bool:
        """True when the field still holds the value already stored/applied."""
        if spec.current is None:
            return False
        stored = self._applied.get(id(spec), _UNSET)
        if stored is _UNSET:
            return False
        return spec.current() == stored

    def mark_applied(self) -> None:
        """Record every field's current value as already stored.

        Called once the dialog loaded its values: the state it opens with is the
        baseline, so the close-time ``flush`` skips those fields instead of
        writing them back.
        """
        for spec in self._specs:
            if spec.current is not None:
                self._applied[id(spec)] = spec.current()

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

    @staticmethod
    def _format_triggers(spec: FieldSpec) -> None:
        """Apply the spec's normalizer to its text triggers in place.

        Signals are blocked so formatting never queues another commit. A spec
        without a normalizer is left untouched.
        """
        if spec.normalize is None:
            return
        for trigger in spec.triggers:
            if not isinstance(trigger, QLineEdit):
                continue
            text = trigger.text()
            normalized = spec.normalize(text)
            if normalized == text:
                continue
            previous = trigger.blockSignals(True)
            trigger.setText(normalized)
            trigger.blockSignals(previous)

    def _commit(self, spec: FieldSpec) -> None:
        self._format_triggers(spec)
        # Validate even when unchanged: an invalid value the user typed must
        # keep its inline error (skipping the store is not skipping the report).
        message = spec.validate() if spec.validate is not None else None
        if message:
            self._show_error(spec, message)
            return
        if self._unchanged(spec):
            # The stored value typed again after a refused one.
            if spec.error_label is not None and spec.error_label.text():
                self._show_error(spec, "")
            return
        self._show_error(spec, "")
        spec.commit()
        if spec.current is not None:
            self._applied[id(spec)] = spec.current()
        self.applied.emit(spec.area)

    @staticmethod
    def _show_error(spec: FieldSpec, message: str) -> None:
        if spec.error_label is not None:
            set_field_error(spec.triggers[0], spec.error_label, message)
