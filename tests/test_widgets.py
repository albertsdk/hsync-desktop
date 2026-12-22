# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.widgets module."""

from pathlib import Path


class TestWidgetsModule:
    """Test widgets module imports."""

    def test_toggle_switch_import(self):
        """Test that ToggleSwitch can be imported."""
        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        assert ToggleSwitch is not None

    def test_widgets_init_exists(self):
        """Test that widgets __init__ can be imported."""
        from hsync_desktop.widgets import ToggleSwitch

        assert ToggleSwitch is not None


class TestToggleSwitchConstants:
    """Test that ToggleSwitch class has expected methods."""

    def test_toggle_switch_has_size_hint(self):
        """Test ToggleSwitch has sizeHint method."""
        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        assert hasattr(ToggleSwitch, "sizeHint")
        assert callable(ToggleSwitch.sizeHint)

    def test_toggle_switch_has_minimum_size_hint(self):
        """Test ToggleSwitch has minimumSizeHint method."""
        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        assert hasattr(ToggleSwitch, "minimumSizeHint")
        assert callable(ToggleSwitch.minimumSizeHint)

    def test_toggle_switch_has_paint_event(self):
        """Test ToggleSwitch has paintEvent method."""
        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        assert hasattr(ToggleSwitch, "paintEvent")

    def test_toggle_switch_has_enter_event(self):
        """Test ToggleSwitch has enterEvent method."""
        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        assert hasattr(ToggleSwitch, "enterEvent")

    def test_toggle_switch_inherits_qabstractbutton(self):
        """Test ToggleSwitch inherits from QAbstractButton."""
        from PySide6.QtWidgets import QAbstractButton

        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        assert issubclass(ToggleSwitch, QAbstractButton)

    def test_toggle_switch_has_thumb_position_property(self):
        """Test ToggleSwitch has thumb_position property."""
        from PySide6.QtCore import Property

        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        # Check that thumb_position is a Property
        assert hasattr(ToggleSwitch, "thumb_position")
        assert isinstance(ToggleSwitch.thumb_position, Property)


class TestWidgetsPackage:
    """Test widgets package structure."""

    def test_widgets_dir_exists(self):
        """Test widgets directory exists."""
        widgets_dir = Path(__file__).parent.parent / "hsync_desktop" / "widgets"
        assert widgets_dir.exists()

    def test_toggle_switch_file_exists(self):
        """Test toggle_switch.py file exists."""
        toggle_file = (
            Path(__file__).parent.parent / "hsync_desktop" / "widgets" / "toggle_switch.py"
        )
        assert toggle_file.exists()

    def test_toggle_switch_file_not_empty(self):
        """Test toggle_switch.py is not empty."""
        toggle_file = (
            Path(__file__).parent.parent / "hsync_desktop" / "widgets" / "toggle_switch.py"
        )
        assert toggle_file.stat().st_size > 0


class TestToggleSwitchTranslucentPalette:
    """Windows 11's palette has translucent text roles; the off track keeps that."""

    def test_a_translucent_placeholder_paints_a_grey_off_track(self, qtbot):
        from PySide6.QtGui import QColor, QImage, QPalette
        from PySide6.QtWidgets import QWidget

        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        toggle = ToggleSwitch()
        qtbot.addWidget(toggle)
        palette = toggle.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(0, 0, 0, 128))
        toggle.setPalette(palette)
        toggle.resize(44, 24)
        toggle.show()
        qtbot.wait(50)

        # Painted over white without the window background: half-transparent
        # black reads mid grey there, an opaque one black.
        image = QImage(toggle.size(), QImage.Format.Format_ARGB32)
        image.fill(QColor("#FFFFFF"))
        toggle.render(image, renderFlags=QWidget.RenderFlag.DrawChildren)
        # The track's right half: the thumb rests on the left while off.
        track = image.pixelColor(34, 12)

        assert 100 <= track.lightness() <= 160


