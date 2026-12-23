# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""QFormLayout/QWidget construction helpers shared by the settings dialogs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QSize
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSizePolicy,
    QSpacerItem,
    QSpinBox,
    QWidget,
)

from hsync_desktop.i18n import count_affixes, tr
from hsync_desktop.widgets.forms import add_row
from hsync_desktop.widgets.toggle_switch import ToggleSwitch

if TYPE_CHECKING:
    from hsync_desktop.settings.share_editor import ShareEditor


def add_advanced_row(dlg: ShareEditor, form: QFormLayout, label: QLabel, field: QWidget) -> None:
    """Add a form row revealed only while the advanced options are shown.

    The row is a normal form row (label + field); it is registered on the dialog
    so ``ShareEditor._apply_advanced_visibility`` can hide/show the pair in
    place, inside the group it belongs to, instead of a separate "advanced" box.
    """
    add_row(form, label, field)
    dlg._advanced_widgets.append((label, field))


def _paired_label(widget: QWidget) -> QLabel | None:
    """Return the form label shown next to *widget*, to mirror its tooltip.

    Handles form rows (the ``QFormLayout`` label of the field, where the field
    may itself be a layout or a container holding the widget).
    """
    parent = widget.parentWidget()
    if parent is None:
        return None
    layout = parent.layout()
    if isinstance(layout, QFormLayout):
        for row in range(layout.rowCount()):
            field_item = layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if field_item is None:
                continue
            field = field_item.widget()
            field_layout = field_item.layout()
            holds = field is widget or field is parent
            if not holds and field_layout is not None and field_layout.indexOf(widget) >= 0:
                holds = True
            if holds:
                label_item = layout.itemAt(row, QFormLayout.ItemRole.LabelRole)
                label = label_item.widget() if label_item is not None else None
                return label if isinstance(label, QLabel) else None
    return None


def _set_field_tooltip(widget: QWidget, text: str) -> None:
    """Set *text* as the tooltip of *widget* and of its paired label."""
    widget.setToolTip(text)
    label = _paired_label(widget)
    if label is not None:
        label.setToolTip(text)


def _maybe_tip(widget: QWidget, key: str, enabled: bool) -> None:
    """Set tooltip on *widget* (and its paired label) from *key* when *enabled*."""
    _set_field_tooltip(widget, tr(key) if enabled else "")


def apply_capability_gate(
    widget: QWidget,
    label: QLabel | None,
    unsupported_widgets: set[QWidget],
    unsupported_labels: set[QLabel] | None = None,
) -> None:
    """Disable a control the engine binary cannot honour and say why.

    The widget (and its label) are recorded so later enable-state refreshes and
    tooltip passes keep honouring the gate (``refresh_capability_tooltips``).
    """
    unsupported_widgets.add(widget)
    widget.setEnabled(False)
    if label is not None:
        if unsupported_labels is not None:
            unsupported_labels.add(label)
        label.setEnabled(False)
    _set_field_tooltip(widget, tr("tip.capability_unsupported"))


def refresh_capability_tooltips(unsupported_widgets: set[QWidget]) -> None:
    """Re-apply the "unsupported" tooltip after a pass that cleared the tooltips."""
    for widget in unsupported_widgets:
        _set_field_tooltip(widget, tr("tip.capability_unsupported"))


