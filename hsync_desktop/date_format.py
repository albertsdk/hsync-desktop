"""Locale-aware date formatting shared by the file panel and the trust store."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QLocale

from hsync_desktop.i18n import get_language, tr

# Locale and month-name caches. format_mtime runs once per Modified cell on
# every rebuild; constructing a QLocale and resolving the month name per cell
# dominated that column. Both caches are keyed by language so a live language
# change is still reflected.
_LOCALE_CACHE: dict[str, QLocale] = {}
_MONTH_NAME_CACHE: dict[tuple[str, int], str] = {}


def _locale_for(language: str) -> QLocale:
    locale = _LOCALE_CACHE.get(language)
    if locale is None:
        locale = _LOCALE_CACHE[language] = QLocale(language)
    return locale


def _short_month_name(language: str, month: int) -> str:
    key = (language, month)
    name = _MONTH_NAME_CACHE.get(key)
    if name is None:
        name = _locale_for(language).monthName(month, QLocale.FormatType.ShortFormat).lower()
        _MONTH_NAME_CACHE[key] = name
    return name


def format_mtime(epoch: float) -> str:
    """Format modification time as locale-aware human-readable string.

    * Today → "oggi 14:30" (or translated equivalent)
    * Yesterday → "ieri 09:15"
    * Other dates → "8 feb 2026 11:00" using locale month abbreviations
    * Time part is always HH:MM in 24-hour format.
    """
    if epoch <= 0:
        return "—"
    dt = datetime.fromtimestamp(epoch)
    now = datetime.now()
    time_str = dt.strftime("%H:%M")

    days_ago = (now.date() - dt.date()).days
    if days_ago == 0:
        return f"{tr('date.today')} {time_str}"
    if days_ago == 1:
        return f"{tr('date.yesterday')} {time_str}"

    # Locale-aware abbreviated month name, resolved through the per-language
    # caches above instead of building a QLocale for every row.
    month = _short_month_name(get_language(), dt.month)
    return f"{dt.day} {month} {dt.year} {time_str}"
