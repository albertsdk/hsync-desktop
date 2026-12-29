# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Temporary-share dialogs, banner and main-window lock."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from hsync_common.ids import mint_cid
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QLabel, QScrollArea, QStackedWidget

from hsync_desktop.i18n import tr
from hsync_desktop.temporary_share.banner import TemporaryShareBanner
from hsync_desktop.temporary_share.dialog import EndShareDialog, InviteDialog
from hsync_desktop.temporary_share.invite import encode_invite
from hsync_desktop.temporary_share.model import TemporarySharePlan, TemporaryShareSession
from hsync_desktop.temporary_share.session import create_session_in_place
from hsync_desktop.temporary_share.wizard import (
    REACH_ANOTHER,
    REACH_CONFIGURED,
    REACH_LAN,
    CreateTemporaryShareWizard,
    JoinTemporaryShareWizard,
)
from hsync_desktop.widgets.rendezvous_suggestions import RendezvousSuggestions

PASSWORD = "correct horse battery staple"
FINGERPRINT = "a" * 64
CREATOR = mint_cid()


def _session(plan: TemporarySharePlan, tmp_path: Path) -> TemporaryShareSession:
    return TemporaryShareSession(
        session_id="deadbeef",
        plan=plan,
        share_name="hsync_" + "0123456789abcdef" * 2,
        folder=tmp_path / "folder",
        state_dir=tmp_path / "state",
        marker_path=tmp_path / "marker.json",
        creator_cid=CREATOR,
        creator_fingerprint=FINGERPRINT,
        created_at=1.0,
    )


def _known(*endpoints: str) -> RendezvousSuggestions:
    """Known discovery servers without a client to list the trusted ones."""
    return RendezvousSuggestions(endpoints, None)


class TestCreateWizard:
    def test_a_generated_key_produces_a_host_plan(self, qtbot, tmp_path):
        folder = tmp_path / "shared"
        folder.mkdir()
        wizard = CreateTemporaryShareWizard(initial_folder=folder)
        qtbot.addWidget(wizard)
        assert wizard._code.isChecked() is False
        wizard._direction_cards["download-only"].set_selected(True)
        wizard._selection.set_folder(folder)
        plan = wizard.build_plan()
        assert plan is not None
        assert plan.role == "host"
        assert plan.direction == "download-only"
        assert len(plan.password) >= 12
        assert plan.code is None
        assert plan.auto_end_after_sync is True

    @pytest.mark.parametrize("direction", ["download-only", "bidirectional"])
    def test_a_receiving_direction_opens_on_a_folder_that_does_not_exist(
        self, qtbot, tmp_path, direction
    ):
        """A receiving card is served by a folder the session creates, never reused."""
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._direction_cards[direction].set_selected(True)
        folder = wizard._selection.selection()[1]
        assert folder is not None
        assert folder != tmp_path
        assert folder.name.startswith("HSYNC ")
        assert not folder.exists()

    def test_the_sender_card_keeps_the_folder_in_place(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._direction_cards["upload-only"].set_selected(True)
        assert wizard._selection.selection()[1] == tmp_path

    def test_a_browsed_folder_survives_the_direction_cards(self, qtbot, tmp_path):
        chosen = tmp_path / "existing"
        chosen.mkdir()
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._selection.set_folder(chosen)
        wizard._direction_cards["download-only"].set_selected(True)
        assert wizard._selection.selection()[1] == chosen
        wizard._direction_cards["bidirectional"].set_selected(True)
        assert wizard._selection.selection()[1] == chosen

    def test_returning_to_the_sender_card_restores_the_caller_folder(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._direction_cards["upload-only"].set_selected(True)
        wizard._direction_cards["bidirectional"].set_selected(True)
        assert wizard._selection.selection()[1] != tmp_path
        wizard._direction_cards["upload-only"].set_selected(True)
        assert wizard._selection.selection()[1] == tmp_path

    def test_the_reach_step_label_is_complete_at_the_minimum_width(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.resize(wizard.minimumSize())
        wizard.show()
        assert wizard._stepper._labels[3].text() == tr("temporary.wizard.step.reach")

    @pytest.mark.parametrize(
        "wizard_factory", [CreateTemporaryShareWizard, JoinTemporaryShareWizard]
    )
    def test_pages_fit_the_minimum_width(self, qtbot, wizard_factory):
        """No page may be wider than the scroll viewport at the minimum size."""
        wizard = wizard_factory()
        qtbot.addWidget(wizard)
        wizard.resize(wizard.minimumSize())
        wizard.show()
        qtbot.waitExposed(wizard)
        scroll = wizard.findChild(QScrollArea)
        stack = wizard.findChild(QStackedWidget)
        assert scroll is not None and stack is not None
        viewport = scroll.viewport().width()
        assert stack.minimumSizeHint().width() <= viewport
        for index in range(stack.count()):
            wizard._show_page(index)
            assert stack.widget(index).minimumSizeHint().width() <= viewport

    @pytest.mark.parametrize(
        "wizard_factory", [CreateTemporaryShareWizard, JoinTemporaryShareWizard]
    )
    def test_every_step_label_is_shown_whole(self, qtbot, wizard_factory):
        """The stepper shows each step name in full at the minimum width."""
        wizard = wizard_factory()
        qtbot.addWidget(wizard)
        wizard.show()
        qtbot.waitExposed(wizard)
        stepper = wizard._stepper
        elided = [
            label.text()
            for label, full in zip(stepper._labels, stepper._full_texts, strict=False)
            if label.text() != full
        ]
        assert not elided, elided

    def test_the_wizard_has_no_password_controls(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        for attribute in ("_password_edit", "_protect", "_reveal_action", "_regenerate"):
            assert not hasattr(wizard, attribute), attribute

    def test_direction_cards_and_content_step(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.show()
        assert set(wizard._direction_cards) == {"upload-only", "download-only", "bidirectional"}
        wizard._direction_cards["upload-only"].set_selected(True)
        wizard._show_page(1)
        assert not wizard._selection._mode_row.isHidden()
        assert not wizard._content_hint.isHidden()
        assert wizard._selection.folder_label.text() == tr("temporary.select.share_folder")
        wizard._direction_cards["bidirectional"].set_selected(True)
        wizard._show_page(1)
        assert wizard._selection._mode_row.isHidden()
        assert wizard._content_hint.isHidden()
        assert wizard._selection.folder_label.text() == tr("temporary.select.exchange_folder")

    def test_review_includes_auto_end_state(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._auto_end.setChecked(False)
        wizard.on_page_shown(4)
        assert tr("temporary.summary.auto_end_off") in wizard._review.text()
        wizard._auto_end.setChecked(True)
        wizard.on_page_shown(4)
        assert tr("temporary.summary.auto_end_on") in wizard._review.text()

    def test_review_omits_the_files_snapshot_explanation(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._direction_cards["upload-only"].set_selected(True)
        wizard._selection.files_radio.setChecked(True)
        source = tmp_path / "a.txt"
        source.write_text("a")
        wizard._selection._sources = (source,)
        wizard._on_next()  # page 0 -> 1
        wizard.on_page_shown(4)

        # Direction, code, auto-end, reach: no file-copy paragraph.
        assert len(wizard._review.text().split("\n\n")) == 4

    def test_the_review_omits_the_free_space(self, qtbot, tmp_path, monkeypatch):
        """The start gate checks space where it matters; the review stays short."""

        def _denied(_path):
            raise AssertionError("the review must not measure free space")

        monkeypatch.setattr("hsync_desktop.temporary_share.wizard.shutil.disk_usage", _denied)
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.on_page_shown(4)
        assert tr("temporary.summary.reach_lan") in wizard._review.text()

    def test_download_only_warns_when_the_target_already_has_content(self, qtbot, tmp_path):
        target = tmp_path / "target"
        target.mkdir()
        (target / "existing.txt").write_text("x")
        wizard = CreateTemporaryShareWizard()
        qtbot.addWidget(wizard)
        wizard._direction_cards["download-only"].set_selected(True)
        wizard._selection.set_folder(target)
        assert not wizard._receive_warning.isHidden()
        assert wizard._exchange_warning.isHidden()
        empty = tmp_path / "empty"
        empty.mkdir()
        wizard._selection.set_folder(empty)
        assert wizard._receive_warning.isHidden()


class TestOptionalCode:
    def test_code_is_off_by_default(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        assert wizard._code.isChecked() is False
        plan = wizard.build_plan()
        assert plan is not None and plan.code is None

    def test_code_is_generated_when_enabled(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._code.setChecked(True)
        plan = wizard.build_plan()
        assert plan is not None and plan.code and len(plan.code) == 5


class TestJoinWizard:
    def _host(self, tmp_path, direction="upload-only"):
        return _session(
            TemporarySharePlan(role="host", direction=direction, password=PASSWORD, code="12345"),
            tmp_path,
        )

    @pytest.mark.parametrize(
        "host_direction,target",
        [
            ("bidirectional", "fresh"),
            # The creator sends, so the participant receives: fresh folder.
            ("upload-only", "fresh"),
            # The creator receives, so the participant sends the folder it was
            # opened with, exactly like the create flow's sender card.
            ("download-only", "in_place"),
        ],
    )
    def test_the_participant_target_follows_the_shared_policy(
        self, qtbot, tmp_path, host_direction, target
    ):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path, host_direction)))
        wizard._show_page(1)
        folder = wizard._join_selection.selection()[1]
        if target == "fresh":
            assert folder is not None
            assert folder != tmp_path
            assert folder.name.startswith("HSYNC ")
            assert not folder.exists()
        else:
            assert folder == tmp_path

    def test_a_new_invite_direction_resets_the_target(self, qtbot, tmp_path):
        """A different invite is a different session: its fresh folder wins."""
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path)))
        wizard._show_page(1)
        replaced = tmp_path / "existing"
        replaced.mkdir()
        wizard._join_selection.set_folder(replaced)

        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path, "bidirectional")))
        wizard._show_page(0)
        wizard._show_page(1)

        folder = wizard._join_selection.selection()[1]
        assert folder is not None
        assert folder != replaced
        assert folder.name.startswith("HSYNC ")

    def test_a_valid_invite_reaches_content_and_review(self, qtbot, tmp_path):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path)))
        assert wizard.validate_page(0) is None
        wizard._show_page(1)
        folder = tmp_path / "received"
        folder.mkdir()
        wizard._join_selection.set_folder(folder)
        plan = wizard.build_plan()
        assert plan is not None
        assert plan.role == "joiner"
        assert plan.creator_cid == CREATOR
        assert plan.creator_fingerprint == FINGERPRINT
        assert plan.receive_folder == folder

    def test_invalid_text_shows_the_generic_error(self, qtbot):
        wizard = JoinTemporaryShareWizard()
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText("nope")
        assert wizard.validate_page(0) == tr("temporary.join.error.generic")

    def test_review_omits_the_files_snapshot_explanation(self, qtbot, tmp_path):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        # A download-only host makes the joiner an upload-only sender.
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path, "download-only")))
        wizard.validate_page(0)
        wizard._show_page(1)
        wizard._join_selection.files_radio.setChecked(True)
        source = tmp_path / "a.txt"
        source.write_text("a")
        wizard._join_selection._sources = (source,)
        wizard._show_page(2)

        # Direction, code, auto-end: no file-copy paragraph.
        assert len(wizard._join_review.text().split("\n\n")) == 3

    def test_invite_preview_hides_the_safety_code(self, qtbot, tmp_path):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path, "upload-only")))

        preview = wizard._invite_preview.text()

        assert "12345" not in preview
        assert preview == (
            tr("temporary.summary.direction").replace(
                "{direction}", tr("temporary.direction.receive_only")
            )
            + "\n\n"
            + tr("temporary.summary.reach_lan")
        )

    def test_review_hides_the_safety_code_value(self, qtbot, tmp_path):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path, "upload-only")))
        wizard.validate_page(0)
        wizard._show_page(1)
        wizard._show_page(2)

        text = wizard._join_review.text()
        assert "12345" not in text
        assert tr("temporary.summary.code_on") in text

    def test_the_content_page_has_no_join_as_hint(self, qtbot, tmp_path):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        assert not hasattr(wizard, "_join_hint")

    def test_receive_caption_ends_with_a_colon(self, qtbot, tmp_path):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path, "upload-only")))
        wizard.validate_page(0)
        wizard._show_page(1)

        label = wizard._join_selection.folder_label.text()
        assert label == tr("temporary.select.receive_folder")
        assert label.rstrip().endswith((":", "："))

    def test_join_sender_can_select_files(self, qtbot, tmp_path):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path, "download-only")))
        assert wizard.validate_page(0) is None
        wizard._show_page(1)
        assert not wizard._join_selection.files_radio.isHidden()
        wizard._join_selection.files_radio.setChecked(True)
        source = tmp_path / "send.txt"
        source.write_text("send")
        wizard._join_selection._sources = (source,)
        plan = wizard.build_plan()
        assert plan is not None and plan.selection_mode == "files"

    def test_download_only_participant_warns_when_target_has_content(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD), tmp_path
        )
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(host))
        wizard.validate_page(0)
        wizard._show_page(1)
        target = tmp_path / "incoming"
        target.mkdir()
        (target / "old.txt").write_text("x")
        wizard._join_selection.set_folder(target)
        assert not wizard._join_receive_warning.isHidden()
        assert wizard._join_exchange_warning.isHidden()
        empty = tmp_path / "fresh"
        empty.mkdir()
        wizard._join_selection.set_folder(empty)
        assert wizard._join_receive_warning.isHidden()

    def test_join_review_has_no_auto_end_and_names_the_reach(self, qtbot, tmp_path):
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        assert not hasattr(wizard, "_join_auto_end")
        wizard._invite_text.setPlainText(encode_invite(self._host(tmp_path, "upload-only")))
        wizard.validate_page(0)
        wizard._show_page(1)
        wizard._show_page(2)
        text = wizard._join_review.text()
        assert tr("temporary.summary.auto_end_on") not in text
        assert tr("temporary.summary.auto_end_off") not in text
        assert tr("temporary.summary.reach_lan") in text
        plan = wizard.build_plan()
        assert plan is not None and plan.auto_end_after_sync is False

    def test_invite_preview_reports_a_rendezvous(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(
                role="host",
                direction="upload-only",
                password=PASSWORD,
                endpoints=("rdv.example.net",),
            ),
            tmp_path,
        )
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(host))
        assert (
            tr("temporary.summary.reach_invite").replace("{endpoints}", "rdv.example.net")
            in wizard._invite_preview.text()
        )


