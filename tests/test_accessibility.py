# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Every control a screen reader can reach has a name to read."""

from __future__ import annotations

from PySide6.QtGui import QAccessible, QIcon
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QToolButton,
    QWidget,
)

from hsync_desktop.i18n import tr
from hsync_desktop.widgets.accessibility import label_icon_button, label_line_edit

_CONTROLS = (QAbstractButton, QLineEdit, QComboBox, QAbstractSpinBox)

# Qt-internal helpers: the table corner button and the menu bar overflow
# chevron are owned and announced by their container.
_QT_INTERNAL = {"qt_tableview_cornerbutton", "qt_menubar_ext_button"}


def _unnamed(root: QWidget) -> list[str]:
    """Focusable controls whose accessible name is empty."""
    missing = []
    for widget in root.findChildren(QWidget):
        if not isinstance(widget, _CONTROLS):
            continue
        if widget.objectName() in _QT_INTERNAL:
            continue
        if isinstance(widget, QLineEdit) and isinstance(
            widget.parentWidget(), (QComboBox, QAbstractSpinBox)
        ):
            continue  # the editor inside a combo/spin box, named by its owner
        interface = QAccessible.queryAccessibleInterface(widget)
        name = interface.text(QAccessible.Text.Name) if interface is not None else ""
        if not name.strip():
            missing.append(f"{type(widget).__name__}#{widget.objectName() or '?'}")
    return sorted(missing)


def test_main_window_controls_are_named(window):
    missing = _unnamed(window)
    assert missing == [], "\n".join(missing)


def test_settings_controls_are_named(dialog):
    dialog.show_advanced.setChecked(True)
    missing = _unnamed(dialog)
    assert missing == [], "\n".join(missing)


def _field_buttons(edit: QLineEdit) -> list[str]:
    return [
        QAccessible.queryAccessibleInterface(button).text(QAccessible.Text.Name)
        for button in edit.findChildren(QToolButton)
    ]


def test_label_icon_button_sets_hint_and_name(qapp):
    button = QToolButton()
    label_icon_button(button, "Back")
    assert button.toolTip() == "Back"
    assert button.accessibleName() == "Back"


def test_label_line_edit_names_the_field_and_its_buttons(qapp):
    edit = QLineEdit()
    edit.setClearButtonEnabled(True)
    edit.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
    label_line_edit(edit, "Filter")
    assert edit.placeholderText() == "Filter"
    assert edit.accessibleName() == "Filter"
    assert sorted(_field_buttons(edit)) == sorted([tr("action.clear_text"), "Filter"])


def test_label_line_edit_renames_its_own_icon_on_a_language_change(qapp):
    edit = QLineEdit()
    named = edit.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
    other = edit.addAction(QIcon(), QLineEdit.ActionPosition.TrailingPosition)
    other.setText("Reveal")
    label_line_edit(edit, "Filter")
    label_line_edit(edit, "Filtro")
    assert named.text() == "Filtro"
    assert other.text() == "Reveal"


def test_the_file_filter_clear_button_keeps_its_name(window):
    search = window._file_panel._search
    search.setText("report")
    search.clear()
    search.setText("report")
    assert _field_buttons(search) == [tr("action.clear_text")]
