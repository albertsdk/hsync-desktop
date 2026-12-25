# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The device name: client helpers, the shared field, its two forms, and labels."""

from __future__ import annotations

import json
import subprocess

import pytest
from hsync_common.device_name import DEVICE_NAME_MAX_LENGTH, default_device_name

import hsync_desktop.engine.cli as cli_mod
import hsync_desktop.main_window.start as start_mod
import hsync_desktop.preferences.dialog as preferences_mod
import hsync_desktop.widgets.device_name as field_mod
import hsync_desktop.wizard.apply as apply_mod
import hsync_desktop.wizard.dialog as wizard_mod
from hsync_desktop.device_labels import clean_device_name, device_identity, device_label
from hsync_desktop.engine import DeviceInfo, rename_device, show_device
from hsync_desktop.i18n import tr
from hsync_desktop.widgets.device_name import DeviceNameEdit
from hsync_desktop.wizard.apply import apply_draft
from hsync_desktop.wizard.dialog import SetupWizard
from hsync_desktop.wizard.model import WizardDraft, WizardMode, load_draft, save_draft
from hsync_desktop.wizard.validation import validate_connection
from tests._helpers import make_preferences

CID = "aB3dE9xZaB3dE9xZaB3dE"


@pytest.fixture
def client(monkeypatch):
    """A client whose saved name is ``NAS``; ``renames`` records what it stored."""
    renames: list[str] = []
    monkeypatch.setattr(field_mod, "find_hsync_binary", lambda: "/fake/hsync")
    monkeypatch.setattr(field_mod, "show_device", lambda _binary: DeviceInfo("NAS", CID))
    for module in (preferences_mod, apply_mod):
        monkeypatch.setattr(module, "find_hsync_binary", lambda: "/fake/hsync")
        monkeypatch.setattr(
            module, "rename_device", lambda _binary, name: renames.append(name) or True
        )
    return renames


def _type(field: DeviceNameEdit, text: str) -> None:
    field.setText(text)
    field.setModified(True)


class TestClientHelpers:
    def _answer(self, monkeypatch, stdout: str, code: int = 0) -> list[list[str]]:
        calls: list[list[str]] = []

        def run(argv, **_kwargs):
            calls.append(argv[1:])
            return subprocess.CompletedProcess(argv, code, stdout, "")

        monkeypatch.setattr(cli_mod.subprocess, "run", run)
        return calls

    def test_show_reads_the_json_report(self, monkeypatch):
        calls = self._answer(monkeypatch, json.dumps({"device_id": CID, "name": "NAS"}))
        assert show_device("hsync") == DeviceInfo("NAS", CID)
        assert calls == [["device", "show", "--json"]]

    def test_show_accepts_a_device_without_an_id(self, monkeypatch):
        self._answer(monkeypatch, json.dumps({"device_id": None, "name": "NAS"}))
        assert show_device("hsync") == DeviceInfo("NAS", None)

    @pytest.mark.parametrize(
        ("stdout", "code"),
        [("", 2), ("not json", 0), ("[]", 0), ('{"name": ""}', 0), ('{"name": "a\\u202eb"}', 0)],
    )
    def test_show_refuses_an_unusable_answer(self, monkeypatch, stdout, code):
        self._answer(monkeypatch, stdout, code)
        assert show_device("hsync") is None

    @pytest.mark.parametrize(("code", "saved"), [(0, True), (1, False)])
    def test_rename_never_reads_the_name_as_an_option(self, monkeypatch, code, saved):
        calls = self._answer(monkeypatch, "", code)
        assert rename_device("hsync", "--help") is saved
        assert calls == [["device", "rename", "--", "--help"]]


class TestLabels:
    def test_a_name_replaces_the_id(self):
        assert device_label(CID, "NAS") == "NAS"
        assert device_label(CID, None) == CID[:8]
        assert device_label(CID, "NAS", ambiguous=True) == f"NAS · {CID[:8]}"

    def test_an_identity_always_shows_the_whole_id(self):
        assert device_identity(CID, "NAS") == f"NAS · {CID}"
        assert device_identity(CID, "") == CID

    def test_a_received_name_cannot_carry_markup_or_hidden_characters(self):
        cleaned = clean_device_name("<b>Tom & Jerry</b>\u202e\n")
        assert cleaned == "‹b›Tom & Jerry‹/b›"
        assert len(clean_device_name("x" * 500)) == DEVICE_NAME_MAX_LENGTH


