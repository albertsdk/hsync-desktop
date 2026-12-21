# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.date_format."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QLocale

import hsync_desktop.date_format as date_format
from hsync_desktop.i18n import tr


@pytest.fixture
def region(monkeypatch):
    """Pin the system region and the app language; clear the format cache."""

    def _set(system: str, language: str) -> None:
        monkeypatch.setattr(date_format, "_FORMAT_CACHE", {})
        monkeypatch.setattr(date_format.QLocale, "system", staticmethod(lambda: QLocale(system)))
        monkeypatch.setattr(date_format, "get_language", lambda: language)

    return _set


def _epoch(year: int, month: int, day: int, hour: int, minute: int) -> float:
    return datetime(year, month, day, hour, minute).timestamp()


def test_us_region_uses_its_order_and_twelve_hour_clock(region):
    region("en_US", "en")
    text = date_format.format_datetime(_epoch(2024, 3, 9, 14, 5))
    assert text.startswith("3/9/2024")
    assert "2:05" in text and "PM" in text.upper()


def test_italian_region_uses_day_first_and_24_hours(region):
    region("it_IT", "it")
    assert date_format.format_datetime(_epoch(2024, 3, 9, 14, 5)) == "09/03/2024 14:05"


def test_british_region_keeps_its_own_order_in_english(region):
    region("en_GB", "en")
    assert date_format.format_datetime(_epoch(2024, 3, 9, 14, 5)).startswith("09/03/2024")


def test_another_app_language_uses_that_language_conventions(region):
    region("en_US", "de")
    assert date_format.format_datetime(_epoch(2024, 3, 9, 14, 5)) == "09.03.2024 14:05"


def test_two_digit_years_are_widened(region):
    region("en_US", "en")
    assert "2024" in date_format.format_datetime(_epoch(2024, 3, 9, 14, 5))


def test_today_and_yesterday_keep_their_words(region):
    region("it_IT", "en")
    now = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    assert date_format.format_mtime(now.timestamp()).startswith(tr("date.today"))
    yesterday = now - timedelta(days=1)
    assert date_format.format_mtime(yesterday.timestamp()).startswith(tr("date.yesterday"))


def test_unknown_moment(region):
    region("it_IT", "it")
    assert date_format.format_mtime(0) == "—"
    assert date_format.format_datetime(0) == ""