class TestInviteDialog:
    def test_shows_the_copyable_invite(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(
                role="host", direction="bidirectional", password=PASSWORD, code="12345"
            ),
            tmp_path,
        )
        text = encode_invite(host)
        dialog = InviteDialog(text, "12345")
        qtbot.addWidget(dialog)
        assert dialog.invite_text() == text

    def test_hides_the_qr_code_for_now(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        dialog = InviteDialog(encode_invite(host), None)
        qtbot.addWidget(dialog)
        labels = dialog.findChildren(QLabel)
        assert all(label.pixmap().isNull() for label in labels)
        assert any(label.text() == tr("temporary.invite.intro") for label in labels)

    def test_copy_confirms_and_restores_the_button(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        text = encode_invite(host)
        dialog = InviteDialog(text, None)
        qtbot.addWidget(dialog)
        dialog._copy()
        assert QGuiApplication.clipboard().text() == text
        assert dialog._copy_button.text() == tr("temporary.invite.copied")
        dialog._reset_copy_feedback()
        assert dialog._copy_button.text() == tr("temporary.invite.copy")


class TestBanner:
    def test_renders_the_session_facts(self, qtbot):
        banner = TemporaryShareBanner()
        qtbot.addWidget(banner)
        banner.set_state(
            direction_key="temporary.direction.send_only",
            participants=2,
            remaining="59:00",
            is_host=True,
        )
        assert banner._title.text()
        assert "2" in banner._detail.text()
        assert not banner._invite_btn.isHidden()

    def test_banner_counts_connected_devices_not_known_members(self, window, tmp_path):
        """The banner matches the roster numerator (2/3), not the known total."""
        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        try:
            window._on_temporary_peers(2, 3)
            assert "2" in window._temporary_banner._detail.text()
        finally:
            window._temporary_session = None


class TestTemporaryPathNormalization:
    """Status paths are relative to the session folder, not the saved share."""

    def test_activation_points_the_local_path_at_the_session_folder(
        self, window, tmp_path, monkeypatch
    ):
        previous = tmp_path / "previous"
        previous.mkdir()
        session_folder = tmp_path / "session"
        session_folder.mkdir()
        (session_folder / "docs").mkdir()
        window._local_path = str(previous)
        session = TemporaryShareSession(
            session_id="session-id",
            plan=TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD),
            share_name="share",
            folder=session_folder,
            state_dir=tmp_path / "state",
            marker_path=tmp_path / "marker.json",
            creator_cid="creator",
            creator_fingerprint="fingerprint",
            created_at=0.0,
        )
        monkeypatch.setattr(window, "_apply_temporary_file_policy", lambda _session: None)
        monkeypatch.setattr(window, "_prepare_engine_run", lambda *_a, **_k: None)
        monkeypatch.setattr(window, "_apply_temporary_header", lambda: None)
        monkeypatch.setattr(window, "_start_engine", lambda *_a, **_k: True)
        monkeypatch.setattr(window, "_enter_running_ui", lambda: None)
        monkeypatch.setattr(window, "_render_temporary_banner", lambda: None)
        monkeypatch.setattr(window, "_append_desktop_log", lambda *_a, **_k: None)
        monkeypatch.setattr(window, "_update_menu_state", lambda: None)

        try:
            window._activate_temporary_session(session)

            assert window._local_path == str(session_folder)
            assert window._rel_path(str(session_folder / "docs" / "a.txt")) == "docs/a.txt"
        finally:
            window._temporary_session = None
            window._temporary_state = "idle"
            window._temporary_banner.hide()

    def test_rel_path_normalizes_windows_separators(self, window):
        window._local_path = r"C:\Users\me\Shared"

        assert window._rel_path(r"C:\Users\me\Shared\docs\a.txt") == "docs/a.txt"

    def test_restore_puts_the_previous_path_back(self, window, tmp_path, monkeypatch):
        previous = tmp_path / "previous"
        previous.mkdir()
        session_folder = tmp_path / "session"
        session_folder.mkdir()
        window._local_path = str(session_folder)
        window._temporary_previous_path = str(previous)
        monkeypatch.setattr(window._file_panel, "load_local_files", lambda *_a, **_k: None)

        window._restore_temporary_path()

        assert window._local_path == str(previous)


class TestTemporaryHeader:
    def test_an_open_log_panel_stays_open_during_the_share(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD), tmp_path
        )
        window._temporary_session = session
        menu_visible = window.menuBar().isVisible()
        window._log_pane.show()
        try:
            window._apply_temporary_header()

            assert not window._log_pane.isHidden()
        finally:
            window._temporary_session = None
            window._log_pane.hide()
            window.menuBar().setVisible(menu_visible)