class TestToggleSwitchDisabledState:
    """A disabled switch must look disabled and ignore clicks."""

    @staticmethod
    def _toggle(qtbot, enabled: bool):
        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        toggle = ToggleSwitch()
        qtbot.addWidget(toggle)
        toggle.resize(44, 24)
        toggle.setChecked(True)
        toggle.setEnabled(enabled)
        toggle.show()
        qtbot.wait(200)  # the thumb animation runs 150 ms
        return toggle

    def test_the_disabled_paint_differs_from_the_enabled_one(self, qtbot):
        enabled = self._toggle(qtbot, enabled=True).grab().toImage()
        disabled = self._toggle(qtbot, enabled=False).grab().toImage()

        assert enabled.pixelColor(22, 12) != disabled.pixelColor(22, 12)

    def test_a_disabled_switch_ignores_clicks_and_recovers(self, qtbot):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        toggle = self._toggle(qtbot, enabled=False)

        QTest.mouseClick(toggle, Qt.MouseButton.LeftButton, pos=QPoint(22, 12))
        assert toggle.isChecked() is True

        toggle.setEnabled(True)
        QTest.mouseClick(toggle, Qt.MouseButton.LeftButton, pos=QPoint(22, 12))
        assert toggle.isChecked() is False


class TestOptoutConfirmBox:
    """A confirm box that may be silenced keeps the shared contract."""

    def test_the_optout_starts_unchecked(self, qtbot):
        from hsync_desktop.widgets.dialogs import build_optout_confirm_box

        box, checkbox = build_optout_confirm_box(
            None,
            title="Risk",
            text="Continue?",
            checkbox_text="Don't ask again",
        )
        qtbot.addWidget(box)

        assert box.checkBox() is checkbox
        assert checkbox.text() == "Don't ask again"
        assert checkbox.isChecked() is False

    def test_it_keeps_the_localized_yes_no_contract(self, qtbot):
        from PySide6.QtWidgets import QMessageBox

        from hsync_desktop.i18n import tr
        from hsync_desktop.icons import icon
        from hsync_desktop.widgets.dialogs import build_optout_confirm_box

        box, _checkbox = build_optout_confirm_box(
            None,
            title="Risk",
            text="Continue?",
            checkbox_text="Don't ask again",
        )
        qtbot.addWidget(box)
        yes = box.button(QMessageBox.StandardButton.Yes)
        no = box.button(QMessageBox.StandardButton.No)

        assert yes.text() == tr("action.yes")
        assert no.text() == tr("action.no")
        assert box.defaultButton() is no
        assert yes.icon().cacheKey() == icon("dialog-ok").cacheKey()
        assert no.icon().cacheKey() == icon("dialog-cancel").cacheKey()


class TestConfirmBox:
    """A Yes/No confirm carries the app icons without the app-wide filter."""

    def test_the_yes_no_buttons_carry_the_app_icons_at_build(self, qtbot):
        from PySide6.QtWidgets import QMessageBox

        from hsync_desktop.icons import icon
        from hsync_desktop.widgets.dialogs import build_confirm_box

        box = build_confirm_box(None, title="Stop", text="Stop the sync?")
        qtbot.addWidget(box)
        yes = box.button(QMessageBox.StandardButton.Yes)
        no = box.button(QMessageBox.StandardButton.No)

        # Set at build time, so a platform style that paints its own glyph on a
        # standard button cannot override the app's.
        assert yes.icon().cacheKey() == icon("dialog-ok").cacheKey()
        assert no.icon().cacheKey() == icon("dialog-cancel").cacheKey()


