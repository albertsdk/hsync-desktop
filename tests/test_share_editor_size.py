# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The share editor scrolls tall pages and stays within the screen.

A tall Advanced page must not force a tall, fixed window: every tab page scrolls,
and ``finalize_size`` clamps the resizable dialog to the screen.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtWidgets import QBoxLayout, QPushButton, QScrollArea, QWidget

import hsync_desktop.i18n as i18n_module
import hsync_desktop.settings.tab_builders as tab_builders
from hsync_desktop.i18n import get_language, set_language
from hsync_desktop.settings.share_editor import _ADVANCED_TAB_INDEX, _CONNECTION_TAB_INDEX
from tests._helpers import make_share_editor


def _fresh_dialog(qtbot, monkeypatch, tmp_path):
    """A ShareEditor on an isolated store, for geometry that follows the font."""
    import hsync_desktop.settings.share_editor as dialog_mod

    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(dialog_mod, "app_settings", lambda *a, **k: store)
    dlg = make_share_editor(qtbot)
    qtbot.addWidget(dlg)
    return dlg


def _column_of(dialog, index) -> QWidget:
    """The capped column widget of tab *index* (not the wrapper around it)."""
    wrapper = dialog._tabs.widget(index).findChild(QScrollArea).widget()
    return wrapper.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)[0]


def _measure_of(dialog, index) -> int:
    """The column measure of tab *index*.

    Each page's scroll area gives its viewport a bar's width less when the page
    scrolls, so the *realized* column can be a few pixels narrower; the measure
    is what every tab must share.
    """
    return dialog._tabs.widget(index).findChild(QScrollArea).widget().max_width


class TestScrollableTabs:
    def test_every_tab_page_scrolls(self, dialog):
        for index in range(dialog._tabs.count()):
            page = dialog._tabs.widget(index)
            assert page is not None
            assert page.findChild(QScrollArea) is not None, f"tab {index} has no scroll area"


class TestLabelColumnSplit:
    """Captions reserve a fixed share of the measure so descriptions wrap less."""

    def test_every_caption_reserves_the_label_column(self, dialog):
        from PySide6.QtWidgets import QFormLayout, QLabel

        from hsync_desktop.settings.tab_layout import _LABEL_COLUMN_MIN_WIDTH

        assert _LABEL_COLUMN_MIN_WIDTH > 0
        labels = []
        for index in range(dialog._tabs.count()):
            page = dialog._tabs.widget(index)
            assert page is not None
            for form in page.findChildren(QFormLayout):
                for row in range(form.rowCount()):
                    item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                    widget = item.widget() if item is not None else None
                    if isinstance(widget, QLabel):
                        labels.append(widget)
        assert labels
        assert all(lbl.minimumWidth() == _LABEL_COLUMN_MIN_WIDTH for lbl in labels)


class TestResizableDialog:
    def test_minimum_width_covers_the_content_and_description_cap(self, dialog):
        # The mode option sentences cap their width below the dialog's; the
        # content only raises the minimum above the 640 px floor.
        assert dialog.minimumWidth() >= 640

    def test_dialog_is_not_fixed_size(self, dialog):
        # setFixedSize was removed: the dialog can grow/shrink and be maximized.
        assert dialog.maximumWidth() > dialog.minimumWidth()
        assert dialog.maximumHeight() > dialog.minimumHeight()


class TestScreenClamp:
    _AVAIL = QSize(1024, 600)

    @staticmethod
    def _clamp(monkeypatch, dialog, avail) -> None:
        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: avail)
        tab_builders.finalize_size(dialog)

    def test_dialog_fits_a_small_screen(self, monkeypatch, dialog):
        self._clamp(monkeypatch, dialog, self._AVAIL)
        assert dialog.width() <= int(self._AVAIL.width() * 0.9)
        assert dialog.height() <= int(self._AVAIL.height() * 0.9)

    def test_showing_advanced_still_fits_the_screen(self, monkeypatch, dialog):
        dialog.set_show_advanced(False)
        self._clamp(monkeypatch, dialog, self._AVAIL)
        dialog.set_show_advanced(True)  # triggers the re-clamp
        assert dialog.height() <= int(self._AVAIL.height() * 0.9)

    def test_offscreen_guard_keeps_a_usable_size(self, monkeypatch, dialog):
        # A headless platform may report no usable geometry: never resize to 0.
        self._clamp(monkeypatch, dialog, None)
        assert dialog.width() >= 640
        assert dialog.height() > 0

    def test_toggling_advanced_preserves_a_maximized_dialog(self, monkeypatch, dialog):
        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: self._AVAIL)
        dialog.setWindowState(Qt.WindowState.WindowMaximized)
        dialog.set_show_advanced(True)  # re-fit must not de-maximize
        assert dialog.isMaximized()

    def test_toggling_advanced_keeps_a_user_resized_geometry(self, monkeypatch, dialog):
        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: self._AVAIL)
        dialog.resize(1100, 900)
        dialog.set_show_advanced(True)  # re-fit must not shrink the window
        assert (dialog.width(), dialog.height()) == (1100, 900)


