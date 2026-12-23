# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The Shares window: any share edited in place, the active one left untouched."""

from __future__ import annotations

import json
from contextlib import contextmanager

import pytest
from PySide6.QtWidgets import QApplication

from hsync_desktop.i18n import tr
from hsync_desktop.settings.tab_indices import _CONNECTION_TAB_INDEX, _SYNC_TAB_INDEX
from hsync_desktop.shares.dialog import SharesDialog
from hsync_desktop.shares.record_settings import ShareRecordSettings
from hsync_desktop.shares.store import BOOK_KEY

_FLAT_KEYS = ("path/local", "sync/bucket", "sync/continuous", "sync/resync", "p2p/enabled")


@pytest.fixture(autouse=True)
def _no_message_boxes(monkeypatch):
    monkeypatch.setattr("hsync_desktop.main_window.shares.show_warning", lambda *_a, **_k: None)
    monkeypatch.setattr("hsync_desktop.main_window.shares.confirm", lambda *_a, **_k: True)
    monkeypatch.setattr(
        "hsync_desktop.main_window.start.QMessageBox.information", lambda *_a, **_k: None
    )
    monkeypatch.setattr(
        "hsync_desktop.main_window.start.QMessageBox.warning", lambda *_a, **_k: None
    )


@contextmanager
def _running(monkeypatch):
    from hsync_desktop.engine import HsyncEngine

    with monkeypatch.context() as scope:
        scope.setattr(HsyncEngine, "is_running", property(lambda self: True))
        scope.setattr(HsyncEngine, "stop_and_wait", lambda self: None)
        yield


def _configure(window, tmp_path, bucket="team"):
    s = window._share_store._s
    s.setValue("path/local", str(tmp_path / bucket))
    s.setValue("sync/bucket", bucket)
    window._share_store.sync_from_flat()
    window._apply_settings_changes()


def _add_share(window, name, folder):
    return window._share_store.create_from_active(name, str(folder))


def _open(window, share_id=None, page=None) -> SharesDialog:
    window._open_shares(share_id, page)
    QApplication.processEvents()
    return window._shares_dialog


def _flat_snapshot(window) -> tuple[dict, dict]:
    s = window._share_store._s
    flat = {key: s.value(key) for key in _FLAT_KEYS}
    book = json.loads(str(s.value(BOOK_KEY)))
    active = next(r for r in book["shares"] if r["id"] == book["active"])
    return flat, active


class TestEditingAnotherShare:
    def test_it_changes_only_that_record(self, window, tmp_path):
        _configure(window, tmp_path)
        other = _add_share(window, "Photos", tmp_path / "photos")
        before = _flat_snapshot(window)
        dlg = _open(window, other.id)
        editor = dlg.editor
        assert editor is not None and not editor.target.is_active

        editor.continuous.setChecked(not editor.continuous.isChecked())

        assert _flat_snapshot(window) == before
        record = window._share_store.get(other.id)
        assert record.values["sync/continuous"] is editor.continuous.isChecked()

    def test_its_fields_stay_editable_while_the_active_share_syncs(
        self, window, tmp_path, monkeypatch
    ):
        _configure(window, tmp_path)
        other = _add_share(window, "Photos", tmp_path / "photos")
        with _running(monkeypatch):
            dlg = _open(window, other.id)
            editor = dlg.editor
            assert editor.shared_path.isEnabled()
            assert not editor._connection_banner.isVisibleTo(editor)

    def test_the_active_share_follows_the_engine_run_state(self, window, tmp_path, monkeypatch):
        _configure(window, tmp_path)
        dlg = _open(window)
        editor = dlg.editor
        assert editor.target.is_active

        window._engine.running_changed.emit(True)
        assert editor._connection_banner.isVisibleTo(editor)

        window._engine.running_changed.emit(False)
        assert not editor._connection_banner.isVisibleTo(editor)

    def test_a_folder_stays_unique_and_a_share_keeps_its_own(self, window, tmp_path):
        _configure(window, tmp_path)
        other = _add_share(window, "Photos", tmp_path / "photos")
        editor = _open(window, other.id).editor

        assert editor._validate_shared_path() is None  # its own folder
        editor.shared_path.setText(str(tmp_path / "team"))
        assert editor._validate_shared_path() == tr("shares.error.folder_duplicate")

    def test_a_secret_lands_in_that_share_account(self, window, tmp_path):
        _configure(window, tmp_path)
        other = _add_share(window, "Photos", tmp_path / "photos")
        editor = _open(window, other.id).editor

        assert editor.target.secret_account("p2p/key") == f"shares/{other.id}/p2p/key"
        assert isinstance(editor.target.settings, ShareRecordSettings)