class TestMainWindowLock:
    def test_the_trash_dialog_comes_back_when_the_session_ends(self, window, tmp_path):
        """Sync → Trash… is disabled for the session and derived again after it."""
        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._local_path = str(tmp_path)
        window._temporary_session = session
        window._update_menu_state()
        try:
            assert not window._act_trash.isEnabled()
        finally:
            window._temporary_session = None
        window._update_menu_state()
        assert window._act_trash.isEnabled()

    def test_the_temporary_menu_has_no_end_action(self, window, monkeypatch):
        # The menu bar is hidden for the whole session, so an End entry there
        # could never be used; the banner's End button is the control.
        assert hasattr(window, "_act_temporary_create")
        assert not hasattr(window, "_act_temporary_end")
        monkeypatch.setattr(window, "_temporary_capability_problem", lambda: None)
        window._refresh_temporary_capability()
        assert window._act_temporary_create.isEnabled()

    def test_an_older_client_disables_the_entry_points(self, window, monkeypatch):
        monkeypatch.setattr(
            window, "_temporary_capability_problem", lambda: "missing --temporary-host"
        )
        window._refresh_temporary_capability()
        assert not window._act_temporary_create.isEnabled()
        assert "missing" in window._act_temporary_create.toolTip()

    def test_an_active_session_locks_the_run_controls(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="download-only", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._temporary_state = "running"
        window._apply_temporary_lock()
        assert not window._btn_start.isEnabled()
        assert window._btn_stop.isEnabled()
        assert not window._act_preview_changes.isEnabled()
        assert not window._act_shares.isEnabled()
        # Nothing in the preferences affects the session.
        assert window._act_preferences.isEnabled()
        window._temporary_session = None

    def test_end_flow_keeps_files_and_unlocks(self, window, tmp_path):
        home = tmp_path / "home"
        home.mkdir()
        user_folder = home / "Shared"
        user_folder.mkdir()
        session = create_session_in_place(
            TemporarySharePlan(role="host", direction="download-only", password=PASSWORD),
            user_folder,
            creator_cid=CREATOR,
            creator_fingerprint=FINGERPRINT,
            home=home,
            cache_root=tmp_path / "cache",
        )
        window._temporary_session = session
        window._apply_temporary_lock()
        with (
            patch("hsync_desktop.main_window.temporary_share.cleanup_session") as cleanup,
            patch("hsync_desktop.main_window.temporary_share.EndShareDialog") as dialog_cls,
        ):
            dialog_cls.return_value.exec.return_value = QDialog.DialogCode.Accepted
            dialog_cls.return_value.choice = "keep"
            window._on_temporary_end()
        cleanup.assert_called_once()
        assert "keep_folder" not in cleanup.call_args.kwargs
        assert window._temporary_session is None
        assert window._btn_start.isEnabled() or not window._local_path
        # The run controls come back as one slot: Start, with Stop hidden.
        assert not window._btn_start.isHidden()
        assert window._btn_stop.isHidden()


class TestCreatorPinning:
    def _joiner(self, tmp_path):
        return _session(
            TemporarySharePlan(
                role="joiner",
                direction="download-only",
                password=PASSWORD,
                share_name="hsync_" + "0123456789abcdef" * 2,
            ),
            tmp_path,
        )

    def test_pins_the_invite_fingerprint_in_the_session_state(self, window, tmp_path):
        from unittest.mock import patch

        session = self._joiner(tmp_path)
        with patch("subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "Pinned"
            run.return_value.stderr = ""
            assert window._pin_temporary_creator(session) is True
        args = run.call_args.args[0]
        assert args[1:4] == ["trust", "peer", "add"]
        assert args[args.index("--bucket") + 1] == session.share_name
        assert args[-2:] == [CREATOR, FINGERPRINT]
        assert run.call_args.kwargs["env"]["HSYNC_STATE_DIR"] == str(session.state_dir)

    def test_a_failed_pin_aborts_the_start(self, window, tmp_path):
        from unittest.mock import patch

        session = self._joiner(tmp_path)
        with patch("subprocess.run") as run:
            run.return_value.returncode = 1
            run.return_value.stdout = ""
            run.return_value.stderr = "bad fingerprint"
            assert window._pin_temporary_creator(session) is False


class TestClientExitedState:
    def test_an_unexpected_exit_enters_client_exited_and_enables_restart(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="download-only", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._temporary_state = "running"
        window._temporary_ready = True
        window._on_temporary_process_finished(1, "crash")
        window._classify_temporary_exit()
        assert window._temporary_state == "client_exited"
        window._apply_temporary_lock()
        assert window._btn_start.isEnabled()
        assert window._btn_stop.isEnabled()
        window._temporary_session = None

    def test_start_restarts_the_same_session(self, window, tmp_path, monkeypatch):
        session = _session(
            TemporarySharePlan(role="host", direction="download-only", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._temporary_state = "client_exited"
        calls = []
        monkeypatch.setattr(window, "_restart_temporary_session", lambda: calls.append(True))
        assert window._temporary_start_blocked() is True
        assert calls == [True]
        window._temporary_session = None


class TestCompletionEvidence:
    def _prepare(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._temporary_state = "running"
        window._temporary_ready = True
        window._temporary_pass_complete = True
        window._link_down = False
        window._self_cid = "self"
        window._group_devices = {
            "self": {"connection": "connected"},
            "peer": {"connection": "connected", "inventory": "published"},
        }
        window._device_stats = {"peer": {}}
        window._share_total_bytes = 10
        window._serving_sync_state = lambda: ("in_sync", 0, 0, 0)
        window._group_roster = None
        window._temporary_last_counters = {"failed": 0, "downloaded": 1}
        window._temporary_prompted_cids.clear()

    def test_verified_convergence_prompts_once_for_a_new_cid(self, window, tmp_path, monkeypatch):
        from PySide6.QtWidgets import QMessageBox

        self._prepare(window, tmp_path)
        prompts = []
        monkeypatch.setattr(window, "_prompt_temporary_converged", lambda: prompts.append("prompt"))
        monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
        window._maybe_prompt_temporary_completion()
        assert prompts == ["prompt"]
        assert window._temporary_prompted_cids == {"peer"}
        window._maybe_prompt_temporary_completion()
        assert prompts == ["prompt"]
        window._temporary_session = None

    def test_a_rename_alone_counts_as_content(self, window, tmp_path, monkeypatch):
        """The same applied-action definition as a scoped run: renames move content too."""
        self._prepare(window, tmp_path)
        window._share_total_bytes = 0
        window._temporary_last_counters = {"failed": 0, "renamed": 1}
        prompts = []
        monkeypatch.setattr(window, "_prompt_temporary_converged", lambda: prompts.append("prompt"))
        window._maybe_prompt_temporary_completion()
        assert prompts == ["prompt"]
        window._temporary_session = None

    def test_an_unconverged_remote_device_does_not_prompt(self, window, tmp_path, monkeypatch):
        self._prepare(window, tmp_path)
        window._group_devices["late"] = {"connection": "connected", "inventory": "published"}
        prompts = []
        monkeypatch.setattr(window, "_prompt_temporary_converged", lambda: prompts.append("prompt"))
        window._maybe_prompt_temporary_completion()
        assert prompts == []
        window._temporary_session = None

    def test_empty_or_unknown_evidence_does_not_prompt(self, window, tmp_path, monkeypatch):
        self._prepare(window, tmp_path)
        prompts = []
        monkeypatch.setattr(window, "_prompt_temporary_converged", lambda: prompts.append("prompt"))
        window._temporary_pass_complete = False
        window._maybe_prompt_temporary_completion()
        window._temporary_pass_complete = True
        window._share_total_bytes = 0
        window._temporary_last_counters = {"failed": 0}
        window._maybe_prompt_temporary_completion()
        window._temporary_last_counters = {"failed": 0, "downloaded": 1}
        window._serving_sync_state = lambda: ("pending", 1, 0, 0)
        window._maybe_prompt_temporary_completion()
        assert prompts == []
        window._temporary_session = None


class TestReceivingRoleDrops:
    def test_a_receiving_role_forbids_drops_and_mutations(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(
                role="joiner",
                direction="upload-only",
                password=PASSWORD,
                share_name="hsync_" + "0123456789abcdef" * 2,
            ),
            tmp_path,
        )
        # Joiner in a send-only share is download-only (a receiving role).
        assert session.engine_direction == "download-only"
        window._apply_temporary_file_policy(session)
        assert window._file_panel._temporary_drops_forbidden is True
        assert not window._file_panel._table._mutations_enabled
        window._temporary_session = None

    def test_a_sending_role_keeps_copy_drops(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD),
            tmp_path,
        )
        window._apply_temporary_file_policy(session)
        assert window._file_panel._temporary_drops_forbidden is False
        assert not window._file_panel._table._mutations_enabled
        window._temporary_session = None


def _capability_stub(tmp_path, name: str, p2p_options: tuple[str, ...], events_schema: int) -> str:
    """A POSIX stub binary printing a complete, valid capabilities document."""
    document = {
        "schema_version": 1,
        "app_version": "9.9.9",
        "protocol_version": {"rest": "api/1", "ws": "ws/1", "p2p": "p2p/3", "rdv": "rdv/1"},
        "events_schema_version": events_schema,
        "capabilities": [],
        "subcommands": [],
        "cli_options": {"p2p": list(p2p_options)},
    }
    script = tmp_path / f"{name}-client"
    script.write_text(f"#!/usr/bin/env python3\nprint({json.dumps(json.dumps(document))})\n")
    script.chmod(0o755)
    return str(script)


class TestCapabilityProbe:
    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX shebang stub; Windows cannot exec it without an interpreter",
    )
    def test_probe_requires_every_option_and_the_event_schema(self, tmp_path):
        from hsync_desktop.temporary_share.capabilities import probe_temporary_capabilities

        full = (
            "--temporary-host",
            "--temporary-creator-cid",
            "--never-master",
            "--no-delta",
            "--no-serve-peer-blocks",
            "--no-fetch-from-peers",
            "--p2p-passphrase-fd",
            "--events-json-fd",
            "--sync-direction",
            "--device-name",
            "--deletion-policy",
            "--allow-deletions",
        )
        # The unauthenticated flags are no longer required: temporary shares
        # always run with a session key.
        assert probe_temporary_capabilities(_capability_stub(tmp_path, "cap", full, 4)).supported

        too_old = probe_temporary_capabilities(
            _capability_stub(tmp_path, "old", ("--temporary-host",), 3)
        )
        assert too_old.supported is False
        assert too_old.reason == "missing_option"
        assert too_old.app_version == "9.9.9"

        old_schema = probe_temporary_capabilities(_capability_stub(tmp_path, "schema", full, 3))
        assert (old_schema.supported, old_schema.reason) == (False, "events_contract")

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX shebang stub; Windows cannot exec it without an interpreter",
    )
    def test_an_unreadable_document_is_a_probe_failure(self, tmp_path):
        from hsync_desktop.temporary_share.capabilities import probe_temporary_capabilities

        script = tmp_path / "garbage-client"
        script.write_text("#!/bin/sh\necho not-json\n")
        script.chmod(0o755)
        result = probe_temporary_capabilities(str(script))
        assert (result.supported, result.reason) == (False, "probe_failed")

    def test_a_missing_binary_is_never_permissive(self):
        from hsync_desktop.temporary_share.capabilities import probe_temporary_capabilities

        assert probe_temporary_capabilities("/does/not/exist").supported is False


class TestWizardEntry:
    def test_the_temporary_card_is_disabled_with_a_reason(self, qtbot):
        from hsync_desktop.wizard.dialog import SetupWizard

        wizard = SetupWizard(temporary_enabled=False, temporary_reason="old client")
        qtbot.addWidget(wizard)
        assert not wizard.mode_page._temporary.isEnabled()
        assert "old client" in wizard.mode_page._temporary.toolTip()

    def test_the_card_closes_the_wizard_without_saving(self, qtbot):
        from hsync_desktop.wizard.dialog import SetupWizard

        wizard = SetupWizard(temporary_enabled=True)
        qtbot.addWidget(wizard)
        wizard.mode_page.temporary_requested.emit()
        assert wizard.temporary_requested is True
        assert wizard.result() == QDialog.DialogCode.Rejected


class TestQuitGuard:
    def _session(self, tmp_path):
        return _session(
            TemporarySharePlan(role="host", direction="download-only", password=PASSWORD),
            tmp_path,
        )

    def test_cancel_keeps_the_session(self, window, tmp_path, monkeypatch):
        from PySide6.QtWidgets import QDialog

        window._temporary_session = self._session(tmp_path)
        window._temporary_state = "running"
        monkeypatch.setattr(
            "hsync_desktop.main_window.temporary_share.EndShareDialog.exec",
            lambda self: QDialog.DialogCode.Rejected,
        )
        assert window._temporary_prepare_quit() is False
        assert window._temporary_session is not None
        window._temporary_session = None

    def test_keep_stops_without_deleting(self, window, tmp_path, monkeypatch):
        from PySide6.QtWidgets import QDialog

        window._temporary_session = self._session(tmp_path)
        window._temporary_state = "running"
        monkeypatch.setattr(window, "_stop_temporary_engine", lambda **_k: None)
        monkeypatch.setattr(
            "hsync_desktop.main_window.temporary_share.EndShareDialog.exec",
            lambda self: QDialog.DialogCode.Accepted,
        )
        monkeypatch.setattr(
            "hsync_desktop.main_window.temporary_share.EndShareDialog.__init__",
            lambda self, *a, **k: _fake_end_init(self, "keep"),
        )
        calls = []
        monkeypatch.setattr(
            "hsync_desktop.main_window.temporary_share.cleanup_session",
            lambda *a, **k: calls.append(k),
        )
        assert window._temporary_prepare_quit() is True
        assert calls == [{}]
        assert window._temporary_session is None


class TestStopRunningSyncPrompt:
    def _running(self, window, monkeypatch, *, answer):
        """Drive the engine state and answer the (single) confirmation box."""
        from PySide6.QtWidgets import QMessageBox

        calls = {"exec": 0, "stop": 0, "box": None}

        def _exec(box):
            calls["exec"] += 1
            calls["box"] = box
            calls["text"] = box.text()
            return answer

        monkeypatch.setattr(window, "_reset_ui_stopped", lambda: None)
        monkeypatch.setattr(QMessageBox, "exec", _exec)
        monkeypatch.setattr(
            type(window._engine), "stop_and_wait", lambda self: calls.__setitem__("stop", 1)
        )
        monkeypatch.setattr(type(window._engine), "is_running", property(lambda self: True))
        return calls

    def test_an_idle_engine_never_prompts(self, window, monkeypatch):
        from PySide6.QtWidgets import QMessageBox

        fired = []
        monkeypatch.setattr(QMessageBox, "exec", lambda box: fired.append(box))
        monkeypatch.setattr(type(window._engine), "is_running", property(lambda self: False))
        assert window._confirm_stop_running_sync() is True
        assert fired == []

    def test_a_running_engine_prompts_with_app_icons_and_stops(self, window, monkeypatch, qtbot):
        from PySide6.QtWidgets import QApplication, QMessageBox

        from hsync_desktop.themes import apply_theme

        app = QApplication.instance()
        apply_theme(app)
        qtbot.addWidget(window)
        calls = self._running(window, monkeypatch, answer=QMessageBox.StandardButton.Yes)
        assert window._confirm_stop_running_sync() is True
        assert calls["exec"] == 1
        assert calls["text"] == tr("temporary.create.stop_current")
        assert calls["stop"] == 1
        assert not calls["box"].button(QMessageBox.StandardButton.Yes).icon().isNull()
        assert not calls["box"].button(QMessageBox.StandardButton.No).icon().isNull()

    def test_declining_keeps_the_running_sync(self, window, monkeypatch):
        from PySide6.QtWidgets import QMessageBox

        calls = self._running(window, monkeypatch, answer=QMessageBox.StandardButton.No)
        assert window._confirm_stop_running_sync() is False
        assert calls["stop"] == 0


class TestReachStep:
    def test_lan_is_the_default(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        assert wizard._reach == REACH_LAN
        assert wizard._steps == 5
        assert wizard.build_plan().endpoints == ()

    def test_every_reach_card_has_an_icon(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(
            initial_folder=tmp_path, known_rendezvous=_known("rdv.example.net")
        )
        qtbot.addWidget(wizard)
        assert set(wizard._reach_cards) == {REACH_LAN, REACH_CONFIGURED, REACH_ANOTHER}
        for card in wizard._reach_cards.values():
            assert not card._icon.pixmap().isNull()

    def test_configured_card_requires_a_known_server(self, qtbot, tmp_path):
        without = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(without)
        assert without._reach_cards[REACH_CONFIGURED].isHidden()

        with_server = CreateTemporaryShareWizard(
            initial_folder=tmp_path, known_rendezvous=_known("rdv.example.net")
        )
        qtbot.addWidget(with_server)
        assert not with_server._reach_cards[REACH_CONFIGURED].isHidden()
        with_server._reach_cards[REACH_CONFIGURED].set_selected(True)
        assert with_server.build_plan().endpoints == ("rdv.example.net",)

    def test_trusted_servers_join_the_saved_card_when_listed(self, qtbot, tmp_path):
        """The trusted servers arrive after the wizard opened: the card appears then."""
        known = _known()
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path, known_rendezvous=known)
        qtbot.addWidget(wizard)
        assert wizard._reach_cards[REACH_CONFIGURED].isHidden()

        known._on_trusted([{"host": "rdv", "port": 443}])

        assert not wizard._reach_cards[REACH_CONFIGURED].isHidden()
        wizard._reach_cards[REACH_CONFIGURED].set_selected(True)
        assert wizard.build_plan().endpoints == ("rdv:443",)

    def test_a_later_list_keeps_the_chosen_server(self, qtbot, tmp_path):
        known = _known("a.example.net", "b.example.net")
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path, known_rendezvous=known)
        qtbot.addWidget(wizard)
        wizard._reach_saved.setCurrentText("b.example.net")

        known._on_trusted([{"host": "rdv", "port": 443}])

        assert wizard._reach_saved.count() == 3
        assert wizard._reach_saved.currentText() == "b.example.net"

    def test_another_requires_a_valid_endpoint(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._reach_cards[REACH_ANOTHER].set_selected(True)
        assert not wizard._reach_endpoints.isHidden()

        assert wizard.validate_page(3) is not None
        wizard._reach_endpoints.setText("not a host")
        assert wizard.validate_page(3) is not None
        wizard._reach_endpoints.setText("rdv.example.net,rdv2.example.net:8443")
        assert wizard.validate_page(3) is None
        assert wizard.build_plan().endpoints == ("rdv.example.net", "rdv2.example.net:8443")

    def test_the_review_shows_the_reach(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.on_page_shown(4)
        assert tr("temporary.summary.reach_lan") in wizard._review.text()

    def test_nothing_is_persisted_between_wizards(self, qtbot, tmp_path):
        first = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(first)
        first._reach_cards[REACH_ANOTHER].set_selected(True)
        first._reach_endpoints.setText("rdv.example.net")

        second = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(second)
        assert second._reach == REACH_LAN
        assert second._reach_endpoints.text() == ""


class TestStartGate:
    """Preflight and confirmation run inside the wizard, so a refusal keeps it open."""

    def _plan(self, tmp_path):
        folder = tmp_path / "shared"
        folder.mkdir()
        return TemporarySharePlan(
            role="host",
            direction="bidirectional",
            password=PASSWORD,
            selection_mode="folder",
            receive_folder=folder,
        )

    def _create(self, qtbot, tmp_path, **kwargs):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path, **kwargs)
        qtbot.addWidget(wizard)
        wizard._show_page(4)
        return wizard

    def test_a_preflight_problem_keeps_the_review_page(self, qtbot, tmp_path):
        wizard = self._create(qtbot, tmp_path, preflight_start=lambda plan: "blocked here")
        wizard._on_next()
        assert wizard._index == 4
        assert not wizard._error.isHidden()
        assert wizard.result_plan() is None

    def test_a_declined_confirmation_keeps_the_review_page(self, qtbot, tmp_path):
        wizard = self._create(qtbot, tmp_path, confirm_start=lambda: False)
        wizard._on_next()
        assert wizard._index == 4
        assert wizard.result_plan() is None
        assert wizard.result() != QDialog.DialogCode.Accepted

    def test_an_accepted_confirmation_finishes(self, qtbot, tmp_path):
        wizard = self._create(qtbot, tmp_path, confirm_start=lambda: True)
        wizard._on_next()
        assert wizard.result_plan() is not None
        assert wizard.result() == QDialog.DialogCode.Accepted

    def test_the_safety_code_is_checked_before_the_stop_confirmation(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD), tmp_path
        )
        confirmed = []
        wizard = JoinTemporaryShareWizard(
            initial_folder=tmp_path,
            confirm_start=lambda: confirmed.append(True) or True,
        )
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(host))
        wizard.validate_page(0)
        wizard._show_page(1)
        wizard._show_page(2)
        wizard._verify_start_code = lambda plan: False

        wizard._on_next()

        assert confirmed == []
        assert wizard._index == 2
        assert wizard.result_plan() is None

    def test_a_verified_code_reaches_the_stop_confirmation(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD), tmp_path
        )
        confirmed = []
        wizard = JoinTemporaryShareWizard(
            initial_folder=tmp_path,
            confirm_start=lambda: confirmed.append(True) or True,
        )
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(host))
        wizard.validate_page(0)
        wizard._show_page(1)
        wizard._show_page(2)
        wizard._verify_start_code = lambda plan: True

        wizard._on_next()

        assert confirmed == [True]
        assert wizard.result_plan() is not None
        assert wizard.result() == QDialog.DialogCode.Accepted

    def test_an_invite_without_a_code_skips_the_prompt(self, qtbot, tmp_path):
        plan = TemporarySharePlan(
            role="joiner", direction="upload-only", password=PASSWORD, code=None
        )
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)

        assert wizard._verify_start_code(plan) is True

    def test_the_join_gate_keeps_the_join_review(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD), tmp_path
        )
        wizard = JoinTemporaryShareWizard(
            initial_folder=tmp_path,
            persistent_folder_probe=None,
            confirm_start=lambda: False,
        )
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(host))
        wizard.validate_page(0)
        wizard._show_page(1)
        wizard._join_selection.set_folder(tmp_path)
        wizard._show_page(2)
        wizard._on_next()
        assert wizard._index == 2
        assert wizard.result_plan() is None