class TestField:
    def test_it_opens_with_the_host_name_and_takes_the_saved_one(self, qtbot, client):
        field = DeviceNameEdit()
        qtbot.addWidget(field)
        assert field.text() == default_device_name()
        with qtbot.waitSignal(field.loaded) as loaded:
            field.request_current()
        assert loaded.args == [True]
        assert field.text() == "NAS"
        assert field.edited_name() is None

    def test_a_late_answer_never_replaces_what_the_user_typed(self, qtbot, client):
        field = DeviceNameEdit()
        qtbot.addWidget(field)
        _type(field, "Studio")
        with qtbot.waitSignal(field.loaded):
            field.request_current()
        assert field.text() == "Studio"
        assert field.edited_name() == "Studio"
        assert field.current_name == "NAS"

    def test_an_emptied_field_keeps_the_current_name(self, qtbot):
        field = DeviceNameEdit()
        qtbot.addWidget(field)
        _type(field, "   ")
        assert field.edited_name() is None

    def test_the_longest_name_fits_whatever_its_characters(self, qtbot):
        field = DeviceNameEdit()
        qtbot.addWidget(field)
        name = "🦊" * DEVICE_NAME_MAX_LENGTH
        field.set_current_name(name)
        assert field.text() == name


class TestPreferences:
    @pytest.fixture
    def dialog(self, qtbot, monkeypatch, settings, client):
        from tests._helpers import _patch_settings_qsettings

        _patch_settings_qsettings(monkeypatch, settings)
        dlg = make_preferences(qtbot)
        qtbot.waitUntil(dlg.device_name.isEnabled)
        return dlg

    @pytest.fixture
    def renamed(self, dialog):
        seen: list[bool] = []
        dialog.device_renamed.connect(lambda: seen.append(True))
        return seen

    def test_a_new_name_is_saved_through_the_client(self, dialog, client, renamed):
        _type(dialog.device_name, "  Studio   Mac ")
        dialog.device_name.editingFinished.emit()
        dialog.device_name.editingFinished.emit()
        assert client == ["Studio Mac"]
        assert dialog.device_name.text() == "Studio Mac"
        assert renamed == [True]

    def test_closing_saves_a_name_still_being_typed(self, dialog, client):
        _type(dialog.device_name, "Studio")
        dialog.close()
        assert client == ["Studio"]

    def test_closing_an_untouched_window_saves_nothing(self, dialog, client):
        dialog.close()
        assert client == []

    @pytest.mark.parametrize("typed", ["", "   ", "NAS"])
    def test_an_empty_or_unchanged_name_keeps_the_current_one(self, dialog, client, renamed, typed):
        _type(dialog.device_name, typed)
        dialog.device_name.editingFinished.emit()
        assert client == renamed == []
        assert dialog.device_name.text() == "NAS"

    def test_an_invalid_name_is_reported_inline(self, dialog, client):
        _type(dialog.device_name, "x" * (DEVICE_NAME_MAX_LENGTH + 1))
        dialog.device_name.editingFinished.emit()
        assert client == []
        assert dialog._err_device_name.text() == tr("wizard.error.device_name_invalid")

    def test_a_refused_save_restores_the_current_name(self, dialog, client, renamed, monkeypatch):
        warned: list[str] = []
        monkeypatch.setattr(preferences_mod, "rename_device", lambda *_a: False)
        monkeypatch.setattr(
            preferences_mod, "show_warning", lambda *_a, **k: warned.append(k["text"])
        )
        _type(dialog.device_name, "Studio")
        dialog.device_name.editingFinished.emit()
        assert warned == [tr("warn.device_name_failed")]
        assert dialog.device_name.text() == "NAS"
        assert renamed == []

    def test_it_stays_disabled_when_the_client_cannot_tell_the_name(self, preferences):
        assert not preferences.device_name.isEnabled()
        assert tr("trusted_keys.failed") in preferences.device_name.toolTip()


