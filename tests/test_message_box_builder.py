# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""``build_message_box``: the generic builder behind the hand-built message boxes."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QMessageBox

from hsync_desktop.widgets.dialogs import MessageButton, build_choice_box, build_message_box

Role = QMessageBox.ButtonRole


def test_buttons_keep_their_order_roles_default_and_escape(qtbot, monkeypatch):
    # The title as it is set: on macOS Qt gives a message box none.
    titles: list[str] = []
    monkeypatch.setattr(QMessageBox, "setWindowTitle", lambda box, title: titles.append(title))
    box, buttons = build_message_box(
        None,
        title="T",
        text="body",
        buttons=[
            MessageButton("Apply", Role.DestructiveRole, "dialog-ok"),
            MessageButton("Keep", Role.RejectRole),
        ],
        default_index=1,
        escape_index=1,
    )
    qtbot.addWidget(box)

    assert [b.text() for b in buttons] == ["Apply", "Keep"]
    assert [box.buttonRole(b) for b in buttons] == [Role.DestructiveRole, Role.RejectRole]
    assert box.defaultButton() is buttons[1]
    assert box.escapeButton() is buttons[1]
    assert not buttons[0].icon().isNull()
    assert buttons[1].icon().isNull()
    assert titles == ["T"]
    assert box.text() == "body"


def test_standard_buttons_informative_text_and_checkbox(qtbot):
    check = QCheckBox("again")
    box, buttons = build_message_box(
        None,
        title="T",
        text="body",
        icon_name=QMessageBox.Icon.Critical,
        informative_text="detail",
        standard_buttons=QMessageBox.StandardButton.Ok,
        buttons=[MessageButton("Log", Role.ActionRole)],
        checkbox=check,
    )
    qtbot.addWidget(box)

    assert box.informativeText() == "detail"
    assert box.icon() == QMessageBox.Icon.Critical
    assert box.button(QMessageBox.StandardButton.Ok) is not None
    assert [b.text() for b in buttons] == ["Log"]
    assert box.checkBox() is check


def test_no_buttons_leaves_the_single_ok(qtbot):
    box, buttons = build_message_box(None, title="T", text="x")
    qtbot.addWidget(box)

    assert buttons == []
    assert box.minimumWidth() > 0


def test_choice_box_roles_follow_position(qtbot):
    box, buttons = build_choice_box(
        None,
        title="T",
        text="x",
        choices=[("A", "dialog-ok"), ("B", "dialog-ok"), ("C", "dialog-cancel")],
        default_index=2,
    )
    qtbot.addWidget(box)

    assert [box.buttonRole(b) for b in buttons] == [
        Role.AcceptRole,
        Role.ActionRole,
        Role.RejectRole,
    ]
    assert box.defaultButton() is buttons[2]
