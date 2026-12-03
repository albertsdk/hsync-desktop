# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The Settings window applies every change as it is made.

There is no OK/Apply pair, so these are the guarantees that replace it: a change
is stored on its own trigger, a value still waiting for its typing pause is
committed when the window closes, a secret is written once per edit (the
credential store is not a keystroke sink), and a value that cannot be applied is
reported inline instead of blocking the form.
"""

from __future__ import annotations

import hsync_desktop.settings.dialog as dialog_mod
from hsync_desktop.i18n import tr
from hsync_desktop.settings.tab_indices import _ADVANCED_TAB_INDEX


class TestEachChangeCommits:
    def test_a_toggle_is_stored_without_any_button(self, dialog, settings):
        dialog.auto_sync.setChecked(not settings.value("sync/auto_sync", True, bool))

        assert settings.value("sync/auto_sync", None, bool) is dialog.auto_sync.isChecked()
        assert dialog.result() == 0  # nothing closed the window

    def test_a_spin_box_is_stored_without_any_button(self, dialog, settings):
        dialog.retry_delay.setValue(42)

        assert settings.value("sync/retry_delay", 0, int) == 42

    def test_showing_the_advanced_options_keeps_the_window_open(self, dialog, settings):
        """The reported problem: applying the disclosure must not close it."""
        assert not dialog._tabs.isTabVisible(_ADVANCED_TAB_INDEX)

        dialog.show_advanced.setChecked(True)

        assert settings.value("ui/show_advanced", False, bool) is True
        assert dialog._tabs.isTabVisible(_ADVANCED_TAB_INDEX)
        # Every newly revealed control stays usable: the user is here to set them.
        assert dialog.autotune.isEnabled()
        assert dialog.result() == 0

    def test_each_commit_names_its_area(self, dialog, qtbot):
        seen: list[str] = []
        dialog.settings_applied.connect(seen.append)

        dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData("dark"))
        dialog.mass_delete_guard.setChecked(not dialog.mass_delete_guard.isChecked())

        assert seen == ["appearance", "advanced"]


class TestClosingFinishesTheTyping:
    def test_a_pending_text_value_is_stored_when_the_window_closes(self, dialog, settings):
        dialog.filter_path.setText("photos/2025")

        dialog.done(dialog.DialogCode.Rejected)  # the title-bar X / Esc path

        assert settings.value("sync/filter_path", "", str) == "photos/2025"


class TestSecrets:
    def test_the_api_key_is_written_once_per_edit(self, dialog, monkeypatch):
        """``store_secret`` hits the credential store: never on every keystroke."""
        calls: list[str] = []
        real = dialog_mod.store_secret

        def spy(key, value, settings=None):
            calls.append(value)
            return real(key, value, settings=settings)

        monkeypatch.setattr(dialog_mod, "store_secret", spy)
        for text in ("s", "se", "sec", "secret"):
            dialog.api_key.setText(text)
        assert calls == []

        dialog.api_key.editingFinished.emit()
        assert calls == ["secret"]

        # A later commit of another connection field must not rewrite it.
        dialog.server_url.setText("https://host")
        dialog._applier.flush()
        assert calls == ["secret"]

    def test_a_weak_shared_password_is_reported_and_not_stored(self, dialog, settings):
        dialog.p2p_key.setText("short")

        dialog.p2p_key.editingFinished.emit()

        assert dialog._err_p2p_key.text() == tr("p2pauth.error.too_short")
        assert settings.value("p2p/key", "", str) == ""


class TestActionsFillAndApply:
    """An action that fills a field on the user's behalf stores it at once."""

    def test_the_folder_browser_stores_the_pick(self, dialog, settings, monkeypatch):
        from PySide6.QtWidgets import QFileDialog

        monkeypatch.setattr(
            QFileDialog, "getExistingDirectory", lambda *a, **k: "/home/user/Pictures"
        )

        dialog._on_browse_shared()

        assert dialog.shared_path.text() == "/home/user/Pictures"
        assert settings.value("path/local", "", str) == "/home/user/Pictures"


