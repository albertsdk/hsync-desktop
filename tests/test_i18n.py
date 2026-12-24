# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.i18n module."""

import pytest
from PySide6.QtWidgets import QDialogButtonBox

import hsync_desktop.config as config
import hsync_desktop.i18n as i18n


def _fake_qlocale(monkeypatch, name: str):
    """Replace ``QLocale`` with a stub reporting *name* as the system locale."""

    class _FakeQ:
        _locale_name = ""

        @classmethod
        def system(cls):
            return cls

        @classmethod
        def name(cls):
            return cls._locale_name

    _FakeQ._locale_name = name
    monkeypatch.setattr(i18n, "QLocale", _FakeQ)


class TestConstants:
    """Test module constants."""

    def test_settings_org(self):
        assert config.SETTINGS_ORG == "HSYNC"

    def test_settings_app(self):
        assert config.SETTINGS_APP == "HSYNCDesktop"

    def test_language_codes(self):
        assert i18n.P2PG_EN == "en"
        assert i18n.P2PG_IT == "it"
        assert i18n.P2PG_DE == "de"
        assert i18n.P2PG_FR == "fr"
        assert i18n.P2PG_ES == "es"
        assert i18n.P2PG_PT == "pt"
        assert i18n.P2PG_ZH == "zh"
        assert i18n.P2PG_RU == "ru"
        assert i18n.P2PG_NL == "nl"
        assert i18n.P2PG_PL == "pl"
        assert i18n.P2PG_JA == "ja"

    def test_supported_languages(self):
        expected = {
            "en": "English",
            "it": "Italiano",
            "de": "Deutsch",
            "fr": "Français",
            "es": "Español",
            "pt": "Português (Brasil)",
            "zh": "中文（简体）",
            "ru": "Русский",
            "nl": "Nederlands",
            "pl": "Polski",
            "ja": "日本語",
        }
        assert expected == i18n.SUPPORTED_LANGUAGES


class TestDetectSystemLanguage:
    """System-language detection resolves Qt first, Python's locale second."""

    @pytest.fixture(autouse=True)
    def _process_locale(self, monkeypatch):
        """Pin a process locale: these tests cover the process-level sources.

        A locale variable present is what keeps the machine-wide fallback out of
        the way (see ``TestSystemWideLocaleFallback``), so the assertions do not
        depend on the locale of the machine running the suite.
        """
        monkeypatch.setenv("LANG", "it_IT.UTF-8")

    def test_region_qualified_qlocale_resolves_to_its_base_code(self, monkeypatch):
        for locale_name, expected in [
            ("pt_BR", i18n.P2PG_PT),
            ("zh_CN", i18n.P2PG_ZH),
            ("ru_RU", i18n.P2PG_RU),
            ("nl_NL", i18n.P2PG_NL),
            ("pl_PL", i18n.P2PG_PL),
            ("ja_JP", i18n.P2PG_JA),
            ("it_IT", i18n.P2PG_IT),
        ]:
            _fake_qlocale(monkeypatch, locale_name)
            monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("C", "UTF-8"))
            assert i18n._detect_system_language() == expected

    def test_qt_locale_wins_over_the_c_locale(self, monkeypatch):
        # glibc reports LANG=it / it_IT@euro / ISO-8859-1 locales as
        # ("C", "UTF-8") before setlocale: Qt still resolves the real locale,
        # and that must win instead of falling back to English.
        _fake_qlocale(monkeypatch, "it_IT")
        monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("C", "UTF-8"))
        assert i18n._detect_system_language() == i18n.P2PG_IT

    def test_unsupported_qlocale_falls_back_to_python_locale(self, monkeypatch):
        _fake_qlocale(monkeypatch, "gsw_CH")
        monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("fr_FR", "UTF-8"))
        assert i18n._detect_system_language() == i18n.P2PG_FR

    def test_c_environment_falls_back_to_english(self, monkeypatch):
        _fake_qlocale(monkeypatch, "C")
        monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("C", "UTF-8"))
        assert i18n._detect_system_language() == i18n.P2PG_EN

    def test_unsupported_system_language_falls_back_to_english(self, monkeypatch):
        _fake_qlocale(monkeypatch, "C")
        monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("xx_XX", "UTF-8"))
        assert i18n._detect_system_language() == i18n.P2PG_EN