class TestSavedFolderWarning:
    def test_create_warns_on_entry_for_an_overlapping_folder(self, qtbot, tmp_path):
        probe = lambda path: path == tmp_path.resolve()  # noqa: E731
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path, persistent_folder_probe=probe)
        qtbot.addWidget(wizard)
        wizard.show()
        # Exchange opens on a fresh folder, so pick the overlapping folder and
        # re-enter the page: the warning is bound to the current selection.
        wizard._selection.set_folder(tmp_path)
        wizard._show_page(1)
        assert not wizard._content_warning.isHidden()

    def test_exchange_opens_on_a_fresh_folder(self, qtbot, tmp_path):
        from hsync_desktop.temporary_share.session import suggested_receive_folder

        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        folder = wizard._selection.selection()[1]
        assert folder is not None
        assert folder.name.startswith("HSYNC ")
        assert folder != tmp_path
        assert folder.parent == suggested_receive_folder(parent=folder.parent).parent

    def test_an_existing_exchange_folder_warns_about_sharing_its_files(self, qtbot, tmp_path):
        existing = tmp_path / "work"
        existing.mkdir()
        (existing / "notes.txt").write_text("x", encoding="utf-8")
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.show()
        wizard._show_page(1)
        wizard._selection.set_folder(existing)
        assert not wizard._exchange_warning.isHidden()
        empty = tmp_path / "empty"
        empty.mkdir()
        (empty / ".hsyncfolder").write_text(str(uuid.uuid4()), encoding="utf-8")
        wizard._selection.set_folder(empty)
        assert wizard._exchange_warning.isHidden()

    def test_the_mode_row_has_vertical_breathing_room(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        margins = wizard._selection._mode_row.layout().contentsMargins()
        assert margins.top() >= 14
        assert margins.bottom() >= 14

    def test_the_exchange_default_is_reused_across_direction_changes(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        first = wizard._selection.selection()[1]
        wizard._direction_cards["download-only"].set_selected(True)
        wizard._direction_cards["bidirectional"].set_selected(True)
        assert wizard._selection.selection()[1] == first

    def test_join_exchange_warns_about_an_existing_folder(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD), tmp_path
        )
        existing = tmp_path / "work"
        existing.mkdir()
        (existing / "notes.txt").write_text("x", encoding="utf-8")
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.show()
        wizard._invite_text.setPlainText(encode_invite(host))
        wizard.validate_page(0)
        wizard._show_page(1)
        wizard._join_selection.set_folder(existing)
        assert not wizard._join_exchange_warning.isHidden()

    def test_a_user_picked_folder_survives_direction_changes(self, qtbot, tmp_path):
        picked = tmp_path / "picked"
        picked.mkdir()
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._selection.set_folder(picked)
        wizard._direction_cards["download-only"].set_selected(True)
        wizard._direction_cards["bidirectional"].set_selected(True)
        assert wizard._selection.selection()[1] == picked

    def test_join_exchange_opens_on_a_fresh_folder(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD), tmp_path
        )
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._invite_text.setPlainText(encode_invite(host))
        wizard.validate_page(0)
        wizard._show_page(1)
        folder = wizard._join_selection.selection()[1]
        assert folder is not None and folder.name.startswith("HSYNC ")

    def test_create_warning_follows_the_selection(self, qtbot, tmp_path):
        flagged = tmp_path / "persistent"
        flagged.mkdir()
        probe = lambda path: path == flagged.resolve()  # noqa: E731
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path, persistent_folder_probe=probe)
        qtbot.addWidget(wizard)
        wizard.show()
        wizard._show_page(1)
        assert wizard._content_warning.isHidden()
        wizard._selection.set_folder(flagged)
        assert not wizard._content_warning.isHidden()
        wizard._selection.set_folder(tmp_path)
        assert wizard._content_warning.isHidden()

    def test_the_warning_is_never_shown_for_files(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(
            initial_folder=tmp_path, persistent_folder_probe=lambda path: True
        )
        qtbot.addWidget(wizard)
        wizard.show()
        wizard._direction_cards["upload-only"].set_selected(True)
        wizard._selection.files_radio.setChecked(True)
        wizard._show_page(1)
        assert wizard._content_warning.isHidden()

    def test_join_warns_for_an_overlapping_destination(self, qtbot, tmp_path):
        host = _session(
            TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD), tmp_path
        )
        wizard = JoinTemporaryShareWizard(
            initial_folder=tmp_path, persistent_folder_probe=lambda path: True
        )
        qtbot.addWidget(wizard)
        wizard.show()
        wizard._invite_text.setPlainText(encode_invite(host))
        wizard.validate_page(0)
        wizard._show_page(1)
        assert not wizard._join_warning.isHidden()

    def test_the_join_mode_row_is_hidden_without_two_targets(self, qtbot, tmp_path):
        # The joiner's direction is the participant's complement, so an
        # upload-only host gives a download-only joiner; bidirectional is exchange.
        for direction in ("upload-only", "bidirectional"):
            host = _session(
                TemporarySharePlan(role="host", direction=direction, password=PASSWORD), tmp_path
            )
            wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
            qtbot.addWidget(wizard)
            wizard.show()
            wizard._invite_text.setPlainText(encode_invite(host))
            wizard.validate_page(0)
            wizard._show_page(1)
            assert wizard._join_selection._mode_row.isHidden(), direction


