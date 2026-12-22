# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Dynamic stylesheet properties."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget


def set_style_property(widget: QWidget, name: str, value: object) -> None:
    """Set a property a QSS selector reads (``[name="value"]``) and restyle.

    Qt resolves property selectors at polish time only, so a changed value
    needs an unpolish/polish; an unchanged one is left alone.
    """
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
