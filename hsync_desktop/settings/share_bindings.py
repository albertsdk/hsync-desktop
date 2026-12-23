# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Bind a share editor's plain controls to their ``SHARE_KEYS`` entries.

``shares/keys.py::SHARE_KEYS`` already states each per-share key's default and
type, so a control that maps one-to-one onto a key needs no hand-written load
and persist code: the widget type decides how its value is read and written.
Controls with their own rules (secrets, clamps, legacy keys, values validated
before they are stored) stay hand-written in ``ShareEditor``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import cast

from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit, QSpinBox, QWidget

from hsync_desktop.crypto import SettingsLike
from hsync_desktop.shares.keys import SHARE_KEYS


@dataclass(frozen=True, slots=True)
class Binding:
    """One control stored under one ``SHARE_KEYS`` key.

    ``store`` rewrites a text control's value on its way to the settings (a
    canonical list, a trimmed name).
    """

    key: str
    widget: QWidget
    store: Callable[[str], str] | None = None


def load_bindings(bindings: Iterable[Binding], s: SettingsLike) -> None:
    """Show the stored value of every binding (the key's default when unset)."""
    for binding in bindings:
        default, kind = SHARE_KEYS[binding.key]
        value = s.value(binding.key, default, kind)
        widget = binding.widget
        if isinstance(widget, QAbstractButton):
            widget.setChecked(bool(value))
        elif isinstance(widget, QSpinBox):
            widget.setValue(cast(int, value))
        elif isinstance(widget, QLineEdit):
            widget.setText(str(value))
        elif isinstance(widget, QComboBox):
            widget.setCurrentIndex(max(widget.findData(str(value)), 0))
        else:
            raise TypeError(f"{binding.key}: no binding for {type(widget).__name__}")


def store_bindings(bindings: Iterable[Binding], s: SettingsLike) -> None:
    """Write the value of every binding to *s* (a combo without data: the default)."""
    for binding in bindings:
        widget = binding.widget
        value: object
        if isinstance(widget, QAbstractButton):
            value = widget.isChecked()
        elif isinstance(widget, QSpinBox):
            value = widget.value()
        elif isinstance(widget, QLineEdit):
            value = widget.text() if binding.store is None else binding.store(widget.text())
        elif isinstance(widget, QComboBox):
            value = widget.currentData() or SHARE_KEYS[binding.key][0]
        else:
            raise TypeError(f"{binding.key}: no binding for {type(widget).__name__}")
        s.setValue(binding.key, value)