class TestStartProblemOverlap:
    def test_a_folder_inside_a_persistent_root_is_refused(self, window, tmp_path, monkeypatch):
        root = tmp_path / "persistent"
        (root / "child").mkdir(parents=True)
        monkeypatch.setattr(window, "_persistent_roots", lambda: [root])
        monkeypatch.setattr(window, "_temporary_capability_problem", lambda: None)
        plan = TemporarySharePlan(
            role="host",
            direction="download-only",
            password=PASSWORD,
            receive_folder=root / "child",
        )
        assert window._temporary_preflight_problem(plan) == tr("temporary.preflight.path_conflict")

    def test_a_disjoint_folder_is_accepted(self, window, tmp_path, monkeypatch):
        root = tmp_path / "persistent"
        root.mkdir()
        other = tmp_path / "other"
        other.mkdir()
        monkeypatch.setattr(window, "_persistent_roots", lambda: [root])
        monkeypatch.setattr(window, "_temporary_capability_problem", lambda: None)
        plan = TemporarySharePlan(
            role="host",
            direction="download-only",
            password=PASSWORD,
            receive_folder=other,
        )
        assert window._temporary_preflight_problem(plan) is None

    def test_initial_folder_is_dropped_when_it_is_a_persistent_root(
        self, window, tmp_path, monkeypatch
    ):
        root = tmp_path / "persistent"
        root.mkdir()
        monkeypatch.setattr(window, "_persistent_roots", lambda: [root])
        window._local_path = str(root)
        assert window._temporary_initial_folder() is None