class TestSelectionAndSwitch:
    def test_a_selection_change_commits_the_pending_field(self, window, tmp_path):
        _configure(window, tmp_path)
        other = _add_share(window, "Photos", tmp_path / "photos")
        dlg = _open(window, other.id)
        dlg.editor.filter_path.setText("albums")

        dlg.select_share(window._share_store.active_id())

        assert window._share_store.get(other.id).values["sync/filter_path"] == "albums"
        assert dlg.editor.target.share_id == window._share_store.active_id()

    def test_a_header_switch_rebuilds_the_editor_on_the_new_target(self, window, tmp_path):
        _configure(window, tmp_path)
        other = _add_share(window, "Photos", tmp_path / "photos")
        dlg = _open(window, other.id)
        assert not dlg.editor.target.is_active

        window._switch_to_share(other.id)

        assert dlg.editor.target.share_id == other.id
        assert dlg.editor.target.is_active

    def test_a_pending_field_belongs_to_the_share_switched_from(self, window, tmp_path):
        _configure(window, tmp_path)
        first = window._share_store.active_id()
        other = _add_share(window, "Photos", tmp_path / "photos")
        dlg = _open(window)
        dlg.editor.filter_path.setText("documents")

        window._switch_to_share(other.id)

        assert window._share_store.get(first).values["sync/filter_path"] == "documents"
        assert window._share_store.get(other.id).values.get("sync/filter_path", "") != "documents"

    def test_double_click_changes_no_active_share(self, window, tmp_path, qtbot):
        _configure(window, tmp_path)
        active = window._share_store.active_id()
        other = _add_share(window, "Photos", tmp_path / "photos")
        dlg = _open(window, other.id)

        dlg._list.itemDoubleClicked.emit(dlg._list.currentItem())

        assert window._share_store.active_id() == active


class TestListActions:
    def test_new_selects_the_created_share_and_keeps_the_active_one(
        self, window, tmp_path, monkeypatch
    ):
        _configure(window, tmp_path)
        active = window._share_store.active_id()
        dlg = _open(window)
        monkeypatch.setattr(
            dlg, "_ask_name_and_folder", lambda *_a: ("Photos", str(tmp_path / "photos"))
        )

        dlg._on_new()

        created = next(s for s in window._share_store.shares() if s.name == "Photos")
        assert dlg._current_id() == created.id
        assert window._share_store.active_id() == active

    def test_creating_while_the_active_share_syncs_does_not_stop_it(
        self, window, tmp_path, monkeypatch
    ):
        _configure(window, tmp_path)
        stopped: list[bool] = []
        dlg = _open(window)
        monkeypatch.setattr(
            dlg, "_ask_name_and_folder", lambda *_a: ("Photos", str(tmp_path / "photos"))
        )
        with _running(monkeypatch):
            monkeypatch.setattr(
                type(window._engine), "stop_and_wait", lambda self: stopped.append(True)
            )
            dlg._on_new()
        assert stopped == []
        assert any(s.name == "Photos" for s in window._share_store.shares())

    def test_duplicate_selects_the_copy(self, window, tmp_path, monkeypatch):
        _configure(window, tmp_path)
        dlg = _open(window)
        monkeypatch.setattr(
            dlg, "_ask_name_and_folder", lambda *_a: ("Copy", str(tmp_path / "copy"))
        )

        dlg._on_duplicate()

        copy = next(s for s in window._share_store.shares() if s.name == "Copy")
        assert dlg._current_id() == copy.id

    def test_delete_is_disabled_on_the_only_share(self, window, tmp_path):
        _configure(window, tmp_path)
        dlg = _open(window)
        assert not dlg._btn_delete.isEnabled()
        _add_share(window, "Photos", tmp_path / "photos")
        dlg.rebuild_editor()
        assert dlg._btn_delete.isEnabled()

    def test_the_active_row_is_marked(self, window, tmp_path):
        _configure(window, tmp_path)
        _add_share(window, "Photos", tmp_path / "photos")
        dlg = _open(window)
        texts = [dlg._list.item(i).text() for i in range(dlg._list.count())]
        assert texts == ["Photos", "✓ team"]
        assert dlg._header.text() == f"team · {tr('shares.state.active')}"

    def test_the_empty_state_offers_the_wizard(self, window, monkeypatch):
        opened: list[bool] = []
        monkeypatch.setattr(window, "_open_setup_wizard", lambda: opened.append(True))
        dlg = _open(window)

        assert dlg.editor is None
        assert dlg._empty.isVisibleTo(dlg)
        dlg._btn_wizard.click()
        assert opened == [True]

    def test_resetting_another_share_works_while_the_active_one_syncs(
        self, window, tmp_path, monkeypatch
    ):
        import hsync_desktop.main_window.start as start_mod
        from hsync_desktop.engine.cli import ResetStateResult

        _configure(window, tmp_path)
        other = _add_share(window, "Photos", tmp_path / "photos")
        calls: list[str] = []
        monkeypatch.setattr(
            start_mod,
            "reset_sync_state",
            lambda _binary, folder: calls.append(folder) or ResetStateResult(ok=True),
        )
        with _running(monkeypatch):
            window._reset_sync_state(str(tmp_path / "photos"))
            window._reset_sync_state(str(tmp_path / "team"))
        assert calls == [str(tmp_path / "photos")]
        assert other.id


