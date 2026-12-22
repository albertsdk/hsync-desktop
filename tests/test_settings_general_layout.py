# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Layout of the General tab (three sections, switches aligned) and the advanced footer."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QWidget

from hsync_desktop.config import NOTIFICATION_CATEGORIES
from hsync_desktop.i18n import SUPPORTED_LANGUAGES, set_language, tr
from hsync_desktop.settings.tab_indices import _GENERAL_TAB_INDEX
from hsync_desktop.widgets.text import escape_mnemonics, two_line_width


def _open_general_tab(dialog, qtbot):
    dialog._tabs.setCurrentIndex(_GENERAL_TAB_INDEX)
    dialog.show()
    qtbot.wait(1)
    return dialog


def _x(widget, anchor) -> int:
    return widget.mapTo(anchor, widget.rect().topLeft()).x()


class TestGeneralSections:
    """The page is grouped in the sections every HIG recommends."""

    def test_the_tab_ships_three_sections(self, dialog):
        titles = [
            dialog._grp_general_appearance.title(),
            dialog._grp_general_notifications.title(),
            dialog._grp_general_window.title(),
        ]

        # ``_group_box`` escapes ``&`` so the title renders it literally.
        assert titles == [
            escape_mnemonics(tr("settings.group.appearance")),
            escape_mnemonics(tr("settings.group.notifications")),
            escape_mnemonics(tr("settings.group.window")),
        ]

    def test_the_appearance_section_holds_language_theme_and_font(self, dialog):
        group = dialog._grp_general_appearance

        for widget in (dialog.lang_combo, dialog.theme_combo, dialog.font_scale_combo):
            assert group.isAncestorOf(widget)

    def test_the_notifications_section_holds_the_master_switch_and_categories(self, dialog):
        group = dialog._grp_general_notifications

        assert group.isAncestorOf(dialog.notifications_enabled)
        assert group.isAncestorOf(dialog._lbl_notifications_categories)
        assert set(dialog.notification_toggles) == set(NOTIFICATION_CATEGORIES)
        for toggle, label in dialog.notification_toggles.values():
            assert group.isAncestorOf(toggle)
            assert group.isAncestorOf(label)

    def test_the_window_section_holds_the_window_and_startup_switches(self, dialog):
        group = dialog._grp_general_window

        for widget in (
            dialog.tooltips_enabled,
            dialog.show_log_panel,
            dialog.start_at_login,
            dialog.update_check,
        ):
            assert group.isAncestorOf(widget)
        assert not group.isAncestorOf(dialog.show_advanced)


class TestAdvancedDisclosure:
    """The advanced switch sits under the page list, reachable from every page."""

    def test_it_lives_in_the_sidebar_footer_not_on_a_page(self, dialog):
        from hsync_desktop.settings.tab_indices import _SYNC_TAB_INDEX

        footer = dialog.findChild(QWidget, "settingsSidebarFooter")

        assert footer is not None
        assert footer.isAncestorOf(dialog.show_advanced)
        assert footer.isAncestorOf(dialog._lbl_show_advanced)
        for index in (_GENERAL_TAB_INDEX, _SYNC_TAB_INDEX):
            assert not dialog._tabs.widget(index).isAncestorOf(dialog.show_advanced)

    def test_it_stays_visible_whatever_the_page(self, dialog, qtbot):
        from hsync_desktop.settings.tab_indices import _CONNECTION_TAB_INDEX, _SYNC_TAB_INDEX

        dialog.show()
        for index in (_SYNC_TAB_INDEX, _CONNECTION_TAB_INDEX, _GENERAL_TAB_INDEX):
            dialog._tabs.setCurrentIndex(index)
            qtbot.wait(1)
            assert dialog.show_advanced.isVisible()

    def test_its_caption_is_the_switch_buddy(self, dialog):
        assert dialog._lbl_show_advanced.buddy() is dialog.show_advanced
        assert dialog._lbl_show_advanced.text() == tr("settings.show_advanced")

    def test_the_navigation_width_covers_the_footer(self, dialog, qtbot):
        dialog.show()
        qtbot.wait(1)
        footer = dialog.findChild(QWidget, "settingsSidebarFooter")

        assert dialog._tabs.navigation_width() >= footer.width() > 0

    @pytest.mark.parametrize("language", sorted(SUPPORTED_LANGUAGES))
    def test_the_caption_wraps_to_two_lines_at_most(self, dialog, qtbot, language):
        """Squeezed to the list's width it broke into a column of single words."""
        set_language(language)
        dialog._apply_translations()
        dialog.show()
        qtbot.wait(1)
        label = dialog._lbl_show_advanced

        lines = label.heightForWidth(label.width()) / label.fontMetrics().lineSpacing()
        assert lines < 2.5

    def test_the_caption_refits_when_its_font_grows(self, dialog, qtbot):
        dialog.show()
        qtbot.wait(1)
        label = dialog._lbl_show_advanced
        before = label.minimumWidth()
        font = label.font()
        font.setPointSizeF(font.pointSizeF() * 1.5)

        label.setFont(font)
        qtbot.wait(1)

        assert label.minimumWidth() > before
        assert dialog._tabs.navigation_width() >= label.minimumWidth()


