"""Locale-aware date formatting shared by every surface that shows a moment.

The text is in the app's language and the layout follows the user's region
(date order, separators, 12/24-hour clock) whenever the region's language is
the app's: an Italian desktop shows ``21/12/2026 14:30``, a US one
``12/21/2026 2:30 PM``. With an app language other than the system's, that
language's default conventions apply instead of a region it was not chosen for.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDateTime, QLocale

from hsync_desktop.i18n import get_language, tr

# format_mtime runs once per Modified cell on every rebuild: resolve the locale
# and its format strings once per language, not per cell.
_FORMAT_CACHE: dict[str, tuple[QLocale, str, str]] = {}


def display_locale() -> QLocale:
    """The locale dates are written in (see the module docstring)."""
    return _formats()[0]


def _formats() -> tuple[QLocale, str, str]:
    """``(locale, date format, time format)`` for the current app language."""
    language = get_language()
    cached = _FORMAT_CACHE.get(language)
    if cached is None:
        system = QLocale.system()
        locale = system if QLocale(language).language() == system.language() else QLocale(language)
        date = locale.dateFormat(QLocale.FormatType.ShortFormat)
        # A two-digit year is ambiguous in a file list that spans decades.
        if "yyyy" not in date:
            date = date.replace("yy", "yyyy")
        time = locale.timeFormat(QLocale.FormatType.ShortFormat)
        cached = _FORMAT_CACHE[language] = (locale, date, time)
    return cached


def format_datetime(epoch: float) -> str:
    """Absolute local date and time of *epoch* ("" when unknown)."""
    if epoch <= 0:
        return ""
    locale, date, time = _formats()
    return locale.toString(QDateTime.fromSecsSinceEpoch(int(epoch)), f"{date} {time}")


def format_time(epoch: float) -> str:
    """Local time of day of *epoch* in the region's clock format."""
    locale, _, time = _formats()
    return locale.toString(QDateTime.fromSecsSinceEpoch(int(epoch)).time(), time)


def format_mtime(epoch: float) -> str:
    """Modification-style moment: "today 14:30", "yesterday 9:15" or a full date.

    ``—`` stands for an unknown time.
    """
    if epoch <= 0:
        return "—"
    days_ago = (datetime.now().date() - datetime.fromtimestamp(epoch).date()).days
    if days_ago == 0:
        return f"{tr('date.today')} {format_time(epoch)}"
    if days_ago == 1:
        return f"{tr('date.yesterday')} {format_time(epoch)}"
    return format_datetime(epoch)