class TestWindowLifecycle:
    def test_it_is_single_instance(self, window, tmp_path):
        _configure(window, tmp_path)
        first = _open(window)
        assert _open(window) is first

    def test_it_opens_on_the_requested_tab(self, window, tmp_path):
        _configure(window, tmp_path)
        dlg = _open(window, page=_CONNECTION_TAB_INDEX)
        assert dlg.editor._tabs.currentIndex() == _CONNECTION_TAB_INDEX
        dlg.set_current_tab(_SYNC_TAB_INDEX)
        assert dlg.editor._tabs.currentIndex() == _SYNC_TAB_INDEX

    def test_it_closes_when_the_window_hides_to_the_tray(self, window, tmp_path):
        _configure(window, tmp_path)
        window.show()
        dlg = _open(window)
        window._toggle_visibility()
        assert not dlg.isVisible()
        assert window._shares_dialog is None

    def test_it_is_refused_during_a_temporary_session(self, window, tmp_path, monkeypatch):
        _configure(window, tmp_path)
        banners: list[str] = []
        monkeypatch.setattr(window, "_show_info_banner", lambda text, **_k: banners.append(text))
        window._temporary_session = object()
        try:
            window._open_shares()
        finally:
            window._temporary_session = None
        assert window._shares_dialog is None
        assert banners == [tr("temporary.locked.settings")]

    def test_show_advanced_writes_the_app_key(self, window, tmp_path, settings):
        _configure(window, tmp_path)
        dlg = _open(window)
        dlg.show_advanced.setChecked(True)
        assert settings.value("ui/show_advanced", False, bool) is True
        assert dlg.editor._tabs.isTabVisible(2)


class TestReviewRegressions:
    def test_a_value_flushed_on_close_reaches_the_main_window(self, window, tmp_path):
        _configure(window, tmp_path)
        dlg = _open(window)
        dlg.editor.filter_path.setText("albums")

        dlg.close()

        # The active record is refreshed from the flat keys by the main window.
        assert window._share_store.active().values["sync/filter_path"] == "albums"

    def test_a_check_that_answers_after_the_close_is_ignored(self, window, tmp_path):
        from PySide6.QtCore import QCoreApplication, QEvent

        _configure(window, tmp_path)
        dlg = _open(window)
        dlg.close()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        dlg._after_creation("")
        dlg._after_creation("any-id")

    def test_a_declined_delete_keeps_the_share_selected(self, window, tmp_path, monkeypatch):
        import types

        _configure(window, tmp_path)
        active = window._share_store.active_id()
        _add_share(window, "Photos", tmp_path / "photos")
        dlg = _open(window)
        accept = object()
        box = types.SimpleNamespace(exec=lambda: 0, clickedButton=lambda: accept)
        checkbox = types.SimpleNamespace(isChecked=lambda: False)
        monkeypatch.setattr(
            "hsync_desktop.shares.dialog.build_destructive_confirm_box",
            lambda *_a, **_k: (box, accept, checkbox),
        )
        # The user refuses to stop the active share's sync.
        monkeypatch.setattr("hsync_desktop.main_window.shares.confirm", lambda *_a, **_k: False)

        with _running(monkeypatch):
            dlg._on_delete()

        assert window._share_store.get(active) is not None
        assert dlg._current_id() == active
        assert dlg.editor is not None and dlg.editor.target.share_id == active


class TestPreferencesDuringATemporarySession:
    def test_a_preference_keeps_the_session_folder_on_screen(self, window, tmp_path):
        from hsync_desktop.temporary_share.model import TemporarySharePlan, TemporaryShareSession

        _configure(window, tmp_path)
        session_folder = str(tmp_path / "session")
        window._local_path = session_folder
        window._temporary_session = TemporaryShareSession(
            session_id="deadbeef",
            plan=TemporarySharePlan(role="host", direction="download-only", password="pw"),
            share_name="hsync_" + "0123456789abcdef" * 2,
            folder=tmp_path / "session",
            state_dir=tmp_path / "state",
            marker_path=tmp_path / "marker.json",
            creator_cid="",
            creator_fingerprint="a" * 64,
            created_at=1.0,
        )
        try:
            window._open_preferences()
            prefs = window._preferences_dialog
            prefs.tooltips_enabled.setChecked(not prefs.tooltips_enabled.isChecked())
        finally:
            window._temporary_session = None

        assert window._local_path == session_folder


