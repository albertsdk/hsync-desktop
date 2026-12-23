# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The share editor and Preferences apply every change as it is made.

There is no OK/Apply pair, so these are the guarantees that replace it: a change
is stored on its own trigger, a value still waiting for its typing pause is
committed when the window closes, a secret is written once per edit (the
credential store is not a keystroke sink), and a value that cannot be applied is
reported inline instead of blocking the form.
"""

from __future__ import annotations

import hsync_desktop.settings.share_editor as dialog_mod
from hsync_desktop.i18n import tr
from hsync_desktop.settings.tab_indices import _ADVANCED_TAB_INDEX


class TestEachChangeCommits:
    def test_a_toggle_is_stored_without_any_button(self, dialog, settings):
        dialog.auto_sync.setChecked(not settings.value("sync/auto_sync", True, bool))

        assert settings.value("sync/auto_sync", None, bool) is dialog.auto_sync.isChecked()
        assert not dialog._closing  # nothing closed the editor

    def test_a_spin_box_is_stored_without_any_button(self, dialog, settings):
        dialog.retry_delay.setValue(42)

        assert settings.value("sync/retry_delay", 0, int) == 42

    def test_showing_the_advanced_options_keeps_the_editor_open(self, dialog):
        """Applying the disclosure must not close the editor."""
        assert not dialog._tabs.isTabVisible(_ADVANCED_TAB_INDEX)

        dialog.set_show_advanced(True)

        assert dialog._tabs.isTabVisible(_ADVANCED_TAB_INDEX)
        # Every revealed control stays usable: the user is here to set them.
        assert dialog.autotune.isEnabled()
        assert not dialog._closing

    def test_each_commit_names_its_area(self, dialog, qtbot):
        seen: list[str] = []
        dialog.settings_applied.connect(seen.append)

        dialog.retry_delay.setValue(dialog.retry_delay.value() + 1)
        dialog.mass_delete_guard.setChecked(not dialog.mass_delete_guard.isChecked())

        assert seen == ["sync", "advanced"]

    def test_each_preference_commit_names_its_area(self, preferences):
        seen: list[str] = []
        preferences.preferences_applied.connect(seen.append)

        preferences.theme_combo.setCurrentIndex(preferences.theme_combo.findData("dark"))
        preferences.notifications_enabled.setChecked(
            not preferences.notifications_enabled.isChecked()
        )

        assert seen == ["appearance", "notifications"]

    def test_each_commit_reports_the_edited_share(self, dialog):
        from tests._helpers import TEST_SHARE_ID

        changed: list[str] = []
        dialog.share_changed.connect(changed.append)

        dialog.retry_delay.setValue(dialog.retry_delay.value() + 1)

        assert changed == [TEST_SHARE_ID]


class TestClosingFinishesTheTyping:
    def test_a_pending_text_value_is_stored_when_the_window_closes(self, dialog, settings):
        dialog.filter_path.setText("photos/2025")

        dialog.close_editor()  # the window closes or another share is selected

        assert settings.value("sync/filter_path", "", str) == "photos/2025"


class TestTextFieldsAreFormatted:
    """A committed text field is stored in its canonical form.

    The widget is normalized too, except that a comma-separated field keeps a
    trailing comma while the user is still adding entries; the stored value
    drops it.
    """

    def test_ntp_hosts_are_trimmed_and_blank_entries_dropped(self, dialog, settings):
        dialog.ntp_hosts.setText("  ntp1.inrim.it , , ntp2.inrim.it:123  ")

        dialog._applier.flush()

        expected = "ntp1.inrim.it, ntp2.inrim.it:123"
        assert dialog.ntp_hosts.text() == expected
        assert settings.value("p2p/ntp_hosts", "", str) == expected

    def test_a_trailing_comma_survives_typing_but_not_storage(self, dialog, settings):
        dialog.ntp_hosts.setText("ntp1.inrim.it, ntp2.inrim.it, ")

        dialog._applier.flush()

        # Keeping the separator lets the next host be typed as a new entry.
        assert dialog.ntp_hosts.text() == "ntp1.inrim.it, ntp2.inrim.it,"
        assert settings.value("p2p/ntp_hosts", "", str) == "ntp1.inrim.it, ntp2.inrim.it"

    def test_ignore_patterns_are_trimmed_and_blank_entries_dropped(self, dialog, settings):
        dialog.ignore_patterns.setText(" *.log , , /build/ ")

        dialog._applier.flush()

        expected = "*.log, /build/"
        assert dialog.ignore_patterns.text() == expected
        assert settings.value("sync/ignore_patterns", "", str) == expected

    def test_a_single_line_text_field_is_trimmed(self, dialog, settings):
        dialog.ca_cert.setText("  /tmp/ca.pem  ")

        dialog._applier.flush()

        assert dialog.ca_cert.text() == "/tmp/ca.pem"
        assert settings.value("connection/ca_cert", "", str) == "/tmp/ca.pem"

    def test_a_secret_field_is_trimmed_too(self, dialog):
        dialog.api_key.setText("  secret  ")

        dialog.api_key.editingFinished.emit()

        assert dialog.api_key.text() == "secret"


class TestUnchangedFieldsAreSkipped:
    """Closing must not rewrite a field whose value is the one already stored.

    The close-time flush visits every ``EDITING`` field; re-writing each one
    meant a QSettings write per field plus, for the secrets, two OS credential
    store round-trips on every close, even with nothing changed. That made the
    window slow to close on Windows, where those are cross-process calls.
    """

    @staticmethod
    def _spy_persist(monkeypatch, dialog) -> list[str]:
        """Record every commit that reached its write step, changed or not."""
        import hsync_desktop.settings.instant_apply as engine

        written: list[str] = []
        original = engine.SettingsApplier._show_error

        def spy(spec, message):
            if not message:
                written.append(spec.area)
            return original(spec, message)

        monkeypatch.setattr(engine.SettingsApplier, "_show_error", staticmethod(spy))
        return written

    def test_an_untouched_dialog_writes_nothing(self, dialog, monkeypatch):
        writes = self._spy_persist(monkeypatch, dialog)
        secrets: list[str] = []
        monkeypatch.setattr(dialog_mod, "store_secret", lambda key, value, **k: secrets.append(key))

        dialog.close_editor()

        assert writes == []
        assert secrets == []

    def test_an_immediate_control_writes_on_its_own_trigger(self, dialog, monkeypatch):
        writes = self._spy_persist(monkeypatch, dialog)

        dialog.retry_delay.setValue(dialog.retry_delay.value() + 5)

        assert writes == ["sync"]
        assert dialog.retry_delay.value() == 10  # the projection's minimum + 5


class TestSecrets:
    def test_the_api_key_is_written_once_per_edit(self, dialog, monkeypatch):
        """``store_secret`` hits the credential store: never on every keystroke."""
        calls: list[str] = []
        real = dialog_mod.store_secret

        def spy(key, value, settings, *, account):
            calls.append(value)
            return real(key, value, settings, account=account)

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

    def test_only_the_appearance_area_is_written(self, preferences, settings):
        from hsync_desktop.i18n import set_language

        before = set(settings.allKeys())

        preferences.lang_combo.setCurrentIndex(preferences.lang_combo.findData("de"))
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

    def test_a_closed_editor_leaves_the_registry(self, dialog):
        assert dialog in dialog_mod._OPEN_EDITORS

        dialog.close_editor()

        assert dialog not in dialog_mod._OPEN_EDITORS

    def test_a_closed_preferences_window_leaves_the_registry(self, preferences):
        import hsync_desktop.preferences.dialog as preferences_mod

        assert preferences in preferences_mod._OPEN_WINDOWS

        preferences.close()

        assert preferences not in preferences_mod._OPEN_WINDOWS


class TestClosingDoesNotRepeatItself:
    """The close-time flush re-commits every field; it must not re-ask or poke the OS.

    ``ShareEditor.close_editor`` flushes the pending values, so a field that was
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
        dialog.close_editor()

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
        dialog.close_editor()

        assert asks == [True]

    def test_an_unchanged_autostart_switch_writes_nothing(self, preferences, fake_autostart):
        preferences.close()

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

    def test_an_appearance_commit_schedules_a_refit(self, preferences, qtbot, monkeypatch):
        calls: list[bool] = []
        monkeypatch.setattr(preferences, "_fit_current_page", lambda: calls.append(True))

        preferences.theme_combo.setCurrentIndex(preferences.theme_combo.findData("dark"))
        qtbot.wait(50)

        assert calls

    def test_a_sync_commit_does_not(self, dialog, qtbot, monkeypatch):
        calls: list[bool] = []
        monkeypatch.setattr(dialog, "_fit_current_tab", lambda: calls.append(True))

        dialog.retry_delay.setValue(dialog.retry_delay.value() + 5)
        qtbot.wait(50)

        assert calls == []