class TestLanguageChangeIsScoped:
    """Retranslating the open window must not store anything but its own area."""

    def test_only_the_appearance_area_is_written(self, dialog, settings):
        from hsync_desktop.i18n import set_language

        before = set(settings.allKeys())

        dialog.lang_combo.setCurrentIndex(dialog.lang_combo.findData("de"))
        set_language("en")  # the language is global: leave the suite as it was

        written = set(settings.allKeys()) - before
        assert written
        assert all(key.startswith(("appearance/", "ui/", "updates/")) for key in written), sorted(
            written
        )


class TestOpenWindowsFollowTheLanguage:
    """A window that is open retranslates; one that closed stops being called."""

    def test_an_open_window_retranslates(self, dialog):
        from hsync_desktop.i18n import set_language
        from hsync_desktop.settings.tab_indices import _ADVANCED_TAB_INDEX

        set_language("en")
        english = dialog._tabs.tabText(_ADVANCED_TAB_INDEX)
        set_language("de")
        try:
            assert dialog._tabs.tabText(_ADVANCED_TAB_INDEX) != english
        finally:
            set_language("en")

    def test_a_closed_window_leaves_the_registry(self, dialog):
        assert dialog in dialog_mod._OPEN_DIALOGS

        dialog.done(dialog.DialogCode.Rejected)

        assert dialog not in dialog_mod._OPEN_DIALOGS


class TestClosingDoesNotRepeatItself:
    """The close-time flush re-commits every field; it must not re-ask or poke the OS.

    ``SettingsDialog.done`` flushes the pending values, so a field that was
    already handled on its own trigger is visited again: an unchanged one must
    be a no-op, or every close would repeat a confirmation or an OS write.
    """

    def test_an_unchanged_api_key_does_not_ask_again(self, dialog, monkeypatch):
        asks: list[bool] = []
        monkeypatch.setattr(dialog_mod, "confirm", lambda *_a, **_k: asks.append(True) or False)
        dialog.mode_server.setChecked(True)
        dialog.server_url.setText("http://host")
        dialog.api_key.setText("secret")

        dialog.api_key.editingFinished.emit()
        dialog.done(dialog.DialogCode.Rejected)

        assert asks == [True]  # asked once, on the edit

    def test_a_declined_reminder_is_not_repeated_on_close(self, dialog, monkeypatch):
        asks: list[bool] = []
        dialog.p2p_rendezvous.setText("rdv.example.net")
        monkeypatch.setattr(
            type(dialog),
            "_confirm_rdv_key_update",
            lambda self: asks.append(True) or False,
        )
        dialog.p2p_key.setText("a-different-password-5678")

        dialog.p2p_key.editingFinished.emit()
        dialog.done(dialog.DialogCode.Rejected)

        assert asks == [True]

    def test_an_unchanged_autostart_switch_writes_nothing(self, dialog, fake_autostart):
        dialog.done(dialog.DialogCode.Rejected)

        assert fake_autostart.calls == []

    def test_a_share_check_is_not_started_while_closing(self, dialog, monkeypatch):
        dialog._closing = True
        started: list[bool] = []
        monkeypatch.setattr(dialog._probe, "start", lambda job: started.append(True))
        dialog.mode_server.setChecked(True)
        dialog.server_url.setText("https://host")
        dialog.api_key.setText("key")
        dialog.bucket.setText("another-share")

        dialog._commit_connection()

        assert started == []


class TestSharedInlineErrors:
    """The inline-error widgets come from one module for both consumers."""

    def test_the_wizard_reexports_the_settings_widgets(self):
        from hsync_desktop.widgets import validation
        from hsync_desktop.wizard import widgets

        assert widgets.InlineError is validation.InlineError
        assert widgets.set_field_error is validation.set_field_error


class TestAppearanceRefitsThePage:
    """A theme/font/language change can make the text larger: the page re-fits."""

    def test_an_appearance_commit_schedules_a_refit(self, dialog, qtbot, monkeypatch):
        calls: list[bool] = []
        monkeypatch.setattr(dialog, "_fit_current_tab", lambda: calls.append(True))

        dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData("dark"))
        qtbot.wait(50)

        assert calls

    def test_a_sync_commit_does_not(self, dialog, qtbot, monkeypatch):
        calls: list[bool] = []
        monkeypatch.setattr(dialog, "_fit_current_tab", lambda: calls.append(True))

        dialog.retry_delay.setValue(dialog.retry_delay.value() + 5)
        qtbot.wait(50)

        assert calls == []