class TestWindowSize:
    """A desktop-sized window whose tall tabs scroll instead of growing it."""

    @staticmethod
    def _screen(monkeypatch, width, height):
        from PySide6.QtCore import QSize

        size = QSize(width, height)
        monkeypatch.setattr("hsync_desktop.shares.dialog._available_screen_size", lambda _w: size)
        monkeypatch.setattr(
            "hsync_desktop.settings.tab_builders._available_screen_size", lambda _w: size
        )

    def _settle(self, qtbot, dlg):
        qtbot.waitExposed(dlg)
        qtbot.wait(20)

    def test_the_first_open_is_not_as_tall_as_a_large_screen(
        self, window, tmp_path, qtbot, monkeypatch
    ):
        from hsync_desktop.shares.dialog import _DEFAULT_SIZE

        self._screen(monkeypatch, 2560, 1400)
        _configure(window, tmp_path)
        window._share_store._s.setValue("ui/show_advanced", True)
        dlg = _open(window)
        self._settle(qtbot, dlg)

        assert dlg.height() == _DEFAULT_SIZE[1]

    def test_a_small_screen_caps_the_first_open(self, window, tmp_path, qtbot, monkeypatch):
        from hsync_desktop.shares.dialog import _DEFAULT_SCREEN_FRACTION

        self._screen(monkeypatch, 1024, 700)
        _configure(window, tmp_path)
        dlg = _open(window)

        assert dlg._default_size().height() == int(700 * _DEFAULT_SCREEN_FRACTION)

    def test_switching_tabs_scrolls_instead_of_growing(self, window, tmp_path, qtbot, monkeypatch):
        from PySide6.QtWidgets import QScrollArea

        self._screen(monkeypatch, 2560, 1400)
        _configure(window, tmp_path)
        window._share_store._s.setValue("ui/show_advanced", True)
        dlg = _open(window)
        self._settle(qtbot, dlg)
        height = dlg.height()

        overflow = []
        for index in range(dlg._editor._tabs.count()):
            dlg.set_current_tab(index)
            qtbot.wait(20)
            assert dlg.height() == height
            scroll = dlg._editor._tabs.currentWidget().findChild(QScrollArea)
            overflow.append(scroll.verticalScrollBar().maximum())
        assert max(overflow) > 0  # the advanced pages are taller than the window

    def test_the_window_still_widens_to_the_editor_column(
        self, window, tmp_path, qtbot, monkeypatch
    ):
        from PySide6.QtWidgets import QScrollArea

        self._screen(monkeypatch, 2560, 1400)
        _configure(window, tmp_path)
        dlg = _open(window)
        self._settle(qtbot, dlg)

        scroll = dlg._editor._tabs.currentWidget().findChild(QScrollArea)
        assert scroll.viewport().width() >= scroll.widget().sizeHint().width()

    def test_the_deleted_files_tab_fits_the_first_open(self, window, tmp_path, qtbot, monkeypatch):
        from PySide6.QtWidgets import QScrollArea

        from hsync_desktop.settings.tab_indices import _DELETED_FILES_TAB_INDEX

        self._screen(monkeypatch, 2560, 1400)
        _configure(window, tmp_path)
        dlg = _open(window, page=_DELETED_FILES_TAB_INDEX)
        self._settle(qtbot, dlg)

        scroll = dlg._editor._tabs.currentWidget().findChild(QScrollArea)
        assert dlg._editor._tabs.currentIndex() == _DELETED_FILES_TAB_INDEX
        assert scroll.verticalScrollBar().maximum() == 0


class TestFooter:
    """The window-wide footer stands apart from the editor above it."""

    def test_the_footer_has_room_above_it(self, window, tmp_path, qtbot):
        from hsync_desktop.shares.dialog import _FOOTER_TOP_SPACING

        _configure(window, tmp_path)
        dlg = _open(window)
        qtbot.waitExposed(dlg)
        qtbot.wait(20)

        editor_bottom = dlg._editor.mapTo(dlg, dlg._editor.rect().bottomLeft()).y()
        toggle_top = dlg.show_advanced.mapTo(dlg, dlg.show_advanced.rect().topLeft()).y()
        assert toggle_top - editor_bottom >= _FOOTER_TOP_SPACING
