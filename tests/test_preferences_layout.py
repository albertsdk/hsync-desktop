# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Layout of the Preferences pages: their sections and the switch columns."""

from __future__ import annotations

from PySide6.QtWidgets import QFormLayout, QLabel

from hsync_desktop.config import NOTIFICATION_CATEGORIES
from hsync_desktop.i18n import tr
from hsync_desktop.preferences.dialog import (
    ADVANCED_PAGE,
    GENERAL_PAGE,
    NETWORK_PAGE,
    NOTIFICATIONS_PAGE,
)
from hsync_desktop.widgets.text import escape_mnemonics


def _open_page(preferences, qtbot, page: int):
    preferences.set_current_page(page)
    preferences.show()
    qtbot.wait(1)
    return preferences


def _x(widget, anchor) -> int:
    return widget.mapTo(anchor, widget.rect().topLeft()).x()


class TestPages:
    def test_the_pages_are_general_notifications_network_advanced(self, preferences):
        assert preferences._tabs.count() == 4
        assert [preferences._page_title(i) for i in range(4)] == [
            tr("settings.general"),
            tr("settings.group.notifications"),
            tr("settings.group.network"),
            tr("settings.advanced"),
        ]

    def test_each_page_holds_its_groups(self, preferences):
        pages = {
            GENERAL_PAGE: (
                preferences._grp_appearance,
                preferences._grp_window,
                preferences._grp_warnings,
            ),
            NOTIFICATIONS_PAGE: (preferences._grp_notifications,),
            NETWORK_PAGE: (preferences._grp_bandwidth,),
            ADVANCED_PAGE: (preferences._grp_logging,),
        }
        for page, groups in pages.items():
            for group in groups:
                assert preferences._tabs.widget(page).isAncestorOf(group)

    def test_the_general_page_ships_three_sections(self, preferences):
        titles = [
            preferences._grp_appearance.title(),
            preferences._grp_window.title(),
            preferences._grp_warnings.title(),
        ]

        # ``_group_box`` escapes ``&`` so the title renders it literally.
        assert titles == [
            escape_mnemonics(tr("settings.group.appearance")),
            escape_mnemonics(tr("settings.group.window")),
            escape_mnemonics(tr("settings.group.warnings")),
        ]

    def test_the_appearance_section_holds_language_theme_and_font(self, preferences):
        group = preferences._grp_appearance

        for widget in (
            preferences.lang_combo,
            preferences.theme_combo,
            preferences.font_scale_combo,
        ):
            assert group.isAncestorOf(widget)

    def test_the_notifications_section_holds_the_master_switch_and_categories(self, preferences):
        group = preferences._grp_notifications

        assert group.isAncestorOf(preferences.notifications_enabled)
        assert group.isAncestorOf(preferences._lbl_notifications_categories)
        assert set(preferences.notification_toggles) == set(NOTIFICATION_CATEGORIES)
        for toggle, label in preferences.notification_toggles.values():
            assert group.isAncestorOf(toggle)
            assert group.isAncestorOf(label)

    def test_the_window_section_holds_the_window_and_startup_switches(self, preferences):
        group = preferences._grp_window

        for widget in (
            preferences.tooltips_enabled,
            preferences.show_log_panel,
            preferences.start_at_login,
            preferences.update_check,
        ):
            assert group.isAncestorOf(widget)

    def test_the_bandwidth_caps_sit_on_the_network_page(self, preferences):
        group = preferences._grp_bandwidth
        assert group.isAncestorOf(preferences.bandwidth_upload)
        assert group.isAncestorOf(preferences.bandwidth_download)

    def test_detailed_logging_sits_on_the_advanced_page(self, preferences):
        assert preferences._grp_logging.isAncestorOf(preferences.verbose)
        # The quiet switch stays out of sight: only a hand-edited store sets it.
        assert preferences.quiet.isHidden()

    def test_no_page_has_an_advanced_row(self, preferences):
        assert not hasattr(preferences, "show_advanced")


class TestSwitchAlignment:
    """A switch row is ``caption [toggle]``: captions and controls in one column."""

    def test_the_switches_of_a_section_share_one_column(self, preferences, qtbot):
        _open_page(preferences, qtbot, GENERAL_PAGE)
        window_switches = (
            preferences.tooltips_enabled,
            preferences.show_log_panel,
            preferences.start_at_login,
            preferences.update_check,
        )
        assert len({_x(widget, preferences) for widget in window_switches}) == 1

        _open_page(preferences, qtbot, NOTIFICATIONS_PAGE)
        categories = tuple(toggle for toggle, _label in preferences.notification_toggles.values())
        assert len({_x(widget, preferences) for widget in categories}) == 1

    def test_each_caption_precedes_its_switch(self, preferences, qtbot):
        """Label first, control in the field column (the desktop form order)."""
        _open_page(preferences, qtbot, NOTIFICATIONS_PAGE)

        pairs = [(preferences.notifications_enabled, preferences._lbl_notifications)]
        pairs += list(preferences.notification_toggles.values())
        for toggle, label in pairs:
            assert _x(label, preferences) < _x(toggle, preferences)

    def test_category_captions_line_up_with_the_master_caption(self, preferences, qtbot):
        _open_page(preferences, qtbot, NOTIFICATIONS_PAGE)
        master_x = _x(preferences._lbl_notifications, preferences)

        for _category, (_toggle, label) in preferences.notification_toggles.items():
            assert _x(label, preferences) == master_x

    def test_the_categories_open_with_a_translated_heading(self, preferences, qtbot):
        _open_page(preferences, qtbot, NOTIFICATIONS_PAGE)
        heading = preferences._lbl_notifications_categories

        assert heading.text() == tr("settings.notifications_categories")
        assert heading.objectName() == "mutedHint"
        # The heading introduces the block, so it starts where the captions do.
        assert _x(heading, preferences) == _x(preferences._lbl_notifications, preferences)

    def test_the_master_switch_gates_every_category(self, preferences, qtbot):
        _open_page(preferences, qtbot, NOTIFICATIONS_PAGE)

        preferences.notifications_enabled.setChecked(False)
        assert not preferences._lbl_notifications_categories.isEnabled()
        assert all(
            not toggle.isEnabled() and not label.isEnabled()
            for toggle, label in preferences.notification_toggles.values()
        )

        preferences.notifications_enabled.setChecked(True)
        assert all(
            toggle.isEnabled() for toggle, _label in preferences.notification_toggles.values()
        )


class TestCaptions:
    """Form captions carry no trailing colon: the columns do the separating."""

    def test_no_form_caption_ends_with_a_colon(self, preferences):
        captions: list[str] = []
        for form in preferences.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                label = item.widget() if item is not None else None
                if isinstance(label, QLabel) and label.text().strip():
                    captions.append(label.text())
        assert captions, "no form captions found"
        offenders = [text for text in captions if text.rstrip().endswith((":", "："))]
        assert not offenders, offenders
