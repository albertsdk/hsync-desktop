# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Internationalization (i18n) module for HSYNC Desktop.

Provides translation support with auto-detection of system language.
Supported languages: English, Italian, German, French, Spanish, Portuguese
(Brazil), Chinese (Simplified), Russian, Dutch, Polish, Japanese.
"""

from __future__ import annotations

import contextlib
import locale
import os
import weakref
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

from hsync_desktop.app_settings import app_settings

# Weak references to the callbacks notified when the language changes. A bound
# method of a QWidget must not keep the Python wrapper alive after Qt destroys
# the C++ object (PySide6 aborts during QCoreApplication teardown).
_language_change_callbacks: list[Callable[[], Callable[[], None] | None]] = []


def _callback_ref(callback: Callable[[], None]) -> Callable[[], Callable[[], None] | None]:
    """Hold *callback* weakly, falling back to a strong holder if unsupported."""
    try:
        return weakref.WeakMethod(callback)  # bound method: follows the owner
    except TypeError:
        try:
            return weakref.ref(callback)  # plain function
        except TypeError:
            return lambda: callback  # non-weakrefable callable: keep it alive


# Language codes
P2PG_EN = "en"
P2PG_IT = "it"
P2PG_DE = "de"
P2PG_FR = "fr"
P2PG_ES = "es"
P2PG_PT = "pt"
P2PG_ZH = "zh"
P2PG_RU = "ru"
P2PG_NL = "nl"
P2PG_PL = "pl"
P2PG_JA = "ja"

# Sentinel stored in ``appearance/language`` meaning "follow the system
# locale" (the default). It is not a language code.
AUTO_LANGUAGE = "auto"

# Supported languages, keyed by code. Listed alphabetically by their endonym so
# the settings combo (which iterates this mapping) reads in alphabetical order.
# Each name is the language's own endonym and is never translated.
SUPPORTED_LANGUAGES = {
    P2PG_DE: "Deutsch",
    P2PG_EN: "English",
    P2PG_ES: "Español",
    P2PG_FR: "Français",
    P2PG_IT: "Italiano",
    P2PG_NL: "Nederlands",
    P2PG_PL: "Polski",
    P2PG_PT: "Português (Brasil)",
    P2PG_RU: "Русский",
    P2PG_ZH: "中文（简体）",
    P2PG_JA: "日本語",
}

# A counted message is stored once per plural category, as ``<key>#<category>``,
# and each locale defines exactly the categories its language distinguishes for
# integers (CLDR). ``tr(key, count=n)`` picks the form.
PLURAL_SEPARATOR = "#"
PLURAL_CATEGORIES: dict[str, tuple[str, ...]] = {
    P2PG_EN: ("one", "other"),
    P2PG_IT: ("one", "other"),
    P2PG_DE: ("one", "other"),
    P2PG_FR: ("one", "other"),
    P2PG_ES: ("one", "other"),
    P2PG_PT: ("one", "other"),
    P2PG_NL: ("one", "other"),
    P2PG_ZH: ("other",),
    P2PG_JA: ("other",),
    P2PG_RU: ("one", "few", "many"),
    P2PG_PL: ("one", "few", "many"),
}

_current_lang: str = P2PG_EN
_translations: dict[str, dict[str, str]] = {}

# Locale variables that speak for the *interface* language, in glibc precedence
# order (``LANGUAGE`` is GNU gettext's list, reported for diagnostics only).
# When the effective locale names a real language the process was told its
# language and the machine-wide configuration below is not consulted. ``C`` and
# ``POSIX`` do not count: launchers that run without a session locale (autostart,
# an IDE, a container, a snap) export ``C.UTF-8`` as a placeholder, and treating
# it as a choice kept the interface in English on a machine configured in another
# language.
_LOCALE_PRECEDENCE = ("LC_ALL", "LC_MESSAGES", "LANG")
_NEUTRAL_LOCALES = ("", "c", "posix")

# Machine-wide locale configuration, read only when the process names no
# language (a stripped or ``C`` environment: ``sudo``, a service, a container,
# autostart, a launcher that drops the environment). systemd keeps it in
# ``/etc/locale.conf``, Debian/Ubuntu in ``/etc/default/locale``; both are
# ``KEY=value`` files.
_SYSTEM_LOCALE_FILES = ("/etc/locale.conf", "/etc/default/locale")
_SYSTEM_LOCALE_KEYS = ("LC_ALL", "LC_MESSAGES", "LANG")


def _language_from_locale(name: str) -> str | None:
    """The supported language code of a POSIX locale name, if any.

    ``it``, ``it_IT``, ``it_IT.UTF-8`` and ``it_IT@euro`` all resolve to ``it``.
    """
    language = name[:2].lower()
    return language if language in SUPPORTED_LANGUAGES else None


def _is_neutral_locale(name: str) -> bool:
    """True for the language-less ``C``/``POSIX`` locale, with or without codeset."""
    return (
        name.split(".", maxsplit=1)[0].split("@", maxsplit=1)[0].strip().lower() in _NEUTRAL_LOCALES
    )


def _process_names_a_language() -> bool:
    """True when the effective process locale is neither unset nor ``C``/``POSIX``.

    The effective locale is the first non-empty of ``LC_ALL``, ``LC_MESSAGES``
    and ``LANG`` (glibc precedence), so ``LC_ALL=C`` overrides a ``LANG=it_IT``.
    ``LANGUAGE`` alone selects no locale and is not consulted.
    """
    for name in _LOCALE_PRECEDENCE:
        value = os.environ.get(name, "")
        if value:
            return not _is_neutral_locale(value)
    return False


def _read_locale_entries(path: str) -> dict[str, str]:
    """The ``KEY=value`` pairs of one machine-wide locale file (empty if unreadable)."""

    entries: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                key, separator, value = line.partition("=")
                if separator:
                    entries[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        return {}
    return entries


def _system_wide_locale() -> str | None:
    """The interface language configured machine-wide, if any.

    Consulted only when the process environment names no language (see
    :func:`_process_names_a_language`): the session locale is missing or ``C``
    (``sudo``, a service, a container, autostart, a launcher that drops the
    environment) while the machine still has its own default. Within a file the
    glibc precedence applies, so ``LC_ALL`` decides when it is set.
    """
    for path in _SYSTEM_LOCALE_FILES:
        entries = _read_locale_entries(path)
        for key in _SYSTEM_LOCALE_KEYS:
            value = entries.get(key, "")
            if value:
                return _language_from_locale(value)
    return None


def _detect_system_language() -> str:
    """Detect the OS language and return a matching supported language code.

    ``QLocale.system()`` is the primary source: unlike Python's ``locale``, it
    resolves the desktop locale even when the C library reports ``("C",
    "UTF-8")`` (e.g. ``LANG=it`` or ``it_IT@euro`` on glibc) and it reads the
    OS locale directly on Windows/macOS. It needs no ``QApplication``. The
    ``locale`` module is the fallback, the machine-wide configuration the
    fallback for a process whose environment names no language (no locale
    variable, or only ``C``/``POSIX``), and English the last resort.
    """
    if not _process_names_a_language():
        machine_wide = _system_wide_locale()
        if machine_wide is not None:
            return machine_wide
    try:
        name = QLocale.system().name()
        if name and name != "C":
            language = _language_from_locale(name)
            if language is not None:
                return language
    except Exception:
        pass
    try:
        lang_code = locale.getlocale()[0] or ""
        language = _language_from_locale(lang_code)
        if language is not None:
            return language
    except Exception:
        pass
    return P2PG_EN


# Qt's own catalogues name Brazilian Portuguese and Simplified Chinese after the
# full locale; every other supported language matches the app code.
_QT_CATALOGUE = {P2PG_PT: "pt_BR", P2PG_ZH: "zh_CN"}

# Installed Qt catalogue. Qt keeps no reference to it, so dropping it here would
# let the garbage collector destroy the translations mid-session.
_qt_translator: QTranslator | None = None


def _qt_translations_dir() -> Path | None:
    """Directory holding Qt's ``qtbase_*.qm`` catalogues, or ``None``.

    ``QLibraryInfo`` reports the path of the Qt this process loaded, which a
    frozen build resolves inside its bundle; the PySide6 package directory and
    the distro path are fallbacks for a platform that reports none.
    """
    candidates: list[Path] = []
    with contextlib.suppress(Exception):
        candidates.append(Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)))
    try:
        import PySide6

        candidates.append(Path(PySide6.__file__).parent / "Qt" / "translations")
    except Exception:
        pass
    candidates.append(Path("/usr/share/qt6/translations"))
    for candidate in candidates:
        if (candidate / "qtbase_en.qm").is_file():
            return candidate
    return None


def _install_qt_translator(lang: str) -> None:
    """Load Qt's own translations so standard dialog buttons follow the language.

    ``OK``/``Cancel``/``Close``/``Yes``/``No`` come from Qt's catalogues, not from
    this module's dictionaries: without the translator every standard button of
    every ``QMessageBox``/``QDialogButtonBox`` stayed English in all languages.
    English needs no catalogue, and a missing one leaves the Qt strings as-is.
    """
    global _qt_translator
    app = QCoreApplication.instance()
    if app is None:
        return
    if _qt_translator is not None:
        app.removeTranslator(_qt_translator)
        _qt_translator = None
    if lang == P2PG_EN:
        return
    directory = _qt_translations_dir()
    if directory is None:
        return
    catalogue = _QT_CATALOGUE.get(lang, lang)
    translator = QTranslator(app)
    if not translator.load(f"qtbase_{catalogue}", str(directory)):
        return
    app.installTranslator(translator)
    _qt_translator = translator


def init_language() -> None:
    """Initialize the language from the saved preference or the system locale.

    The stored value is either :data:`AUTO_LANGUAGE` (the default: follow the
    system locale), a supported code, or an unsupported/absent value (which also
    follows the system locale).
    """
    global _current_lang
    s = app_settings()
    saved = str(s.value("appearance/language", AUTO_LANGUAGE, str))
    _current_lang = saved if saved in SUPPORTED_LANGUAGES else _detect_system_language()
    _install_qt_translator(_current_lang)


def set_language(lang: str) -> None:
    """Persist the language preference and notify the registered callbacks.

    :data:`AUTO_LANGUAGE` keeps following the system locale; the preference is
    stored as-is so it stays dynamic on later launches. Callbacks fire only when
    the effective language actually changes.
    """
    global _current_lang
    if lang != AUTO_LANGUAGE and lang not in SUPPORTED_LANGUAGES:
        return
    resolved = _detect_system_language() if lang == AUTO_LANGUAGE else lang
    app_settings().setValue("appearance/language", lang)
    if resolved == _current_lang:
        return
    _current_lang = resolved
    _install_qt_translator(_current_lang)
    alive: list[Callable[[], Callable[[], None] | None]] = []
    for holder in _language_change_callbacks:
        callback = holder()
        if callback is None:
            continue
        alive.append(holder)
        # One failing callback must not stop the others.
        with contextlib.suppress(Exception):
            callback()
    _language_change_callbacks[:] = alive


def get_language() -> str:
    """Get the current language code."""
    return _current_lang


def system_language_name() -> str:
    """Endonym of the language the automatic preference resolves to.

    Consumer: the Preferences language combo
    (`hsync_desktop/preferences/dialog.py::PreferencesDialog`), so a fresh install reads which
    language the host asked for instead of an opaque "System default".
    """
    return SUPPORTED_LANGUAGES.get(_detect_system_language(), SUPPORTED_LANGUAGES[P2PG_EN])


def auto_entry_label() -> str:
    """Localized label of the automatic entry, naming the language it resolves to."""
    return f"{tr('settings.language_system')} · {system_language_name()}"


def _prune_callback_refs() -> None:
    """Drop holders whose owner has already been collected."""
    _language_change_callbacks[:] = [
        holder for holder in _language_change_callbacks if holder() is not None
    ]


def register_language_callback(callback: Callable[[], None]) -> None:
    """Register a callback to be called when the language changes."""
    _prune_callback_refs()
    for holder in _language_change_callbacks:
        if holder() == callback:
            return
    _language_change_callbacks.append(_callback_ref(callback))


def unregister_language_callback(callback: Callable[[], None]) -> None:
    """Unregister a previously registered language-change callback."""
    _prune_callback_refs()
    _language_change_callbacks[:] = [
        holder for holder in _language_change_callbacks if holder() != callback
    ]


def plural_category(count: int, lang: str) -> str:
    """The CLDR plural category of the integer *count* in *lang*.

    Integer rules only: the Romance "many" category (``1 000 000 de fichiers``)
    is not used.
    """
    n = abs(count)
    if lang in (P2PG_ZH, P2PG_JA):
        return "other"
    if lang in (P2PG_FR, P2PG_PT):
        return "one" if n in (0, 1) else "other"
    if lang in (P2PG_RU, P2PG_PL):
        last, last_two = n % 10, n % 100
        if lang == P2PG_RU and last == 1 and last_two != 11:
            return "one"
        if lang == P2PG_PL and n == 1:
            return "one"
        if 2 <= last <= 4 and not 12 <= last_two <= 14:
            return "few"
        return "many"
    return "one" if n == 1 else "other"


def _lookup(lang: str, key: str, count: int | None) -> str | None:
    entries = _translations.get(lang, {})
    if count is not None:
        form = entries.get(f"{key}{PLURAL_SEPARATOR}{plural_category(count, lang)}")
        if form is not None:
            return form
    return entries.get(key)


def tr(key: str, count: int | None = None) -> str:
    """Translate a key to the current language. Falls back to English.

    With *count* the plural form of that count is chosen (``key#one``,
    ``key#few``, ``key#many``, ``key#other``, per :data:`PLURAL_CATEGORIES`) and
    its ``{count}`` placeholder is filled; a key without plural forms is still
    filled, so a generic renderer can pass the count of any message.
    """
    text = _lookup(_current_lang, key, count)
    if text is None:
        text = _lookup(P2PG_EN, key, count)
    if text is None:
        return key
    return text if count is None else text.replace("{count}", format_count(count))


def trf(key: str, **fields: object) -> str:
    """:func:`tr` with each ``{name}`` placeholder replaced by ``fields[name]``.

    Plain substitution rather than ``str.format``: a translation may contain
    other braces, and a placeholder a translator dropped must not raise.
    """
    text = tr(key)
    for name, value in fields.items():
        text = text.replace(f"{{{name}}}", str(value))
    return text


def locale_for(language: str) -> QLocale:
    """The locale numbers and dates are written in for the app *language*.

    The user's region when its language is the app's (an en_GB desktop keeps its
    own conventions in English), else that language's default conventions: a
    region chosen for another language says nothing about this one.
    """
    system = QLocale.system()
    return system if QLocale(language).language() == system.language() else QLocale(language)


# tr() formats every counted message: resolve the locale once per language.
_COUNT_LOCALES: dict[str, QLocale] = {}


def format_count(count: int) -> str:
    """*count* with the digit grouping of the app language ("1,205", "1.205")."""
    language = _current_lang
    locale = _COUNT_LOCALES.get(language)
    if locale is None:
        locale = _COUNT_LOCALES[language] = locale_for(language)
    return locale.toString(count)


def optional_label(key: str) -> str:
    """The caption of *key* marked as optional, in the language's own form.

    The mark belongs in the caption, which stays visible, never in a placeholder
    that disappears as soon as the user types.
    """
    return tr("common.optional_label").replace("{label}", tr(key))


def count_affixes(key: str, count: int) -> tuple[str, str]:
    """The text before and after ``{count}`` in *key*'s plural form for *count*.

    For a control that shows the number itself (a spin box's prefix/suffix):
    the unit follows the plural rules of the language, and its position too.
    """
    text = _lookup(_current_lang, key, count) or _lookup(P2PG_EN, key, count) or "{count}"
    prefix, _, suffix = text.partition("{count}")
    return prefix, suffix


# ─── Load translations from locale modules ──────────────────────────────────

from hsync_desktop.locales import DE, EN, ES, FR, IT, JA, NL, PL, PT, RU, ZH

_translations = {
    P2PG_EN: EN,
    P2PG_IT: IT,
    P2PG_DE: DE,
    P2PG_FR: FR,
    P2PG_ES: ES,
    P2PG_PT: PT,
    P2PG_ZH: ZH,
    P2PG_RU: RU,
    P2PG_NL: NL,
    P2PG_PL: PL,
    P2PG_JA: JA,
}
