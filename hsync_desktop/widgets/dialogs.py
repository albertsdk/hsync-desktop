# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Shared localized Yes/No confirmation dialogs.

Every confirmation in the GUI shares the same contract: standard ``Yes``/``No``
buttons, retitled with the localized ``action.yes`` / ``action.no`` labels, with
``No`` as the safe default. Hand-building the box at each call site let those
details drift, so the construction lives here.

The app icons on those buttons are set here, at build time (``with_icons``), so
they never depend on the platform style: a box built by these helpers carries the
app's ``dialog-ok`` / ``dialog-cancel``. The app-wide policy
(``hsync_desktop/icons.py::install_dialog_button_icons``) remains the safety net
for a bare ``QMessageBox`` built elsewhere, filling an icon in only where none is
set (an explicit icon always wins).

A confirmation that may be silenced adds an opt-out checkbox through
``build_optout_confirm_box``: the checkbox always starts unchecked, so silence is
always the user's explicit act, and only the caller decides what an
acknowledgement covers.

Consumers: ``main_window/{actions,events,lifecycle,start,trust,ui,window}``,
``settings/dialog``, ``wizard/dialog``, ``trusted_keys``, ``shares/dialog``
(destructive share deletion).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

from PySide6.QtWidgets import QApplication, QCheckBox, QMessageBox, QPushButton, QWidget

from hsync_desktop.i18n import tr
from hsync_desktop.icons import icon

__all__ = [
    "MessageButton",
    "build_choice_box",
    "build_confirm_box",
    "build_destructive_confirm_box",
    "build_message_box",
    "build_optout_confirm_box",
    "build_warning_box",
    "confirm",
    "dialog_parent",
    "show_information",
    "show_warning",
]

# Qt sizes a message box to its text, so a short message leaves a window whose
# title bar clips the title ("Share access" needs more room than one sentence
# gives it). Every box the GUI raises shares this floor.
_MESSAGE_BOX_MIN_WIDTH = 440


def dialog_parent(fallback: QWidget | None = None) -> QWidget | None:
    """Parent a box raised from a slot: the modal window that is actually in front.

    A box parented to the main window while a modal dialog is open is stacked
    behind that dialog, so the user answers a prompt they cannot read. Every
    message box reached from a dialog action goes through here.
    """
    return QApplication.activeModalWidget() or fallback


class MessageButton(NamedTuple):
    """A button of :func:`build_message_box`: its label, role and optional app icon."""

    label: str
    role: QMessageBox.ButtonRole
    icon_name: str | None = None


def build_message_box(
    parent: QWidget | None,
    *,
    title: str,
    text: str,
    icon_name: QMessageBox.Icon = QMessageBox.Icon.Warning,
    informative_text: str = "",
    standard_buttons: QMessageBox.StandardButton = QMessageBox.StandardButton.NoButton,
    buttons: Sequence[MessageButton] = (),
    default_index: int | None = None,
    escape_index: int | None = None,
    checkbox: QCheckBox | None = None,
) -> tuple[QMessageBox, list[QPushButton]]:
    """Build a message box from explicit buttons; the generic form of the helpers here.

    *buttons* are added after any *standard_buttons*, in order, and returned in the
    same order so a caller identifies the answer with ``clickedButton()``.
    ``default_index`` / ``escape_index`` pick the Enter and Esc answers among the
    custom buttons (left to Qt when ``None``): a destructive choice must never be
    either. A box with no buttons at all keeps Qt's single ``Ok``.
    """
    box = QMessageBox(parent)
    box.setIcon(icon_name)
    box.setWindowTitle(title)
    box.setText(text)
    if informative_text:
        box.setInformativeText(informative_text)
    box.setMinimumWidth(_MESSAGE_BOX_MIN_WIDTH)
    if standard_buttons != QMessageBox.StandardButton.NoButton:
        box.setStandardButtons(standard_buttons)
    added: list[QPushButton] = []
    for spec in buttons:
        button = box.addButton(spec.label, spec.role)
        if spec.icon_name is not None:
            button.setIcon(icon(spec.icon_name))
        added.append(button)
    if default_index is not None:
        box.setDefaultButton(added[default_index])
    if escape_index is not None:
        box.setEscapeButton(added[escape_index])
    if checkbox is not None:
        box.setCheckBox(checkbox)
    return box, added


def build_choice_box(
    parent: QWidget | None,
    *,
    title: str,
    text: str,
    choices: Sequence[tuple[str, str]],
    default_index: int = 0,
) -> tuple[QMessageBox, list[QPushButton]]:
    """Build a localized box whose buttons are *choices* (label, icon name).

    For a question with more than two answers (create / save anyway / cancel).
    The first choice is the accept role, the last the reject role and any middle
    one an action role, so ``clickedButton()`` identifies the answer. The default
    button is ``default_index`` (the safe answer), so a stray Enter never picks a
    destructive one.
    """
    last = len(choices) - 1
    specs = [
        MessageButton(
            label,
            QMessageBox.ButtonRole.AcceptRole
            if index == 0
            else QMessageBox.ButtonRole.RejectRole
            if index == last
            else QMessageBox.ButtonRole.ActionRole,
            icon_name,
        )
        for index, (label, icon_name) in enumerate(choices)
    ]
    return build_message_box(
        parent,
        title=title,
        text=text,
        icon_name=QMessageBox.Icon.Question,
        buttons=specs,
        default_index=min(max(default_index, 0), last) if specs else None,
    )