class TestSystemWideLocaleFallback:
    """A process started without a locale variable still has the machine's.

    ``sudo``, a service, a container or a launcher that drops the environment
    leaves Qt and Python on ``C``. Reading the machine-wide configuration is what
    keeps such a start in the user's language instead of silently falling back to
    English (the shipped build showed an English wizard on an ``it_IT.UTF-8``
    machine).
    """

    @staticmethod
    def _no_process_locale(monkeypatch):
        for name in (*i18n._LOCALE_PRECEDENCE, "LANGUAGE"):
            monkeypatch.delenv(name, raising=False)

    @staticmethod
    def _c_locale(monkeypatch):
        """A stripped environment: both process-level sources report ``C``."""
        _fake_qlocale(monkeypatch, "C")
        monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("C", "UTF-8"))

    @staticmethod
    def _locale_files(monkeypatch, *contents: str, tmp_path):
        """Point the machine-wide lookup at temp files, in order."""
        paths = []
        for index, content in enumerate(contents):
            path = tmp_path / f"locale{index}.conf"
            path.write_text(content, encoding="utf-8")
            paths.append(str(path))
        monkeypatch.setattr(i18n, "_SYSTEM_LOCALE_FILES", tuple(paths))

    def test_no_locale_variable_uses_the_machine_wide_language(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(monkeypatch, "LANG=it_IT.UTF-8\n", tmp_path=tmp_path)

        assert i18n._detect_system_language() == i18n.P2PG_IT

    def test_a_quoted_value_is_read(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(monkeypatch, 'LANG="de_DE.UTF-8"\n', tmp_path=tmp_path)

        assert i18n._detect_system_language() == i18n.P2PG_DE

    def test_lc_all_decides_over_lang(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(monkeypatch, "LANG=it_IT.UTF-8\nLC_ALL=fr_FR.UTF-8\n", tmp_path=tmp_path)

        assert i18n._detect_system_language() == i18n.P2PG_FR

    def test_an_empty_override_falls_through_to_the_next_key(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(
            monkeypatch,
            "LC_ALL=\nLC_MESSAGES=pt_BR.UTF-8\nLANG=it_IT.UTF-8\n",
            tmp_path=tmp_path,
        )

        assert i18n._detect_system_language() == i18n.P2PG_PT

    def test_the_first_file_with_a_locale_decides(self, monkeypatch, tmp_path):
        # systemd's /etc/locale.conf comes before Debian's /etc/default/locale.
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(
            monkeypatch, "LANG=de_DE.UTF-8\n", "LANG=it_IT.UTF-8\n", tmp_path=tmp_path
        )

        assert i18n._detect_system_language() == i18n.P2PG_DE

    def test_a_missing_file_falls_through_to_the_next_one(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(monkeypatch, "LANG=it_IT.UTF-8\n", tmp_path=tmp_path)
        monkeypatch.setattr(
            i18n,
            "_SYSTEM_LOCALE_FILES",
            (str(tmp_path / "absent.conf"), *i18n._SYSTEM_LOCALE_FILES),
        )

        assert i18n._detect_system_language() == i18n.P2PG_IT

    def test_no_machine_wide_locale_at_all_falls_back_to_english(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        monkeypatch.setattr(i18n, "_SYSTEM_LOCALE_FILES", (str(tmp_path / "absent.conf"),))

        assert i18n._detect_system_language() == i18n.P2PG_EN

    def test_an_unsupported_machine_wide_language_falls_back_to_english(
        self, monkeypatch, tmp_path
    ):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(monkeypatch, "LANG=sv_SE.UTF-8\n", tmp_path=tmp_path)

        assert i18n._detect_system_language() == i18n.P2PG_EN

    @pytest.mark.parametrize("placeholder", ["C", "C.UTF-8", "POSIX", "c.utf8", ""])
    def test_a_neutral_process_locale_defers_to_the_machine_wide_one(
        self, monkeypatch, tmp_path, placeholder
    ):
        # Autostart, an IDE, a container or a snap export ``C.UTF-8`` as a
        # placeholder, not as a request for English: the machine's language wins.
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(monkeypatch, "LANG=it_IT.UTF-8\n", tmp_path=tmp_path)
        monkeypatch.setenv("LANG", placeholder)
        monkeypatch.setenv("LC_ALL", "C")

        assert i18n._detect_system_language() == i18n.P2PG_IT

    def test_a_neutral_locale_with_no_machine_wide_one_stays_english(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        monkeypatch.setattr(i18n, "_SYSTEM_LOCALE_FILES", (str(tmp_path / "absent.conf"),))
        monkeypatch.setenv("LC_ALL", "C")

        assert i18n._detect_system_language() == i18n.P2PG_EN

    def test_lc_all_overrides_lang_as_in_glibc(self, monkeypatch, tmp_path):
        # ``LC_ALL=C`` makes the effective locale ``C`` whatever ``LANG`` says, so
        # the process names no language and the machine-wide one decides.
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(monkeypatch, "LANG=it_IT.UTF-8\n", tmp_path=tmp_path)
        monkeypatch.setenv("LC_ALL", "C")
        monkeypatch.setenv("LANG", "de_DE.UTF-8")

        assert i18n._detect_system_language() == i18n.P2PG_IT

    def test_a_real_lang_keeps_the_machine_wide_one_out(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        _fake_qlocale(monkeypatch, "de_DE")
        monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("de_DE", "UTF-8"))
        self._locale_files(monkeypatch, "LANG=it_IT.UTF-8\n", tmp_path=tmp_path)
        monkeypatch.setenv("LANG", "de_DE.UTF-8")

        assert i18n._detect_system_language() == i18n.P2PG_DE

    def test_language_alone_names_no_locale(self, monkeypatch, tmp_path):
        self._no_process_locale(monkeypatch)
        self._c_locale(monkeypatch)
        self._locale_files(monkeypatch, "LANG=it_IT.UTF-8\n", tmp_path=tmp_path)
        monkeypatch.setenv("LANGUAGE", "de")

        assert i18n._detect_system_language() == i18n.P2PG_IT

    @pytest.mark.parametrize(
        ("name", "neutral"),
        [
            ("C", True),
            ("C.UTF-8", True),
            ("POSIX", True),
            ("", True),
            ("it_IT.UTF-8", False),
            ("it", False),
            ("C_IT", False),
        ],
    )
    def test_neutral_locale_names(self, name, neutral):
        assert i18n._is_neutral_locale(name) is neutral

    def test_a_process_locale_still_wins_over_the_machine_wide_one(self, monkeypatch, tmp_path):
        _fake_qlocale(monkeypatch, "de_DE")
        monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("de_DE", "UTF-8"))
        self._locale_files(monkeypatch, "LANG=it_IT.UTF-8\n", tmp_path=tmp_path)
        monkeypatch.setenv("LANG", "de_DE.UTF-8")

        assert i18n._detect_system_language() == i18n.P2PG_DE


class TestSettingsSandbox:
    """The suite never reaches the developer's real settings file."""

    def test_the_store_the_app_opens_lives_in_the_sandbox(self):
        """An app module nobody patched in this test opens the sandbox store."""
        import os

        from hsync_desktop.app_settings import app_settings
        from tests.conftest import _SETTINGS_SANDBOX

        store = app_settings()

        # ``normcase`` folds the separators and the case Windows tolerates, and
        # unlike ``realpath`` it never touches the filesystem: the store file is
        # created lazily, and Windows short names (``RUNNER~1``) resolve only for
        # an existing path.
        assert os.path.normcase(store.fileName()).startswith(
            os.path.normcase(_SETTINGS_SANDBOX.name)
        )

    def test_an_app_module_import_is_wrapped_by_the_sandboxing_loader(self):
        """The finder wraps every app-module import, a mid-test one included."""
        import sys

        import hsync_desktop
        from tests import conftest

        finder = next(
            finder for finder in sys.meta_path if isinstance(finder, conftest._SandboxingFinder)
        )
        spec = finder.find_spec("hsync_desktop.sync_stamp", list(hsync_desktop.__path__))

        assert isinstance(spec.loader, conftest._SandboxingLoader)

    def test_the_loader_sandboxes_a_module_after_its_body_has_run(self):
        """A module imported inside a test body cannot keep Qt's native class."""
        import types

        from tests import conftest

        class _Loader:
            def exec_module(self, module):
                module.QSettings = conftest._NATIVE_QSETTINGS

        module = types.ModuleType("hsync_desktop.probe")
        conftest._SandboxingLoader(_Loader()).exec_module(module)

        assert module.QSettings is conftest._sandbox_settings

    def test_no_app_module_still_opens_the_native_store(self):
        """The native backend is unreachable: ``setPath`` does not cover it.

        It maps to CFPreferences on macOS and to the registry on Windows, so a
        module keeping it would write the developer's real settings there.
        """
        import sys

        from tests.conftest import _NATIVE_QSETTINGS

        leaked = sorted(
            name
            for name, module in sys.modules.items()
            if (name == "hsync_desktop" or name.startswith("hsync_desktop."))
            and getattr(module, "QSettings", None) is _NATIVE_QSETTINGS
        )

        assert leaked == []


class TestTranslations:
    """Test translation functionality."""

    def test_translations_loaded(self):
        """Verify translations are loaded for all supported languages."""
        assert i18n.P2PG_EN in i18n._translations
        assert i18n.P2PG_IT in i18n._translations
        assert i18n.P2PG_DE in i18n._translations
        assert i18n.P2PG_FR in i18n._translations
        assert i18n.P2PG_ES in i18n._translations
        assert i18n.P2PG_PT in i18n._translations
        assert i18n.P2PG_ZH in i18n._translations
        assert i18n.P2PG_RU in i18n._translations
        assert i18n.P2PG_NL in i18n._translations
        assert i18n.P2PG_PL in i18n._translations
        assert i18n.P2PG_JA in i18n._translations

    def test_every_supported_language_has_a_loaded_translation(self):
        for lang in i18n.SUPPORTED_LANGUAGES:
            assert lang in i18n._translations, lang

    def test_english_translations_not_empty(self):
        """English translations should not be empty."""
        en_dict = i18n._translations.get(i18n.P2PG_EN, {})
        assert len(en_dict) > 0


class TestTranslateFunction:
    """Test tr() function."""

    def test_tr_returns_key_if_not_found(self):
        """Unknown keys should return the key itself."""
        result = i18n.tr("nonexistent.key")
        assert result == "nonexistent.key"

    def test_tr_known_key(self):
        """Known keys should return translation."""
        # This key should exist in en.py
        result = i18n.tr("app.name")
        assert result == "HSYNC Desktop"

    def test_a_count_fills_a_message_without_plural_forms(self):
        assert i18n.tr("roster.more", 3) == "… and 3 more"


class TestPlurals:
    """``tr(key, count)`` picks the CLDR plural form of the count."""

    @pytest.mark.parametrize(
        ("lang", "expected"),
        [
            ("en", {0: "other", 1: "one", 2: "other", 21: "other"}),
            ("it", {0: "other", 1: "one", 2: "other"}),
            ("fr", {0: "one", 1: "one", 2: "other"}),
            ("pt", {0: "one", 1: "one", 2: "other"}),
            ("ja", {0: "other", 1: "other", 2: "other"}),
            ("zh", {1: "other", 5: "other"}),
            (
                "ru",
                {
                    1: "one",
                    2: "few",
                    4: "few",
                    5: "many",
                    11: "many",
                    12: "many",
                    21: "one",
                    22: "few",
                    25: "many",
                    111: "many",
                    0: "many",
                },
            ),
            (
                "pl",
                {
                    1: "one",
                    2: "few",
                    4: "few",
                    5: "many",
                    12: "many",
                    21: "many",
                    22: "few",
                    0: "many",
                },
            ),
        ],
    )
    def test_categories_follow_cldr(self, lang, expected):
        for count, category in expected.items():
            assert i18n.plural_category(count, lang) == category, (lang, count)

    def test_every_language_uses_only_its_categories(self):
        for lang in i18n.SUPPORTED_LANGUAGES:
            used = {i18n.plural_category(n, lang) for n in range(0, 200)}
            assert used == set(i18n.PLURAL_CATEGORIES[lang]), lang

    def test_one_connected_reads_in_the_singular(self, monkeypatch):
        monkeypatch.setattr(i18n, "_current_lang", i18n.P2PG_IT)
        assert i18n.tr("temporary.banner.participants", 1) == "1 connesso"
        assert i18n.tr("temporary.banner.participants", 2) == "2 connessi"

    def test_russian_and_polish_have_three_forms(self, monkeypatch):
        monkeypatch.setattr(i18n, "_current_lang", i18n.P2PG_RU)
        assert i18n.tr("folder.items", 1) == "1 элемент"
        assert i18n.tr("folder.items", 3) == "3 элемента"
        assert i18n.tr("folder.items", 5) == "5 элементов"
        assert i18n.tr("folder.items", 21) == "21 элемент"
        monkeypatch.setattr(i18n, "_current_lang", i18n.P2PG_PL)
        assert i18n.tr("folder.items", 1) == "1 element"
        assert i18n.tr("folder.items", 22) == "22 elementy"
        assert i18n.tr("folder.items", 21) == "21 elementów"

    def test_a_language_with_one_wording_keeps_the_plain_message(self, monkeypatch):
        monkeypatch.setattr(i18n, "_current_lang", i18n.P2PG_JA)
        assert i18n.tr("folder.items", 1) == i18n.tr("folder.items", 2).replace("2", "1")

    def test_english_needs_the_count_for_a_counted_message(self):
        """Without a count a counted message has no form: the bare key shows the bug."""
        assert i18n.tr("folder.items") == "folder.items"
        assert i18n.tr("folder.items", 1) == "1 item"


class TestCallbacks:
    """Test callback registration."""

    def test_register_language_callback(self):
        """Should be able to register a callback."""
        callback_called = []

        def my_callback():
            callback_called.append(True)

        i18n.register_language_callback(my_callback)
        try:
            assert any(holder() is my_callback for holder in i18n._language_change_callbacks)
        finally:
            i18n.unregister_language_callback(my_callback)

    def test_a_callback_does_not_keep_its_owner_alive(self):
        """A registered QWidget bound method must not pin its Python wrapper."""
        import gc
        import weakref

        class _Owner:
            def callback(self) -> None:
                pass

        owner = _Owner()
        owner_ref = weakref.ref(owner)
        i18n.register_language_callback(owner.callback)
        del owner
        gc.collect()
        assert owner_ref() is None


class TestLanguageFunctions:
    """Test language get/set functions."""

    def test_get_language_returns_string(self):
        """get_language should return a string."""
        result = i18n.get_language()
        assert isinstance(result, str)

    def test_get_language_returns_supported(self):
        """get_language should return a supported language code."""
        result = i18n.get_language()
        assert result in i18n.SUPPORTED_LANGUAGES


class TestAutoLanguage:
    """The default preference follows the system locale ("auto")."""

    @staticmethod
    def _store(monkeypatch, values):
        data = dict(values)

        class _S:
            def value(self, key, default=None, type_=None):
                return data.get(key, default)

            def setValue(self, key, value):
                data[key] = value

            def contains(self, key):
                return key in data

        monkeypatch.setattr(i18n, "app_settings", lambda *a, **k: _S())
        return data

    @staticmethod
    def _hold_current(monkeypatch):
        # ``init_language``/``set_language`` mutate the module global; snapshot
        # it so monkeypatch restores it for the other tests.
        monkeypatch.setattr(i18n, "_current_lang", i18n.get_language())

    def test_auto_sentinel(self):
        assert i18n.AUTO_LANGUAGE == "auto"

    def test_missing_preference_follows_the_system(self, monkeypatch):
        self._store(monkeypatch, {})
        monkeypatch.setattr(i18n, "_detect_system_language", lambda: "it")
        self._hold_current(monkeypatch)

        i18n.init_language()

        assert i18n.get_language() == "it"

    def test_auto_preference_follows_the_system(self, monkeypatch):
        self._store(monkeypatch, {"appearance/language": "auto"})
        monkeypatch.setattr(i18n, "_detect_system_language", lambda: "it")
        self._hold_current(monkeypatch)

        i18n.init_language()

        assert i18n.get_language() == "it"

    def test_unsupported_preference_follows_the_system(self, monkeypatch):
        self._store(monkeypatch, {"appearance/language": "xx"})
        monkeypatch.setattr(i18n, "_detect_system_language", lambda: "it")
        self._hold_current(monkeypatch)

        i18n.init_language()

        assert i18n.get_language() == "it"

    def test_explicit_preference_wins_over_the_system(self, monkeypatch):
        self._store(monkeypatch, {"appearance/language": "fr"})
        monkeypatch.setattr(i18n, "_detect_system_language", lambda: "it")
        self._hold_current(monkeypatch)

        i18n.init_language()

        assert i18n.get_language() == "fr"

    def test_set_language_auto_resolves_and_persists(self, monkeypatch):
        data = self._store(monkeypatch, {"appearance/language": "fr"})
        monkeypatch.setattr(i18n, "_detect_system_language", lambda: "it")
        monkeypatch.setattr(i18n, "_current_lang", "fr")

        i18n.set_language("auto")

        assert i18n.get_language() == "it"
        assert data["appearance/language"] == "auto"

    def test_set_language_persists_an_explicit_choice(self, monkeypatch):
        data = self._store(monkeypatch, {"appearance/language": "auto"})
        monkeypatch.setattr(i18n, "_detect_system_language", lambda: "it")
        monkeypatch.setattr(i18n, "_current_lang", "it")

        i18n.set_language("fr")

        assert i18n.get_language() == "fr"
        assert data["appearance/language"] == "fr"


class TestAutomaticEntryLabel:
    """The automatic language entry names the language it resolves to."""

    def test_it_names_the_language_the_host_speaks(self, monkeypatch):
        monkeypatch.setattr(i18n, "_detect_system_language", lambda: "it")

        assert i18n.auto_entry_label() == (
            f"{i18n.tr('settings.language_system')} · {i18n.SUPPORTED_LANGUAGES['it']}"
        )

    def test_a_host_language_the_app_lacks_names_english(self, monkeypatch):
        monkeypatch.setattr(i18n, "_detect_system_language", lambda: "sv")

        assert i18n.system_language_name() == i18n.SUPPORTED_LANGUAGES[i18n.P2PG_EN]


class TestQtTranslator:
    """Qt's own catalogues localize the standard dialog buttons.

    The app's dictionaries never reach ``OK``/``Cancel``/``Close``/``Yes``/``No``:
    Qt renders those from ``qtbase_<locale>.qm``, so the app installs a
    ``QTranslator`` alongside its own language switch.
    """

    def test_the_catalogue_directory_holds_the_supported_languages(self):
        directory = i18n._qt_translations_dir()
        assert directory is not None
        for catalogue in ("it", "de", "fr", "es", "ja", "nl", "pl", "pt_BR", "ru", "zh_CN"):
            assert (directory / f"qtbase_{catalogue}.qm").is_file(), catalogue

    def test_italian_translates_the_standard_buttons(self, qapp):
        i18n._install_qt_translator("it")
        try:
            box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
            assert box.button(QDialogButtonBox.StandardButton.Cancel).text() == "Annulla"
        finally:
            i18n._install_qt_translator("en")

    def test_english_leaves_qt_s_own_labels(self, qapp):
        i18n._install_qt_translator("en")
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        assert box.button(QDialogButtonBox.StandardButton.Cancel).text() == "Cancel"

    def test_switching_language_replaces_the_catalogue(self, qapp):
        i18n._install_qt_translator("it")
        i18n._install_qt_translator("de")
        try:
            box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
            assert box.button(QDialogButtonBox.StandardButton.Cancel).text() == "Abbrechen"
        finally:
            i18n._install_qt_translator("en")


class TestCountAffixes:
    """A spin box unit follows the plural rules of the language."""

    def test_english_unit(self, monkeypatch):
        monkeypatch.setattr(i18n, "_current_lang", "en")
        assert i18n.count_affixes("settings.trash_retention_days", 1) == ("", " day")
        assert i18n.count_affixes("settings.trash_retention_days", 2) == ("", " days")

    def test_russian_has_three_forms(self, monkeypatch):
        monkeypatch.setattr(i18n, "_current_lang", "ru")
        suffixes = [i18n.count_affixes("settings.trash_retention_days", n)[1] for n in (1, 3, 5)]
        assert suffixes == [" день", " дня", " дней"]

    def test_missing_key_leaves_the_number_alone(self, monkeypatch):
        monkeypatch.setattr(i18n, "_current_lang", "en")
        assert i18n.count_affixes("no.such.key", 4) == ("", "")


class TestCountFormatting:
    """Counts follow the digit grouping of the app language and region."""

    @pytest.fixture
    def region(self, monkeypatch):
        from PySide6.QtCore import QLocale

        def _set(system: str, language: str) -> None:
            monkeypatch.setattr(i18n.QLocale, "system", staticmethod(lambda: QLocale(system)))
            monkeypatch.setattr(i18n, "_current_lang", language)
            monkeypatch.setattr(i18n, "_COUNT_LOCALES", {})

        return _set

    def test_english_groups_thousands_with_a_comma(self, region):
        region("en_US", "en")
        assert i18n.format_count(1205) == "1,205"

    def test_italian_groups_thousands_with_a_dot(self, region):
        region("it_IT", "it")
        # CLDR: Italian groups from five digits on.
        assert i18n.format_count(12050) == "12.050"
        assert i18n.format_count(1205) == "1205"

    def test_a_counted_message_is_filled_with_the_grouped_number(self, region):
        region("en_US", "en")
        assert "1,205" in i18n.tr("preview_summary.more_items", 1205)

    def test_small_counts_are_unchanged(self, region):
        region("en_US", "en")
        assert i18n.format_count(7) == "7"


class TestOptionalLabel:
    def test_marks_the_caption_in_the_language_form(self, monkeypatch):
        monkeypatch.setattr(i18n, "_current_lang", i18n.P2PG_EN)
        assert i18n.optional_label("settings.p2p_key") == "Shared password (optional)"

    def test_japanese_uses_full_width_brackets_without_a_space(self, monkeypatch):
        monkeypatch.setattr(i18n, "_current_lang", i18n.P2PG_JA)
        assert i18n.optional_label("settings.p2p_key") == "共有パスワード（任意）"


class TestTrf:
    def test_fills_named_placeholders(self):
        i18n.set_language("en")
        assert i18n.trf("ctx.error_open", error="boom") == "Cannot open file: boom"

    def test_ignores_fields_the_text_does_not_use(self):
        i18n.set_language("en")
        assert i18n.trf("ctx.error_title", unused="x") == i18n.tr("ctx.error_title")