class TestPersistentRootProbe:
    def test_equals_contains_and_sits_inside(self, window, tmp_path, monkeypatch):
        root = tmp_path / "root"
        (root / "child").mkdir(parents=True)
        monkeypatch.setattr(window, "_persistent_roots", lambda: [root])
        assert window._folder_in_persistent_share(root) is True
        assert window._folder_in_persistent_share(root / "child") is True
        assert window._folder_in_persistent_share(tmp_path) is True
        assert window._folder_in_persistent_share(tmp_path / "elsewhere") is False

    def test_an_unresolvable_path_is_false(self, window, monkeypatch):
        from pathlib import Path

        monkeypatch.setattr(window, "_persistent_roots", lambda: [Path("/")])

        def _boom(self):
            raise OSError("gone")

        monkeypatch.setattr(Path, "resolve", _boom)
        assert window._folder_in_persistent_share(Path("/somewhere")) is False


class TestStartProblem:
    def test_a_files_snapshot_over_a_persistent_root_is_refused(self, window, monkeypatch):
        from pathlib import Path

        monkeypatch.setattr(window, "_temporary_preflight_problem", lambda plan: None)
        monkeypatch.setattr(window, "_persistent_roots", lambda: [Path.home()])
        plan = TemporarySharePlan(
            role="host",
            direction="upload-only",
            password=PASSWORD,
            selection_mode="files",
            source_paths=(Path.home() / "a.txt",),
        )
        assert window._temporary_start_problem(plan) == tr("temporary.preflight.path_conflict")

    def test_a_preflight_problem_is_returned_first(self, window, monkeypatch):
        monkeypatch.setattr(window, "_temporary_preflight_problem", lambda plan: "blocked")
        plan = TemporarySharePlan(
            role="host", direction="download-only", password=PASSWORD, receive_folder=Path("/tmp")
        )
        assert window._temporary_start_problem(plan) == "blocked"

    def test_begin_temporary_session_only_rechecks_the_preflight(
        self, window, tmp_path, monkeypatch
    ):
        from PySide6.QtWidgets import QMessageBox

        folder = tmp_path / "shared"
        folder.mkdir()
        plan = TemporarySharePlan(
            role="host",
            direction="bidirectional",
            password=PASSWORD,
            selection_mode="folder",
            receive_folder=folder,
        )
        fired, started = [], []
        monkeypatch.setattr(QMessageBox, "exec", lambda box: fired.append(box))
        monkeypatch.setattr(window, "_temporary_start_problem", lambda plan: None)
        monkeypatch.setattr(type(window._engine), "is_running", property(lambda self: True))
        monkeypatch.setattr(
            "hsync_desktop.main_window.temporary_share.create_session_in_place",
            lambda *a, **k: MagicMock(),
        )
        monkeypatch.setattr(
            window, "_activate_temporary_session", lambda *a, **k: started.append(1)
        )
        window._begin_temporary_session(plan)
        assert fired == []  # no confirmation: the wizard already ran it
        assert started == [1]


def _fake_end_init(self, choice):
    from PySide6.QtWidgets import QDialog

    QDialog.__init__(self)
    self.choice = choice