def build_confirm_box(
    parent: QWidget | None,
    *,
    title: str,
    text: str,
    icon_name: QMessageBox.Icon = QMessageBox.Icon.Warning,
    default_yes: bool = False,
    with_icons: bool = True,
) -> QMessageBox:
    """Build a localized Yes/No box whose default answer is ``No`` unless asked.

    The app icons are set on the buttons right away (``with_icons``), not left to
    the app-wide policy: that policy skips a button that already carries an icon,
    so a platform style that paints its own glyph on a standard button would keep
    the *platform* icon. Setting them here is style- and platform-independent.
    """
    box = QMessageBox(parent)
    box.setIcon(icon_name)
    box.setWindowTitle(title)
    box.setText(text)
    box.setMinimumWidth(_MESSAGE_BOX_MIN_WIDTH)
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    yes_btn = box.button(QMessageBox.StandardButton.Yes)
    no_btn = box.button(QMessageBox.StandardButton.No)
    if yes_btn is not None:
        yes_btn.setText(tr("action.yes"))
        if with_icons:
            yes_btn.setIcon(icon("dialog-ok"))
    if no_btn is not None:
        no_btn.setText(tr("action.no"))
        if with_icons:
            no_btn.setIcon(icon("dialog-cancel"))
    box.setDefaultButton(
        QMessageBox.StandardButton.Yes if default_yes else QMessageBox.StandardButton.No
    )
    return box


def build_optout_confirm_box(
    parent: QWidget | None,
    *,
    title: str,
    text: str,
    checkbox_text: str,
    icon_name: QMessageBox.Icon = QMessageBox.Icon.Warning,
    with_icons: bool = True,
) -> tuple[QMessageBox, QCheckBox]:
    """Build a confirm box whose opt-out checkbox starts unchecked.

    The box keeps the shared contract (localized ``Yes``/``No``, ``No`` as the
    default answer) and returns the checkbox so the caller can read the user's
    choice. Nothing is persisted here: what an acknowledgement covers, and for
    how long, belongs to the call site.
    """
    box = build_confirm_box(
        parent,
        title=title,
        text=text,
        icon_name=icon_name,
        with_icons=with_icons,
    )
    checkbox = QCheckBox(checkbox_text)
    box.setCheckBox(checkbox)
    return box, checkbox


def confirm(
    parent: QWidget | None,
    *,
    title: str,
    text: str,
    icon_name: QMessageBox.Icon = QMessageBox.Icon.Warning,
    default_yes: bool = False,
    with_icons: bool = True,
) -> bool:
    """Show a localized Yes/No confirmation; True only on an explicit ``Yes``."""
    box = build_confirm_box(
        parent,
        title=title,
        text=text,
        icon_name=icon_name,
        default_yes=default_yes,
        with_icons=with_icons,
    )
    return box.exec() == QMessageBox.StandardButton.Yes


def build_warning_box(
    parent: QWidget | None,
    *,
    title: str,
    text: str,
    icon_name: QMessageBox.Icon = QMessageBox.Icon.Warning,
) -> QMessageBox:
    """Build a localized acknowledgement box (a single ``Ok``).

    The static ``QMessageBox.warning`` sizes the window to its text, so a short
    message leaves the title clipped in the title bar; building the box here
    keeps the shared floor.
    """
    box = QMessageBox(parent)
    box.setIcon(icon_name)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    ok = box.button(QMessageBox.StandardButton.Ok)
    if ok is not None:
        ok.setIcon(icon("dialog-ok"))
    box.setMinimumWidth(_MESSAGE_BOX_MIN_WIDTH)
    return box


def show_warning(parent: QWidget | None, *, title: str, text: str) -> None:
    """Show an acknowledgement box; the shared replacement for ``QMessageBox.warning``."""
    build_warning_box(parent, title=title, text=text).exec()


def show_information(parent: QWidget | None, *, title: str, text: str) -> None:
    """Show an informational acknowledgement box."""
    box = build_warning_box(parent, title=title, text=text, icon_name=QMessageBox.Icon.Information)
    box.exec()


def build_destructive_confirm_box(
    parent: QWidget | None,
    *,
    title: str,
    text: str,
    accept_text: str,
    accept_icon: str = "edit-delete",
    checkbox_text: str | None = None,
) -> tuple[QMessageBox, QPushButton, QCheckBox | None]:
    """Build a localized confirm box whose accept button names the action.

    A destructive action does not answer Yes/No: the accept button repeats the
    verb ("Delete"), so the click stays unambiguous even when the message is long.
    Cancel keeps the app label and icon and is the default answer, so a stray
    Enter never destroys anything. Returns the box, the accept button (compare it
    with ``clickedButton()``) and the opt-out checkbox when one was requested.
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(title)
    box.setText(text)
    accept = box.addButton(accept_text, QMessageBox.ButtonRole.DestructiveRole)
    accept.setIcon(icon(accept_icon))
    cancel = box.addButton(tr("action.cancel"), QMessageBox.ButtonRole.RejectRole)
    cancel.setIcon(icon("dialog-cancel"))
    box.setDefaultButton(cancel)
    checkbox: QCheckBox | None = None
    if checkbox_text is not None:
        checkbox = QCheckBox(checkbox_text)
        checkbox.setChecked(True)
        box.setCheckBox(checkbox)
    return box, accept, checkbox