class TestDestructiveConfirmBox:
    """A destructive confirm names the verb, localizes Cancel and stays safe."""

    def _box(self, qtbot):
        from hsync_desktop.widgets.dialogs import build_destructive_confirm_box

        box, accept, checkbox = build_destructive_confirm_box(
            None,
            title="Delete share",
            text="Delete the share?",
            accept_text="Delete",
            checkbox_text="Also clear its local sync state",
        )
        qtbot.addWidget(box)
        return box, accept, checkbox

    def test_the_accept_button_repeats_the_verb(self, qtbot):
        from hsync_desktop.icons import icon

        _box, accept, _checkbox = self._box(qtbot)

        assert accept.text() == "Delete"
        assert accept.icon().cacheKey() == icon("edit-delete").cacheKey()

    def test_cancel_is_localized_and_is_the_default(self, qtbot):
        from hsync_desktop.i18n import tr
        from hsync_desktop.icons import icon

        box, _accept, _checkbox = self._box(qtbot)
        cancel = box.defaultButton()

        assert cancel is not None
        assert cancel.text() == tr("action.cancel")
        assert cancel.icon().cacheKey() == icon("dialog-cancel").cacheKey()

    def test_the_optout_checkbox_starts_checked(self, qtbot):
        box, _accept, checkbox = self._box(qtbot)

        assert box.checkBox() is checkbox
        assert checkbox is not None and checkbox.isChecked() is True

    def test_without_a_checkbox_the_box_has_none(self, qtbot):
        from hsync_desktop.widgets.dialogs import build_destructive_confirm_box

        box, _accept, checkbox = build_destructive_confirm_box(
            None, title="t", text="x", accept_text="Delete"
        )
        qtbot.addWidget(box)

        assert checkbox is None
        assert box.checkBox() is None


class TestCopyWithFeedback:
    def test_copies_and_restores_the_label(self, qtbot):
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QPushButton

        from hsync_desktop.widgets.clipboard import copy_with_feedback

        button = QPushButton("Copy")
        qtbot.addWidget(button)

        copy_with_feedback(
            button,
            "payload",
            copied_text="Copied",
            restore_text="Copy",
            restore_ms=10,
        )

        clipboard = QGuiApplication.clipboard()
        assert clipboard is not None
        assert clipboard.text() == "payload"
        assert button.text() == "Copied"
        qtbot.wait(50)
        assert button.text() == "Copy"

    def test_a_second_click_restarts_the_timer_with_the_new_text(self, qtbot):
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QPushButton

        from hsync_desktop.widgets.clipboard import copy_with_feedback

        button = QPushButton("Copy")
        qtbot.addWidget(button)

        copy_with_feedback(button, "one", copied_text="Copied", restore_text="Copy", restore_ms=10)
        copy_with_feedback(button, "two", copied_text="Copied", restore_text="Copy", restore_ms=10)

        clipboard = QGuiApplication.clipboard()
        assert clipboard is not None
        assert clipboard.text() == "two"
        qtbot.wait(50)
        assert button.text() == "Copy"


class TestToggleSwitchTrailing:
    """A trailing switch fills its column but only the drawn switch reacts."""

    def test_trailing_switch_expands_and_hits_only_at_the_end(self, qtbot):
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QSizePolicy

        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        toggle = ToggleSwitch()
        qtbot.addWidget(toggle)
        toggle.set_trailing(True)
        assert toggle.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding
        toggle.resize(300, toggle.sizeHint().height())
        middle = toggle.height() // 2
        assert toggle.hitButton(QPoint(295, middle))
        assert not toggle.hitButton(QPoint(10, middle))

    def test_default_switch_hits_from_the_start(self, qtbot):
        from PySide6.QtCore import QPoint

        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        toggle = ToggleSwitch()
        qtbot.addWidget(toggle)
        toggle.resize(300, toggle.sizeHint().height())
        middle = toggle.height() // 2
        assert toggle.hitButton(QPoint(10, middle))
        assert not toggle.hitButton(QPoint(295, middle))

    def test_switch_takes_keyboard_focus(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        toggle = ToggleSwitch()
        qtbot.addWidget(toggle)
        assert toggle.focusPolicy() == Qt.FocusPolicy.StrongFocus