class TestTwoLineWidth:
    """``two_line_width`` finds the narrowest two-line break."""

    def test_it_balances_the_two_lines(self, qapp):
        metrics = QFontMetrics(QFont())
        width = two_line_width(metrics, "Show advanced options")

        assert width == 1 + min(
            max(metrics.horizontalAdvance("Show"), metrics.horizontalAdvance("advanced options")),
            max(metrics.horizontalAdvance("Show advanced"), metrics.horizontalAdvance("options")),
        )
        assert width < metrics.horizontalAdvance("Show advanced options")

    def test_text_without_spaces_keeps_its_full_width(self, qapp):
        metrics = QFontMetrics(QFont())

        assert two_line_width(metrics, "显示高级选项") == metrics.horizontalAdvance("显示高级选项")


class TestGeneralSwitchAlignment:
    """A switch row is ``caption [toggle]``: captions and controls in one column."""

    def test_the_switches_of_a_section_share_one_column(self, dialog, qtbot):
        _open_general_tab(dialog, qtbot)

        for switches in (
            (dialog.notifications_enabled,),
            tuple(toggle for toggle, _label in dialog.notification_toggles.values()),
            (
                dialog.tooltips_enabled,
                dialog.show_log_panel,
                dialog.start_at_login,
                dialog.update_check,
            ),
        ):
            columns = {_x(widget, dialog) for widget in switches}
            assert len(columns) == 1, (switches, columns)

    def test_each_caption_precedes_its_switch(self, dialog, qtbot):
        """Label first, control in the field column (the desktop form order)."""
        _open_general_tab(dialog, qtbot)

        pairs = [(dialog.notifications_enabled, dialog._lbl_notifications)]
        pairs += list(dialog.notification_toggles.values())
        for toggle, label in pairs:
            assert _x(label, dialog) < _x(toggle, dialog)

    def test_category_captions_line_up_with_the_master_caption(self, dialog, qtbot):
        _open_general_tab(dialog, qtbot)
        master_x = _x(dialog._lbl_notifications, dialog)

        for _category, (_toggle, label) in dialog.notification_toggles.items():
            assert _x(label, dialog) == master_x

    def test_the_categories_open_with_a_translated_heading(self, dialog, qtbot):
        _open_general_tab(dialog, qtbot)
        heading = dialog._lbl_notifications_categories

        assert heading.text() == tr("settings.notifications_categories")
        assert heading.objectName() == "mutedHint"
        # The heading introduces the block, so it starts where the captions do.
        assert _x(heading, dialog) == _x(dialog._lbl_notifications, dialog)

    def test_the_master_switch_gates_every_category(self, dialog, qtbot):
        _open_general_tab(dialog, qtbot)

        dialog.notifications_enabled.setChecked(False)
        assert not dialog._lbl_notifications_categories.isEnabled()
        assert all(
            not toggle.isEnabled() and not label.isEnabled()
            for toggle, label in dialog.notification_toggles.values()
        )

        dialog.notifications_enabled.setChecked(True)
        assert all(toggle.isEnabled() for toggle, _label in dialog.notification_toggles.values())


class TestSettingsCaptions:
    """Form captions carry no trailing colon: the columns do the separating."""

    def test_no_form_caption_ends_with_a_colon(self, dialog):
        from PySide6.QtWidgets import QFormLayout, QLabel

        captions: list[str] = []
        for form in dialog.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                label = item.widget() if item is not None else None
                if isinstance(label, QLabel) and label.text().strip():
                    captions.append(label.text())
        assert captions, "no form captions found"
        offenders = [text for text in captions if text.rstrip().endswith((":", "："))]
        assert not offenders, offenders
