# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""A spin box for an interval that is either off (0) or at least a minimum."""

from __future__ import annotations

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QSpinBox, QWidget


class IntervalSpinBox(QSpinBox):
    """Whole seconds: ``0`` (off) or ``shortest``..``longest``.

    A number inside the gap is *unfinished* text, like one below the minimum of
    a plain spin box: it emits no ``valueChanged``, so the first digits of a
    longer number are never rewritten under the cursor. The arrows step over
    the gap, which is what makes 0 reachable from the shortest interval.
    """

    def __init__(self, shortest: int, longest: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._shortest = shortest
        self.setRange(0, longest)

    def validate(self, text: str, pos: int) -> tuple[QValidator.State, str, int]:
        result = super().validate(text, pos)
        if (
            result[0] == QValidator.State.Acceptable
            and 0 < self.valueFromText(text) < self._shortest
        ):
            return QValidator.State.Intermediate, text, pos
        return result

    def stepBy(self, steps: int) -> None:
        target = self.value() + steps * self.singleStep()
        if 0 < target < self._shortest:
            self.setValue(self._shortest if steps > 0 or self.value() > self._shortest else 0)
            return
        super().stepBy(steps)