class TestAutoEnd:
    def test_auto_end_uses_verified_completion_without_prompt(self, window, tmp_path, monkeypatch):
        from dataclasses import replace

        TestCompletionEvidence()._prepare(window, tmp_path)
        session = window._temporary_session
        assert session is not None
        window._temporary_session = replace(
            session, plan=replace(session.plan, auto_end_after_sync=True)
        )
        calls = []
        monkeypatch.setattr(
            window,
            "_end_temporary_session",
            lambda *, after_sync=False: calls.append(after_sync),
        )
        monkeypatch.setattr(window, "_prompt_temporary_converged", lambda: calls.append("prompt"))
        window._maybe_prompt_temporary_completion()
        assert calls == [True]
        window._temporary_session = None

    def test_auto_end_is_on_by_default(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        assert wizard._auto_end.isChecked() is True
        plan = wizard.build_plan()
        assert plan is not None and plan.auto_end_after_sync is True


class TestWizardControls:
    def test_uses_settings_controls_and_direction_cards(self, qtbot, tmp_path):
        from hsync_desktop.widgets.toggle_switch import ToggleSwitch

        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        assert isinstance(wizard._code, ToggleSwitch)
        assert isinstance(wizard._auto_end, ToggleSwitch)
        assert set(wizard._direction_cards) == {
            "upload-only",
            "download-only",
            "bidirectional",
        }
        assert not hasattr(wizard, "_show")


class TestTemporaryMenuPlacement:
    def test_actions_are_in_the_sync_submenu_before_trash(self, window):
        assert window._act_temporary_create in window._menu_temporary.actions()
        assert window._menu_temporary in [a.menu() for a in window._menu_sync.actions()]
        actions = window._menu_sync.actions()
        temp_index = next(
            i for i, action in enumerate(actions) if action.menu() is window._menu_temporary
        )
        trash_index = next(i for i, action in enumerate(actions) if action is window._act_trash)
        assert temp_index < trash_index
        assert window._act_temporary_create not in window._menu_file.actions()

    def test_capability_failure_survives_menu_refresh(self, window, monkeypatch):
        monkeypatch.setattr(
            window, "_temporary_capability_problem", lambda: "missing --temporary-host"
        )
        window._refresh_temporary_capability()
        window._update_menu_state()
        assert not window._act_temporary_create.isEnabled()
        assert not window._act_temporary_join.isEnabled()


class TestLockRestoration:
    def test_help_wizard_and_shares_return_after_the_session(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="download-only", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._temporary_state = "running"
        window._apply_temporary_lock()
        assert not window._act_setup_wizard.isEnabled()
        assert not window._act_shares.isEnabled()
        assert window._act_preferences.isEnabled()

        window._temporary_session = None
        window._temporary_state = "idle"
        window._apply_temporary_lock()
        assert window._act_setup_wizard.isEnabled()
        assert window._act_shares.isEnabled()
        assert window._act_start.isVisible()

    def test_back_is_hidden_on_the_first_page(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        assert wizard._back.isHidden()
        wizard._show_page(1)
        assert not wizard._back.isHidden()

    def test_download_only_hides_the_folder_choice(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.show()
        wizard._direction_cards["download-only"].set_selected(True)
        wizard._show_page(1)
        assert wizard._content_hint.isHidden()
        assert wizard._selection._mode_row.isHidden()
        assert not wizard._selection.folder_edit.isHidden()

    def test_the_subtitle_is_the_shared_steps_line(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        assert wizard._subtitle.text() == tr("wizard.subtitle")
        assert wizard.windowTitle() == tr("temporary.create.title")

    def test_back_to_setup_is_visible_on_the_first_page(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path, back_to_setup=True)
        qtbot.addWidget(wizard)
        assert not wizard._back.isHidden()
        wizard._back.click()
        assert wizard.return_to_setup()
        assert wizard.result() == QDialog.DialogCode.Rejected

    def test_only_the_chosen_selector_is_visible(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard._direction_cards["upload-only"].set_selected(True)
        wizard._selection.files_radio.setChecked(True)
        assert wizard._selection.folder_edit.isHidden()
        assert not wizard._selection.files_button.isHidden()
        wizard._selection.folder_radio.setChecked(True)
        assert not wizard._selection.folder_edit.isHidden()
        assert wizard._selection.files_button.isHidden()


class TestTemporaryHeaderIdentity:
    def test_host_direction_and_local_users_label(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="upload-only", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._apply_temporary_header()
        try:
            assert window._remote_label.text() == tr("temporary.window.users")
            assert "hsync_" not in window._remote_label.text()
            assert window._remote_icon.toolTip() == tr("temporary.window.users_tip")
            assert window._path_label.toolTip() == tr("temporary.window.reach_lan")
            assert window._sync_dir_icon.toolTip() == tr("settings.sync_direction.upload_only")
        finally:
            window._temporary_session = None
            window._restore_temporary_header(session)

    def test_a_rendezvous_session_names_its_discovery_servers(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(
                role="host",
                direction="bidirectional",
                password=PASSWORD,
                endpoints=("rdv.example.net", "rdv2.example.net:443"),
            ),
            tmp_path,
        )
        window._temporary_session = session
        window._apply_temporary_header()
        try:
            endpoints = "rdv.example.net, rdv2.example.net:443"
            assert window._remote_label.text() == tr("temporary.window.users")
            assert window._remote_icon.toolTip() == tr(
                "temporary.window.users_tip_rendezvous"
            ).replace("{endpoints}", endpoints)
            assert window._remote_label.toolTip() == window._remote_icon.toolTip()
            assert window._path_label.toolTip() == tr("temporary.window.reach_rendezvous").replace(
                "{endpoints}", endpoints
            )
        finally:
            window._temporary_session = None
            window._restore_temporary_header(session)

    def test_the_group_glyph_is_the_session_one(self, window, tmp_path, monkeypatch):
        """The header must not borrow the persistent LAN (or server) glyph."""
        from PySide6.QtGui import QIcon

        from hsync_desktop.icons import TEMPORARY_SHARE_ICON
        from hsync_desktop.main_window import temporary_share as module

        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        requested: list[str] = []

        def fake_icon(name: str) -> QIcon:
            requested.append(name)
            return QIcon()

        monkeypatch.setattr(module, "icon", fake_icon)
        try:
            window._apply_temporary_identity()
        finally:
            window._temporary_session = None
            window._restore_temporary_header(session)
        assert TEMPORARY_SHARE_ICON in requested
        assert "network-p2p" not in requested

    def test_joiner_uses_the_effective_local_direction(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="joiner", direction="upload-only", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._apply_temporary_header()
        try:
            assert window._sync_dir_icon.toolTip() == tr("settings.sync_direction.download_only")
        finally:
            window._temporary_session = None
            window._restore_temporary_header(session)

    def test_group_event_cannot_replace_the_temporary_identity(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._apply_temporary_header()
        try:
            window._on_group_detected("hsync_deadbeef")
            assert window._remote_label.text() == tr("temporary.window.users")
            assert "hsync_" not in window._remote_label.text()
        finally:
            window._temporary_session = None
            window._restore_temporary_header(session)

    def test_badge_render_keeps_the_temporary_p2p_identity(self, window, tmp_path, monkeypatch):
        import hsync_desktop.icons as icons_mod
        from hsync_desktop.icons import TEMPORARY_SHARE_ICON

        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._apply_temporary_header()
        window._local_path = str(tmp_path)
        seen: list[bool] = []
        requested: list[str] = []
        real_icon = icons_mod.icon
        monkeypatch.setattr(window, "_is_p2p_mode", lambda: False)
        monkeypatch.setattr(window, "_server_configured", lambda: True)
        monkeypatch.setattr(
            icons_mod,
            "icon",
            lambda name: requested.append(name) or real_icon(name),
        )

        def derived(p2p: bool) -> tuple[str, str]:
            seen.append(p2p)
            return "healthy", ""

        monkeypatch.setattr(window, "_derived_connection_badge", derived)
        try:
            window._render_connection_badge()
            assert seen == [True]
            assert window._remote_icon.toolTip() == tr("temporary.window.users_tip")
            # The badge rebuilds the base glyph: it must stay the session's, not
            # fall back to the persistent LAN one.
            assert TEMPORARY_SHARE_ICON in requested
            assert "network-p2p" not in requested
        finally:
            window._temporary_session = None
            window._restore_temporary_header(session)


class TestLogPanelToolbar:
    def test_order_and_close_button(self, window, settings):
        header = window._log_pane.layout().itemAt(0).layout()
        widgets = [header.itemAt(i).widget() for i in range(header.count())]
        assert widgets == [
            window._log_search,
            window._log_clear_button,
            window._log_levels_button,
            window._log_close_button,
        ]

        settings.setValue("appearance/show_log", True)
        window._apply_log_visibility()
        window._log_close_button.click()
        assert window._log_pane.isHidden()
        assert bool(settings.value("appearance/show_log", False, bool)) is False

        window._show_log_panel()
        assert not window._log_pane.isHidden()
        assert bool(settings.value("appearance/show_log", False, bool)) is True

    def test_badge_menu_reopens_a_hidden_log_when_healthy(self, window):
        window._conn_state = "healthy"
        window._local_path = "/share"
        window._log_pane.hide()
        assert window._connection_badge_menu_available()

        window._show_log_panel()
        assert not window._connection_badge_menu_available()


class TestEndShareDialog:
    def test_title_summary_and_no_detail_label(self, qtbot, window, tmp_path):
        dialog = EndShareDialog("summary")
        qtbot.addWidget(dialog)
        assert dialog.windowTitle() == tr("temporary.end.title")
        assert [label.text() for label in dialog.findChildren(QLabel)] == ["summary"]

        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        assert window._end_summary(session) == tr("temporary.end.summary_kept")

    def test_a_created_folder_left_empty_is_reported_as_removed(self, window, tmp_path):
        import uuid
        from dataclasses import replace

        folder = tmp_path / "Downloads" / "HSYNC 2026-12-12 10-00"
        folder.mkdir(parents=True)
        (folder / ".hsyncfolder").write_text(str(uuid.uuid4()), encoding="utf-8")
        session = replace(
            _session(
                TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
                tmp_path,
            ),
            folder=folder,
            folder_created=True,
        )

        summary = window._end_summary(session)

        assert summary == tr("temporary.end.summary_kept_empty").replace("{folder}", str(folder))


class TestJoinWizardStepper:
    def test_join_uses_the_numbered_stepper(self, qtbot):
        from hsync_desktop.wizard.stepper import StepIndicator

        wizard = JoinTemporaryShareWizard()
        qtbot.addWidget(wizard)
        assert isinstance(wizard._stepper, StepIndicator)
        assert wizard._stepper._count == 3
        assert wizard._stack.currentIndex() == 0


class TestJoinSpaceCheck:
    def test_insufficient_space_warns_and_blocks_the_step(self, qtbot, tmp_path):
        from types import SimpleNamespace

        host = _session(
            TemporarySharePlan(
                role="host", direction="upload-only", password=PASSWORD, required_bytes=10_000
            ),
            tmp_path,
        )
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.show()
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(
            "hsync_desktop.temporary_share.wizard.shutil.disk_usage",
            lambda _p: SimpleNamespace(free=1_000, total=1_000, used=0),
        )
        try:
            wizard._invite_text.setPlainText(encode_invite(host))
            wizard.validate_page(0)
            wizard._show_page(1)
            assert not wizard._join_space_warning.isHidden()
            problem = wizard.validate_page(1)
            assert problem is not None
            wizard._show_page(2)
            assert tr("temporary.summary.space_needed").replace("{required}", "9.8 KB") in (
                wizard._join_review.text()
            )
        finally:
            monkeypatch.undo()

    def test_sufficient_space_does_not_warn(self, qtbot, tmp_path):
        from types import SimpleNamespace

        host = _session(
            TemporarySharePlan(
                role="host", direction="upload-only", password=PASSWORD, required_bytes=10_000
            ),
            tmp_path,
        )
        wizard = JoinTemporaryShareWizard(initial_folder=tmp_path)
        qtbot.addWidget(wizard)
        wizard.show()
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(
            "hsync_desktop.temporary_share.wizard.shutil.disk_usage",
            lambda _p: SimpleNamespace(free=10**12, total=10**12, used=0),
        )
        try:
            wizard._invite_text.setPlainText(encode_invite(host))
            wizard.validate_page(0)
            wizard._show_page(1)
            assert wizard._join_space_warning.isHidden()
            assert wizard.validate_page(1) is None
        finally:
            monkeypatch.undo()


class TestStartSpaceBlock:
    def test_an_undersized_destination_blocks_the_joiner(self, window, tmp_path, monkeypatch):
        monkeypatch.setattr(window, "_temporary_preflight_problem", lambda plan: None)
        monkeypatch.setattr(
            "hsync_desktop.temporary_share.wizard.free_space_bytes", lambda _p: 1_000
        )
        from hsync_desktop.temporary_share.wizard import insufficient_space_message

        # A joiner keeps the creator's "send only", so the participant downloads.
        plan = TemporarySharePlan(
            role="joiner",
            direction="upload-only",
            password=PASSWORD,
            receive_folder=tmp_path,
            required_bytes=10_000,
        )
        assert window._temporary_start_problem(plan) == insufficient_space_message(10_000, 1_000)

    def test_an_upload_only_participant_is_not_blocked(self, window, tmp_path, monkeypatch):
        monkeypatch.setattr(window, "_temporary_preflight_problem", lambda plan: None)
        monkeypatch.setattr(
            "hsync_desktop.temporary_share.wizard.free_space_bytes", lambda _p: 1_000
        )
        # A joiner of a "receive only" creator is the one that sends.
        plan = TemporarySharePlan(
            role="joiner",
            direction="download-only",
            password=PASSWORD,
            receive_folder=tmp_path,
            required_bytes=10_000,
        )
        assert window._temporary_start_problem(plan) is None

    def test_a_host_is_never_blocked_by_the_join_check(self, window, tmp_path, monkeypatch):
        monkeypatch.setattr(window, "_temporary_preflight_problem", lambda plan: None)
        plan = TemporarySharePlan(
            role="host",
            direction="bidirectional",
            password=PASSWORD,
            receive_folder=tmp_path,
            required_bytes=10_000,
        )
        assert window._temporary_start_problem(plan) is None


class TestSavedDiscoveryServers:
    """The reach step offers the saved servers and checks a typed one answers."""

    def test_the_saved_list_offers_each_server_and_the_plan_takes_the_choice(self, qtbot, tmp_path):
        wizard = CreateTemporaryShareWizard(
            initial_folder=tmp_path,
            known_rendezvous=_known("rdv.example.net", "rdv2.example.net:8443"),
        )
        qtbot.addWidget(wizard)
        assert wizard._reach_saved.isHidden()

        wizard._reach_cards[REACH_CONFIGURED].set_selected(True)
        assert not wizard._reach_saved.isHidden()
        assert [wizard._reach_saved.itemText(i) for i in range(2)] == [
            "rdv.example.net",
            "rdv2.example.net:8443",
        ]
        wizard._reach_saved.setCurrentIndex(1)
        assert wizard.build_plan().endpoints == ("rdv2.example.net:8443",)

    @staticmethod
    def _typed(qtbot, tmp_path, outcome):
        from hsync_desktop.engine.async_probe import ProbeOutcome

        probed: list[str] = []

        def probe(normalized: str) -> ProbeOutcome:
            probed.append(normalized)
            return ProbeOutcome(outcome)

        wizard = CreateTemporaryShareWizard(initial_folder=tmp_path, probe_rendezvous=probe)
        qtbot.addWidget(wizard)
        wizard._show_page(3)
        wizard._reach_cards[REACH_ANOTHER].set_selected(True)
        wizard._reach_endpoints.setText("rdv.example.net")
        return wizard, probed

    def test_a_typed_server_that_answers_reaches_the_review_once_probed(self, qtbot, tmp_path):
        wizard, probed = self._typed(qtbot, tmp_path, True)

        wizard._on_next()
        qtbot.waitUntil(lambda: wizard._index == 4)
        assert probed == ["rdv.example.net"]

        wizard._show_page(3)
        wizard._on_next()
        assert wizard._index == 4
        assert probed == ["rdv.example.net"]

    def test_a_typed_server_that_does_not_answer_keeps_the_reach_step(self, qtbot, tmp_path):
        wizard, probed = self._typed(qtbot, tmp_path, False)

        wizard._on_next()
        qtbot.waitUntil(lambda: not wizard._reach_error.isHidden())
        assert wizard._index == 3
        assert wizard._reach_error.text() == tr("temporary.reach.endpoints_unreachable")
        assert wizard._next.isEnabled()
        assert probed == ["rdv.example.net"]


class TestSessionFeedback:
    """The banner, the participant count and the toast follow the session state."""

    def test_the_creator_leaves_starting_once_the_share_is_ready(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._temporary_state = "starting"
        # The first readiness opens the modal invite dialog: a test must not block on it.
        window._temporary_invite_auto_opened = True
        window._show_temporary_progress("temporary.toast.starting")
        try:
            window._render_temporary_banner()
            assert tr("temporary.state.starting") in window._temporary_banner._detail.text()

            window._on_temporary_host_ready(CREATOR, FINGERPRINT)

            assert window._temporary_state == "running"
            assert tr("temporary.state.starting") not in window._temporary_banner._detail.text()
            assert window._info_banner.isHidden()
        finally:
            window._temporary_session = None
            window._temporary_state = "idle"

    def test_a_participant_that_loses_the_creator_counts_only_itself(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(
                role="joiner",
                direction="download-only",
                password=PASSWORD,
                share_name="hsync_" + "0123456789abcdef" * 2,
            ),
            tmp_path,
        )
        window._temporary_session = session
        try:
            window._on_temporary_peers(2, 2)
            window._render_temporary_banner()
            assert tr("temporary.banner.participants", 2) in (
                window._temporary_banner._detail.text()
            )

            window._mark_group_roster_stale()

            detail = window._temporary_banner._detail.text()
            assert tr("temporary.banner.participants", 1) in detail
            window._render_temporary_banner()
            assert tr("temporary.banner.participants", 1) in (
                window._temporary_banner._detail.text()
            )
        finally:
            window._temporary_session = None

    def test_the_creator_count_ignores_a_stale_roster(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        try:
            window._on_temporary_peers(3, 3)
            window._mark_group_roster_stale()
            assert tr("temporary.banner.participants", 3) in (
                window._temporary_banner._detail.text()
            )
        finally:
            window._temporary_session = None

    def test_ending_announces_the_stop_then_confirms_it(self, window, tmp_path, monkeypatch):
        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._temporary_session = session
        window._temporary_state = "running"
        shown: list[tuple[str, str]] = []
        real_show = window._show_info_banner

        def record(message, auto_hide_ms=None, kind="info", **kwargs):
            shown.append((kind, message))
            real_show(message, auto_hide_ms, kind, **kwargs)

        monkeypatch.setattr(window, "_show_info_banner", record)
        monkeypatch.setattr(window, "_stop_temporary_engine", lambda: None)
        monkeypatch.setattr(window, "_finish_temporary_cleanup", lambda _s: True)
        monkeypatch.setattr(window, "_restore_temporary_path", lambda: None)
        try:
            window._end_temporary_session(after_sync=True)
        finally:
            window._temporary_session = None
            window._temporary_state = "idle"

        assert shown == [
            ("progress", tr("temporary.toast.ending")),
            ("success", tr("temporary.log.auto_ended")),
        ]

    def test_a_failed_start_withdraws_the_starting_toast(self, window, tmp_path):
        session = _session(
            TemporarySharePlan(role="host", direction="bidirectional", password=PASSWORD),
            tmp_path,
        )
        window._show_temporary_progress("temporary.toast.starting")
        assert not window._info_banner.isHidden()
        with patch("hsync_desktop.main_window.temporary_share.cleanup_session"):
            window._discard_failed_temporary_session(session)
        assert window._info_banner.isHidden()

    def test_the_create_entry_reads_create(self, window):
        assert tr("temporary.menu.create") == "Create temporary share…"