class TestFitCurrentTab:
    """A tab whose content fits the screen grows the dialog instead of scrolling."""

    def test_grows_to_remove_the_scrollbar_when_content_fits(self, qtbot, dialog, monkeypatch):
        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(4000, 4000))
        dialog.show()
        qtbot.waitExposed(dialog)
        qtbot.wait(10)
        dialog.resize(800, 320)

        tab_builders.fit_current_tab(dialog)

        scroll = dialog._tabs.currentWidget().findChild(QScrollArea)
        assert scroll.verticalScrollBar().maximum() == 0
        assert dialog.height() > 320

    def test_never_exceeds_the_screen(self, qtbot, dialog, monkeypatch):
        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(1024, 600))
        dialog.show()
        qtbot.waitExposed(dialog)
        qtbot.wait(10)
        dialog.resize(800, 300)

        tab_builders.fit_current_tab(dialog)

        assert dialog.height() <= int(600 * 0.9)


class TestContentWidth:
    """The dialog is wide enough for every tab's content (no clipped controls)."""

    def test_width_fits_the_p2p_test_button(self, qtbot, dialog, monkeypatch):
        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(4000, 4000))
        dialog.show()
        qtbot.waitExposed(dialog)
        qtbot.wait(10)
        index = next(
            i
            for i in range(dialog._tabs.count())
            if dialog._tabs.widget(i).isAncestorOf(dialog.btn_test_connection)
        )
        dialog._tabs.setCurrentIndex(index)
        dialog.setMinimumWidth(640)
        dialog.resize(640, dialog.height())

        tab_builders.fit_current_tab(dialog)

        scroll = dialog._tabs.currentWidget().findChild(QScrollArea)
        assert dialog.width() >= scroll.widget().sizeHint().width()
        assert dialog.minimumWidth() >= scroll.widget().sizeHint().width()

    def test_the_trust_action_rows_are_not_clipped(self, qtbot, dialog, monkeypatch, tmp_path):
        """Both mode tabs fit their button pair in every locale.

        The pair is added as a spanning form row: the field column is only as
        wide as the caption column leaves it, so the labels must not clip there.
        """
        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(4000, 4000))
        store = QSettings(str(tmp_path / "lang.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(i18n_module, "app_settings", lambda *a, **k: store)
        dialog.show()
        qtbot.waitExposed(dialog)
        qtbot.wait(10)
        pairs = (
            (_CONNECTION_TAB_INDEX, (dialog.btn_manage_trusted_keys, dialog.btn_test_rendezvous)),
            (
                _CONNECTION_TAB_INDEX,
                (dialog.btn_manage_trusted_keys_server, dialog.btn_test_connection),
            ),
        )
        previous = get_language()
        try:
            for lang in ("en", "it", "de", "es", "ru"):
                set_language(lang)
                dialog._apply_translations()
                for index, buttons in pairs:
                    dialog._tabs.setCurrentIndex(index)
                    qtbot.wait(5)
                    for button in buttons:
                        assert button.width() >= button.sizeHint().width(), (
                            lang,
                            button.text(),
                        )
        finally:
            set_language(previous)
            dialog._apply_translations()


class TestActionRow:
    """The button pair stacks instead of clipping when one row is too narrow."""

    def test_the_row_stacks_and_unstacks_with_the_available_width(self, qtbot, monkeypatch):
        """The direction follows the width the form gives the row.

        The width is supplied instead of resized: a visible top-level widget is
        sized by its own layout, which would defeat the harness.
        """
        from hsync_desktop.settings.form_helpers import _action_row

        first, second = QPushButton("Manage trusted servers"), QPushButton("Test Connection")
        row = _action_row(first, second)
        qtbot.addWidget(row)
        pair_need = first.sizeHint().width() + second.sizeHint().width() + row.layout().spacing()

        monkeypatch.setattr(type(row), "width", lambda self: pair_need - 40)
        row._apply_direction()
        assert row.layout().direction() == QBoxLayout.Direction.TopToBottom

        monkeypatch.setattr(type(row), "width", lambda self: pair_need + 200)
        row._apply_direction()
        assert row.layout().direction() == QBoxLayout.Direction.LeftToRight

    def test_a_row_that_stacks_in_place_gets_the_stacked_height(self, qtbot):
        """Stacking during the form's own layout pass must reach the form.

        The direction flips inside ``resizeEvent``, while the parent layout is
        placing its children: a synchronous geometry update was lost there, so
        the row kept its one-button height and squeezed both buttons (seen with
        the wider windows11 buttons, where the trust pair stacks).
        """
        from PySide6.QtWidgets import QFormLayout, QLineEdit, QWidget

        from hsync_desktop.settings.form_helpers import _action_row

        first, second = QPushButton("Manage trusted servers"), QPushButton("Test Connection")
        pair_need = first.sizeHint().width() + second.sizeHint().width()
        host = QWidget()
        qtbot.addWidget(host)
        form = QFormLayout(host)
        form.addRow("Field", QLineEdit())
        row = _action_row(first, second)
        form.addRow(row)
        host.setFixedWidth(pair_need - 60)
        host.show()
        qtbot.waitExposed(host)
        qtbot.wait(20)

        assert row.layout().direction() == QBoxLayout.Direction.TopToBottom
        assert row.height() >= row.sizeHint().height()
        assert first.height() >= first.sizeHint().height()
        assert second.height() >= second.sizeHint().height()

    def test_a_row_that_stacks_in_place_lays_the_buttons_out_at_once(self, qtbot):
        """The pass that flips the row also gives the buttons the stacked geometry.

        The flip happens inside the row's own ``resizeEvent``, while the form is
        placing it: the buttons kept the side-by-side geometry until a later
        pass, so both labels showed clipped for a frame.
        """
        from PySide6.QtWidgets import QFormLayout, QLineEdit, QWidget

        from hsync_desktop.settings.form_helpers import _action_row

        first, second = QPushButton("Manage trusted servers"), QPushButton("Test Connection")
        pair_need = first.sizeHint().width() + second.sizeHint().width()
        host = QWidget()
        qtbot.addWidget(host)
        form = QFormLayout(host)
        form.addRow("Field", QLineEdit())
        row = _action_row(first, second)
        form.addRow(row)
        host.setFixedWidth(pair_need + 200)
        host.show()
        qtbot.waitExposed(host)
        qtbot.wait(20)
        assert row.layout().direction() == QBoxLayout.Direction.LeftToRight

        host.setFixedWidth(pair_need - 60)

        assert row.layout().direction() == QBoxLayout.Direction.TopToBottom
        assert first.width() == row.width()
        assert second.width() == row.width()
        assert second.y() >= first.y() + first.height()

    def test_the_stacked_row_still_advertises_the_pair_width(self, qtbot, monkeypatch):
        """A stacked row keeps reporting the width that would unfold it.

        The settings page measures this row to size the dialog. Advertising only
        the stacked column made a narrow measurement permanent: the page asked
        for a width that could never fit the pair, so the buttons stayed stacked.
        """
        from hsync_desktop.settings.form_helpers import _action_row

        first, second = QPushButton("Manage trusted servers"), QPushButton("Test Connection")
        row = _action_row(first, second)
        qtbot.addWidget(row)
        pair_need = first.sizeHint().width() + second.sizeHint().width() + row.layout().spacing()

        monkeypatch.setattr(type(row), "width", lambda self: pair_need - 40)
        row._apply_direction()
        assert row.layout().direction() == QBoxLayout.Direction.TopToBottom
        assert row.sizeHint().width() >= pair_need

    def test_minimum_height_never_below_the_button_height(self, qtbot):
        """A style may report a button minimum below its size hint."""
        from hsync_desktop.settings.form_helpers import _action_row

        class _Button(QWidget):
            def sizeHint(self) -> QSize:
                return QSize(100, 70)

            def minimumSizeHint(self) -> QSize:
                return QSize(100, 69)

        row = _action_row(_Button(), _Button())
        qtbot.addWidget(row)

        assert row.minimumSizeHint().height() >= row.sizeHint().height()

    def test_the_pair_is_trailing_aligned_when_side_by_side(self, qtbot, monkeypatch):
        """The pair ends on the content's trailing edge, not under the captions.

        Left-aligned under the caption column would look detached from the fields,
        so the lead stretch holds it against the field/content edge. The stacked
        fallback keeps the buttons top-aligned instead of bottom-aligned.
        """
        from PySide6.QtWidgets import QSizePolicy

        from hsync_desktop.settings.form_helpers import _action_row

        row = _action_row(QPushButton("Manage trusted servers"), QPushButton("Test Connection"))
        qtbot.addWidget(row)
        box = row.layout()

        monkeypatch.setattr(type(row), "width", lambda self: 5000)
        row._apply_direction()

        lead = box.itemAt(0).spacerItem()
        trail = box.itemAt(box.count() - 1).spacerItem()
        assert lead is not None and trail is not None
        assert lead.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding
        assert trail.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Fixed

        monkeypatch.setattr(type(row), "width", lambda self: 1)
        row._apply_direction()

        assert lead.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Fixed
        assert trail.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding


class TestEveryTabKeepsTheReadingColumn:
    """Every tab shares one measure; the rows adapt instead of the column.

    The column never takes its content's size hint as a floor, else the tab whose
    rows ask for more — a large system font, a long translation — would stretch
    towards the window edge while the others stay centred, and the whole editor
    would grow with it. Labels wrap, lone buttons span both columns and a
    pair that cannot fit side by side stacks (``form_helpers._ActionRow``); the
    one thing the measure still follows is an action button wider than it, which
    cannot wrap or elide (``tab_builders.fit_column_width``).
    """

    _SCALES = (1.0, 1.25, 1.5)
    _LOCALES = ("en", "it", "de", "pl", "ru", "ja", "zh")

    def test_every_tab_keeps_the_measure_and_nothing_clips(self, qtbot, monkeypatch, tmp_path):
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication, QLabel, QPushButton

        from hsync_desktop.settings.tab_layout import _CONTENT_MAX_WIDTH

        app = QApplication.instance()
        base = app.font()
        previous = get_language()
        try:
            for scale in self._SCALES:
                font = QFont(base)
                font.setPointSizeF(base.pointSizeF() * scale)
                app.setFont(font)
                for lang in self._LOCALES:
                    set_language(lang)
                    dialog = _fresh_dialog(qtbot, monkeypatch, tmp_path)
                    # The Advanced tab is hidden until *Show advanced options* is
                    # on, and ``set_current_tab`` falls back to the first visible
                    # tab: without this the loop would measure the Sync page twice.
                    dialog.set_show_advanced(True)
                    dialog.resize(1400, 900)
                    dialog.show()
                    qtbot.waitExposed(dialog)
                    widths = []
                    measures = []
                    for index in range(dialog._tabs.count()):
                        dialog.set_current_tab(index)
                        qtbot.wait(10)
                        assert dialog._tabs.currentIndex() == index, f"tab {index} is hidden"
                        column = _column_of(dialog, index)
                        measure = _measure_of(dialog, index)
                        where = f"scale={scale} locale={lang} tab={dialog._tabs.tabText(index)}"
                        wrapper = column.parentWidget()
                        # The measure is a floor: an uncuttable button may widen it.
                        assert measure >= _CONTENT_MAX_WIDTH, where
                        assert column.width() >= min(wrapper.width(), measure), where
                        widths.append(column.width())
                        measures.append(measure)
                        for widget in column.findChildren(QWidget):
                            if (
                                not isinstance(widget, (QLabel, QPushButton))
                                or not widget.isVisible()
                            ):
                                continue
                            if isinstance(widget, QLabel) and widget.wordWrap():
                                continue
                            assert widget.sizeHint().width() <= widget.width() + 1, (
                                f"{where}: {widget.text()!r}"
                            )
                    assert len(set(measures)) == 1, f"scale={scale} locale={lang}: {measures}"
                    # A page that scrolls loses the bar's width from its viewport;
                    # the realized columns may differ by that much, never more.
                    assert max(widths) - min(widths) <= tab_builders._scrollbar_allowance(), (
                        f"scale={scale} locale={lang}: {widths}"
                    )
        finally:
            app.setFont(base)
            set_language(previous)

    def test_a_pair_past_the_measure_stacks_instead_of_widening(self, qtbot, monkeypatch, tmp_path):
        from hsync_desktop.settings.tab_layout import _CONTENT_MAX_WIDTH

        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(4000, 4000))
        dialog = _fresh_dialog(qtbot, monkeypatch, tmp_path)
        dialog.show()
        qtbot.waitExposed(dialog)
        dialog.set_current_tab(_CONNECTION_TAB_INDEX)
        qtbot.wait(10)

        buttons = (dialog.btn_manage_trusted_keys, dialog.btn_test_rendezvous)
        row = buttons[0].parent()
        assert row is buttons[1].parent()
        # Repeat the labels until the pair outgrows the measure, the way a long
        # translation or a large system font does.
        label = buttons[0].text()
        for _ in range(6):
            need = sum(button.sizeHint().width() for button in buttons) + row.layout().spacing()
            if need > _CONTENT_MAX_WIDTH:
                break
            for button in buttons:
                button.setText(f"{button.text()} {label}")
        qtbot.wait(10)
        tab_builders.fit_current_tab(dialog)
        qtbot.wait(10)

        assert _measure_of(dialog, _CONNECTION_TAB_INDEX) >= _CONTENT_MAX_WIDTH
        assert row.layout().direction() == QBoxLayout.Direction.TopToBottom


class TestColumnFitsAnUncuttableControl:
    """A button cannot wrap or elide, so the measure grows instead of clipping.

    The Windows build runs with larger system metrics, where a translated action
    label can need more than the 612 px a 640 px column leaves. A longer label
    reproduces that geometry on every platform, and every tab must keep the
    same, wider measure.
    """

    def test_a_long_action_button_widens_every_tab(self, qtbot, monkeypatch, tmp_path):
        from hsync_desktop.settings.tab_layout import _CONTENT_MAX_WIDTH

        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(4000, 4000))
        dialog = _fresh_dialog(qtbot, monkeypatch, tmp_path)
        dialog.set_show_advanced(True)
        dialog.resize(1400, 900)
        dialog.show()
        qtbot.waitExposed(dialog)

        button = dialog.btn_reset_state
        button.setText(" ".join([button.text()] * 10))
        qtbot.wait(10)
        tab_builders.finalize_size(dialog)
        qtbot.wait(10)

        measures = []
        for index in range(dialog._tabs.count()):
            dialog.set_current_tab(index)
            qtbot.wait(10)
            measures.append(_measure_of(dialog, index))
        assert len(set(measures)) == 1, measures
        assert measures[0] > _CONTENT_MAX_WIDTH

        dialog.set_current_tab(_ADVANCED_TAB_INDEX)
        qtbot.wait(10)
        assert button.width() >= button.sizeHint().width()

    def test_grows_past_the_screen_fraction_when_the_window_already_exceeds_it(
        self, qtbot, monkeypatch, tmp_path
    ):
        """An action button is not clipped when the window is already wider.

        The window is open at 1400 px on a reported 800 px screen: capping
        ``fit_current_tab`` at 90 % of that screen would refuse to grow it for a
        wide action button and leave the column narrower than its measure (a
        Windows font at 150 % produces that geometry).
        """
        monkeypatch.setattr(tab_builders, "_available_screen_size", lambda _dlg: QSize(800, 600))
        dialog = _fresh_dialog(qtbot, monkeypatch, tmp_path)
        dialog.set_show_advanced(True)
        dialog.resize(1400, 900)
        dialog.show()
        qtbot.waitExposed(dialog)
        dialog.set_current_tab(_ADVANCED_TAB_INDEX)
        qtbot.wait(10)

        button = dialog.btn_reset_state
        button.setText(" ".join([button.text()] * 12))
        qtbot.wait(10)
        tab_builders.fit_current_tab(dialog)
        qtbot.wait(10)

        assert dialog.width() > 1400
        assert button.width() >= button.sizeHint().width()