class TestRestartOffer:
    @staticmethod
    def _offer(window, monkeypatch, *, answer: bool, running: bool = True):
        """Offer the restart; returns the question asked and what the engine did."""
        asked: list[str] = []
        steps: list[str] = []
        # Undone before the teardown closes the window, which asks about a run.
        with monkeypatch.context() as patch:
            patch.setattr(type(window._engine), "is_running", property(lambda _self: running))
            patch.setattr(window._engine, "stop_and_wait", lambda: steps.append("stop"))
            patch.setattr(window, "_on_start", lambda: steps.append("start"))
            patch.setattr(start_mod, "confirm", lambda *_a, **k: asked.append(k["text"]) or answer)
            window._offer_rename_restart()
        return asked, steps

    @pytest.mark.parametrize(("answer", "expected"), [(True, ["stop", "start"]), (False, [])])
    def test_a_running_sync_restarts_only_on_request(self, window, monkeypatch, answer, expected):
        asked, steps = self._offer(window, monkeypatch, answer=answer)
        assert asked == [tr("dialogs.rename_restart_body")]
        assert steps == expected

    def test_a_temporary_share_is_not_interrupted(self, window, monkeypatch):
        monkeypatch.setattr(window, "_temporary_session", object())
        result = self._offer(window, monkeypatch, answer=True)
        monkeypatch.setattr(window, "_temporary_session", None)
        assert result == ([], [])

    def test_a_stopped_sync_needs_no_restart(self, window, monkeypatch):
        assert self._offer(window, monkeypatch, answer=True, running=False) == ([], [])


class TestWizard:
    @pytest.fixture
    def wizard(self, qtbot, settings, client):
        dlg = SetupWizard(settings=settings)
        qtbot.addWidget(dlg)
        qtbot.waitUntil(lambda: dlg.connection_page.device_name.current_name == "NAS")
        yield dlg
        dlg.close()

    def test_the_field_is_prefilled_and_reviewed(self, wizard):
        wizard._store_pages()
        assert wizard._draft.device_name == "NAS"
        assert not wizard._draft.device_name_edited
        wizard.review_page.load(wizard._draft)
        summary = wizard.review_page._sections["connection"][1].text()
        assert f"{tr('settings.device_name')}: NAS" in summary

    def test_a_typed_name_survives_a_reload_of_the_page(self, wizard):
        _type(wizard.connection_page.device_name, "Studio")
        wizard._store_pages()
        wizard._sync_pages()
        wizard._store_pages()
        assert (wizard._draft.device_name, wizard._draft.device_name_edited) == ("Studio", True)

    def test_the_draft_keeps_the_name(self, settings):
        draft = WizardDraft(mode=WizardMode.BACKUP, device_name="Studio", device_name_edited=True)
        save_draft(settings, draft, 2)
        resumed = load_draft(settings)
        assert resumed is not None
        assert (resumed[0].device_name, resumed[0].device_name_edited) == ("Studio", True)

    @pytest.mark.parametrize(("edited", "saved"), [(True, ["Studio"]), (False, [])])
    def test_finish_saves_only_a_typed_name(self, settings, client, edited, saved):
        draft = WizardDraft(
            mode=WizardMode.BACKUP, bucket="b", device_name="Studio", device_name_edited=edited
        )
        assert not apply_draft(settings, draft).device_name_failed
        assert client == saved

    def test_a_refused_name_never_blocks_the_setup(self, settings, client, monkeypatch):
        monkeypatch.setattr(apply_mod, "rename_device", lambda *_a: False)
        draft = WizardDraft(
            mode=WizardMode.BACKUP, bucket="b", device_name="Studio", device_name_edited=True
        )
        result = apply_draft(settings, draft)
        assert result.device_name_failed
        assert result.pin_error == ""
        assert settings.value("sync/bucket") == "b"

    def test_the_wizard_reports_a_refused_name_and_finishes(self, wizard, monkeypatch):
        warned: list[str] = []
        monkeypatch.setattr(wizard, "_validate_step", lambda _step: True)
        monkeypatch.setattr(
            wizard_mod, "apply_draft", lambda *_a, **_k: apply_mod.ApplyResult("", True)
        )
        monkeypatch.setattr(wizard_mod, "show_warning", lambda *_a, **k: warned.append(k["text"]))
        wizard._finish()
        assert warned == [tr("warn.device_name_failed")]
        assert wizard.applied

    @pytest.mark.parametrize(
        ("name", "edited", "blocked"),
        [("a\u202eb", True, True), ("x" * 65, True, True), ("Studio", True, False)],
    )
    def test_only_an_invalid_typed_name_is_an_error(self, name, edited, blocked):
        draft = WizardDraft(mode=WizardMode.BACKUP, device_name=name, device_name_edited=edited)
        codes = [issue.code for issue in validate_connection(draft)]
        assert ("device_name_invalid" in codes) is blocked