class _ActionRow(QWidget):
    """A row of action buttons that stacks when one row cannot show the labels.

    ``QPushButton`` clips its text instead of eliding it, so a pair of long
    localized labels would lose characters in a narrow column. The row starts
    side by side and switches to a vertical stack once the available width drops
    below the buttons' own size hints (a large system font does that).

    Placed as a spanning form row, the pair is trailing-aligned so its right edge
    follows the content (field) column instead of floating under the captions;
    the stacked fallback keeps the buttons at the top, not bottom-aligned.
    """

    def __init__(self, *buttons: QWidget) -> None:
        super().__init__()
        # Never let a short page squeeze the buttons below their own height;
        # the enclosing scroll area grows instead.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._buttons = buttons
        self._box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._box.setContentsMargins(0, 0, 0, 0)
        # Two spacers: a sole trailing stretch would push the buttons to the
        # bottom in the vertical fallback, so the leading one grows only while
        # the row is horizontal.
        self._lead = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._trail = QSpacerItem(0, 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
        self._box.addSpacerItem(self._lead)
        for button in buttons:
            self._box.addWidget(button)
        self._box.addSpacerItem(self._trail)
        # The row lives and dies with its buttons: a hidden button (the group
        # key action without a search server) must not leave an empty form row.
        for button in buttons:
            button.installEventFilter(self)
        # Only hide here: showing a still parentless row would open it as a
        # window, and an explicit show/hide survives the reparenting by the form.
        if not self._has_visible_button():
            self.hide()

    def _has_visible_button(self) -> bool:
        return any(not button.isHidden() for button in self._buttons)

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self.setVisible(self._has_visible_button())
        return super().eventFilter(watched, event)

    def _row_width(self) -> int:
        """Width the visible buttons need side by side, whatever the direction."""
        widths = [button.sizeHint().width() for button in self._buttons if not button.isHidden()]
        if not widths:
            return 0
        return sum(widths) + self._box.spacing() * (len(widths) - 1)

    def _needs_stack(self) -> bool:
        if self.width() <= 0:
            return False
        return self.width() < self._row_width()

    def sizeHint(self) -> QSize:
        # Always advertise the side-by-side width: the settings page measures
        # this row to size the dialog, and a stacked row reports one column of
        # buttons, so the page would never ask for the width that unfolds them.
        hint = super().sizeHint()
        return QSize(max(hint.width(), self._row_width()), hint.height())

    def minimumSizeHint(self) -> QSize:
        # ``QPushButton.minimumSizeHint()`` can be a pixel shorter than its
        # size hint; the layout would then give the row that shorter height and
        # squeeze the buttons. The row's minimum height is the height of the
        # buttons it holds, in whichever direction they are laid out.
        hint = super().minimumSizeHint()
        return QSize(hint.width(), max(hint.height(), self.sizeHint().height()))

    def _apply_direction(self) -> None:
        stacked = self._needs_stack()
        direction = (
            QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight
        )
        if self._box.direction() != direction:
            self._box.setDirection(direction)
            # The flip lands inside the parent form's own layout pass (the row
            # resizes while the form places it), so the buttons must be laid
            # out here: waiting for the next pass leaves them with the other
            # direction's geometry and clips both labels.
            self._box.activate()
            self.updateGeometry()
        # Horizontal: the leading stretch holds the pair against the content's
        # trailing edge. Stacked: drop it so the pair stays top-aligned.
        self._lead.changeSize(
            0,
            0,
            QSizePolicy.Policy.Fixed if stacked else QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        self._trail.changeSize(
            0,
            0,
            QSizePolicy.Policy.Expanding if stacked else QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Minimum,
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_direction()

    def event(self, event) -> bool:
        # A retranslation or a font change moves the labels without resizing the
        # row, so re-evaluate on the resulting layout request.
        if event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self._apply_direction()
        return super().event(event)


def _action_row(*buttons: QWidget) -> QWidget:
    """Pack related action buttons into one left-aligned row.

    Two narrow secondary actions (open the trust stores / probe the endpoint)
    read as a pair and take less vertical space than two stacked form rows; the
    trailing stretch keeps them left-aligned.

    The row must be added with the *single-widget* ``QFormLayout`` overload
    (``addRow(container)``): that spans both columns. ``addRow("", container)``
    would put the pair back in the field column, which is only as wide as the
    caption column leaves it, and the localized labels get clipped there. When
    even the spanned width cannot hold both labels (a large system font), the
    row stacks them instead of clipping.
    """
    return _ActionRow(*buttons)


def _swap_checkbox_row(checkbox: QCheckBox, label: QLabel, field: QWidget) -> None:
    """Replace *checkbox*'s form row with ``label`` + ``field``; delete the checkbox."""
    container = checkbox.parentWidget()
    layout = container.layout() if container is not None else None
    if isinstance(layout, QFormLayout):
        for row in range(layout.rowCount()):
            item = layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if item and item.widget() == checkbox:
                layout.removeRow(row)
                add_row(layout, label, field, row)
                return
    checkbox.deleteLater()


def _toggle_field(parent: QWidget, name: str) -> tuple[ToggleSwitch, QLabel]:
    """Create a named ``ToggleSwitch`` and its (empty) caption for a dynamic row."""
    toggle = ToggleSwitch(parent)
    toggle.setObjectName(name)
    return toggle, QLabel(parent)


def _spin_box(
    parent: QWidget,
    name: str,
    minimum: int,
    maximum: int,
    *,
    suffix: str = "",
    special_text: str = "",
) -> QSpinBox:
    """Create a named ``QSpinBox``; *special_text* labels the minimum value."""
    spin = QSpinBox(parent)
    _configure_spin(spin, name, suffix, special_text)
    spin.setRange(minimum, maximum)
    return spin


def _double_spin_box(
    parent: QWidget,
    name: str,
    maximum: float,
    *,
    decimals: int,
    suffix: str,
    special_text: str,
) -> QDoubleSpinBox:
    """Create a named ``QDoubleSpinBox`` ranging from 0 to *maximum*."""
    spin = QDoubleSpinBox(parent)
    _configure_spin(spin, name, suffix, special_text)
    spin.setRange(0.0, maximum)
    spin.setDecimals(decimals)
    return spin


def _configure_spin(
    spin: QSpinBox | QDoubleSpinBox, name: str, suffix: str, special_text: str
) -> None:
    """Apply the settings shared by both spin-box factories."""
    spin.setObjectName(name)
    if suffix:
        spin.setSuffix(suffix)
    if special_text:
        spin.setSpecialValueText(special_text)


# Dynamic property naming the plural message whose unit a spin box shows.
_COUNT_UNIT_PROPERTY = "countUnitKey"


def set_count_unit(spin: QSpinBox, key: str) -> None:
    """Show *spin*'s value with the unit of the plural message *key*.

    The unit follows the value ("1 day", "2 days"; Russian and Polish have three
    forms), so it is re-chosen on every change and on a language change
    (:func:`refresh_count_units`).
    """
    spin.setProperty(_COUNT_UNIT_PROPERTY, key)
    spin.valueChanged.connect(lambda _value: _apply_count_unit(spin))
    _apply_count_unit(spin)


def refresh_count_units(root: QWidget) -> None:
    """Re-translate the unit of every spin box under *root* given one."""
    for spin in root.findChildren(QSpinBox):
        if spin.property(_COUNT_UNIT_PROPERTY):
            _apply_count_unit(spin)


def _apply_count_unit(spin: QSpinBox) -> None:
    prefix, suffix = count_affixes(str(spin.property(_COUNT_UNIT_PROPERTY)), spin.value())
    if spin.prefix() != prefix:
        spin.setPrefix(prefix)
    if spin.suffix() != suffix:
        spin.setSuffix(suffix)


def _replace_checkbox_with_combo(parent: QWidget, checkbox_name: str) -> tuple[QComboBox, QLabel]:
    """Replace a ``QCheckBox`` field with an empty ``QComboBox`` form row.

    Same row surgery as :func:`_replace_checkbox_with_toggle`: the caption moves
    to the label column and the combo becomes the field, so a policy selector
    shares the one control column. The caller fills the items.
    """
    checkbox: QCheckBox | None = parent.findChild(QCheckBox, checkbox_name)  # type: ignore[assignment]
    combo = QComboBox(parent)
    label = QLabel(parent)
    if checkbox is None:
        return combo, label

    label.setText(checkbox.text())
    combo.setObjectName(checkbox.objectName())
    _swap_checkbox_row(checkbox, label, combo)
    return combo, label


def _replace_checkbox_with_toggle(
    parent: QWidget, checkbox_name: str
) -> tuple[ToggleSwitch, QLabel]:
    """Replace a ``QCheckBox`` field with a ``ToggleSwitch`` form row.

    The ``.ui`` forms carry the options as checkboxes whose text doubles as the
    caption. The replacement moves that caption into the form's label column and
    makes the switch the field of the same row, so every option shares the one
    control column instead of floating in it.

    Args:
        parent: The parent widget containing the checkbox.
        checkbox_name: The object name of the checkbox to replace.

    Returns:
        A tuple of (ToggleSwitch, QLabel) for the new widgets.
    """
    checkbox: QCheckBox | None = parent.findChild(QCheckBox, checkbox_name)  # type: ignore[assignment]
    toggle = ToggleSwitch(parent)
    label = QLabel(parent)
    if checkbox is None:
        return toggle, label

    text = checkbox.text()
    checked = checkbox.isChecked()
    toggle.setChecked(checked)
    toggle.setObjectName(checkbox.objectName())
    label.setText(text)
    # The swap deletes the checkbox, so its state was read above.
    _swap_checkbox_row(checkbox, label, toggle)
    return toggle, label