class TestColumnHeightFloor:
    """The scroll column's minimum height covers the child's own minimum."""

    def test_minimum_height_covers_a_child_minimum_above_height_for_width(self, qtbot):
        from hsync_desktop.settings.tab_layout import _CenteredColumn

        class _Child(QWidget):
            def sizeHint(self) -> QSize:
                return QSize(200, 100)

            def minimumSizeHint(self) -> QSize:
                return QSize(0, 140)

            def hasHeightForWidth(self) -> bool:
                return True

            def heightForWidth(self, _width: int) -> int:
                return 120

        child = _Child()
        column = _CenteredColumn(child, 640)
        qtbot.addWidget(column)

        assert column.minimumSizeHint().height() >= child.minimumSizeHint().height()


class TestPageNeverSqueezesRows:
    """A page shorter than its content compresses every form row to fit.

    That clipped the wrapped documentation link and the action buttons on the
    p2p "Finding devices" section when a revealed row (here the changed-password
    warning) made the page taller than the height it had.
    """

    @staticmethod
    def _dialog(qtbot, monkeypatch, tmp_path):
        """A ShareEditor on an isolated store (no discovery server yet)."""
        return _fresh_dialog(qtbot, monkeypatch, tmp_path)

    @classmethod
    def _short_p2p_page(cls, qtbot, dialog):
        dialog.show()
        qtbot.waitExposed(dialog)
        qtbot.wait(10)
        dialog.set_current_tab(_CONNECTION_TAB_INDEX)
        qtbot.wait(10)
        # The advanced rows are the ones that fill the page; the Clock group is
        # visible either way here (it is advanced-only once a server is set).
        dialog.set_show_advanced(True)
        qtbot.wait(10)
        # Force a viewport shorter than the content, so the scroll page is the
        # one that must grow (a tall dialog would just fit everything).
        dialog.resize(700, dialog.minimumHeight())
        qtbot.wait(10)
        scroll = dialog._tabs.widget(_CONNECTION_TAB_INDEX).findChild(QScrollArea)
        return scroll.widget()

    def test_revealing_a_row_grows_the_page(self, qtbot, monkeypatch, tmp_path):
        dialog = self._dialog(qtbot, monkeypatch, tmp_path)
        content = self._short_p2p_page(qtbot, dialog)
        before = content.sizeHint().height()

        warning = dialog._lbl_p2p_key_rdv_warning
        warning.setText("The shared password changed.")
        monkeypatch.setattr(dialog, "_rdv_key_mismatch", lambda: True)
        dialog._refresh_rdv_key_warning()
        qtbot.wait(10)

        assert content.sizeHint().height() > before
        assert content.height() >= content.sizeHint().height()

    def test_every_row_keeps_its_natural_height(self, qtbot, monkeypatch, tmp_path):
        dialog = self._dialog(qtbot, monkeypatch, tmp_path)
        self._short_p2p_page(qtbot, dialog)
        dialog.p2p_rendezvous.setText("rdv.example.net")
        qtbot.wait(10)

        pair = dialog.btn_manage_trusted_keys.parent()
        assert pair.height() >= pair.sizeHint().height()
        link = dialog._lbl_help_connection
        assert link.height() >= link.heightForWidth(link.width())

    @pytest.mark.parametrize("scale", [1.5, 2.0])
    def test_a_larger_font_keeps_every_row_s_natural_height(
        self, qtbot, monkeypatch, tmp_path, scale
    ):
        """The page is as tall as its wrapped content needs at its real width.

        A larger font wraps captions the size hint measured on one line, so the
        page's height-for-width exceeds its size hint. The scroll column used the
        hint and squeezed the action rows below (a native Windows font did the
        same at 100%).
        """
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        base = app.font()
        font = QFont(base)
        font.setPointSizeF(base.pointSizeF() * scale)
        app.setFont(font)
        try:
            dialog = self._dialog(qtbot, monkeypatch, tmp_path)
            self._short_p2p_page(qtbot, dialog)
            dialog.p2p_rendezvous.setText("rdv.example.net")
            qtbot.wait(10)

            pair = dialog.btn_manage_trusted_keys.parent()
            assert pair.height() >= pair.sizeHint().height()
        finally:
            app.setFont(base)
