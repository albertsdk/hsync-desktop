# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.icons module."""

import hsync_desktop.icons as icons


class TestConstants:
    """Test module constants."""

    def test_icons_dir_is_path(self):
        """ICONS_DIR should be a Path object."""
        from pathlib import Path

        assert isinstance(icons.ICONS_DIR, Path)


class TestFallbackMap:
    """Test fallback icon mapping."""

    def test_fallback_map_is_dict(self):
        """_FALLBACK_MAP should be a dictionary."""
        assert isinstance(icons._FALLBACK_MAP, dict)

    def test_fallback_map_not_empty(self):
        """_FALLBACK_MAP should contain entries."""
        assert len(icons._FALLBACK_MAP) > 0

    def test_fallback_map_has_network_cloud(self):
        """Should have network-cloud icon mapping."""
        assert "network-cloud" in icons._FALLBACK_MAP

    def test_fallback_map_has_folder(self):
        """Should have folder icon mapping."""
        assert "folder" in icons._FALLBACK_MAP

    def test_fallback_map_has_the_temporary_share_icon(self):
        """The temporary-share glyph ships with the app, not from the system theme."""
        assert icons.TEMPORARY_SHARE_ICON in icons._FALLBACK_MAP
        bundled = icons.ICONS_DIR / icons._FALLBACK_MAP[icons.TEMPORARY_SHARE_ICON]
        assert bundled.exists()

    def test_fallback_map_values_are_strings(self):
        """All fallback map values should be strings (filenames)."""
        for key, value in icons._FALLBACK_MAP.items():
            assert isinstance(value, str), f"Value for {key} is not a string"
            assert value.endswith(".svg"), f"Value for {key} is not an SVG"


class TestIconCache:
    """Test icon cache functionality."""

    def test_icon_cache_is_dict(self):
        """_icon_cache should be a dictionary."""
        assert isinstance(icons._icon_cache, dict)

    def test_clear_icon_cache_callable(self):
        """clear_icon_cache should be callable and work."""
        # Just verify it's callable and doesn't raise
        icons.clear_icon_cache()


class TestIconFunctions:
    """Test icon-related functions."""

    def test_clear_icon_cache_function_exists(self):
        """clear_icon_cache function should exist."""
        assert callable(icons.clear_icon_cache)

    def test_icon_function_exists(self):
        """icon function should exist."""
        assert callable(icons.icon)


class TestThemeDetection:
    """Test theme detection functions."""

    def test_is_dark_theme_function_exists(self):
        """_is_dark_theme function should exist."""
        assert callable(icons._is_dark_theme)

    def test_has_icon_theme_function_exists(self):
        """_has_icon_theme function should exist."""
        assert callable(icons._has_icon_theme)


class TestLoadThemedSvg:
    """Test SVG loading function."""

    def test_load_themed_svg_function_exists(self):
        """_load_themed_svg function should exist."""
        assert callable(icons._load_themed_svg)


class TestWizardModeIcons:
    """The four wizard modes use registered, loadable bundled icons."""

    def test_mode_icons_are_registered(self):
        from hsync_desktop.wizard.pages.mode import _MODE_ICONS

        assert set(_MODE_ICONS.values()) <= set(icons._FALLBACK_MAP)

    def test_mode_icons_load(self, qapp):
        from hsync_desktop.wizard.pages.mode import _MODE_ICONS

        for name in set(_MODE_ICONS.values()):
            assert not icons.icon(name).isNull(), name


class TestHelpIcon:
    """The contextual help affordance has a registered, loadable bundled icon."""

    def test_the_help_icon_is_registered(self):
        assert icons._FALLBACK_MAP.get("help-about") == "help-about.svg"

    def test_the_help_icon_loads(self, qapp):
        assert not icons.icon("help-about").isNull()


class TestActionBarCompareIcon:
    """The compare action uses a refresh icon: a magnifier reads as "search"."""

    def test_the_compare_icon_is_registered(self):
        assert "view-refresh" in icons._FALLBACK_MAP

    def test_the_compare_icon_loads(self, qapp):
        assert not icons.icon("view-refresh").isNull()


def _first_opaque_color(qicon, size: int = 24) -> str:
    from PySide6.QtCore import QSize

    image = qicon.pixmap(QSize(size, size)).toImage()
    for x in range(size):
        for y in range(size):
            color = image.pixelColor(x, y)
            if color.alpha() == 255:
                return color.name()
    raise AssertionError("the icon rendered no opaque pixel")


class TestLiveThemeSwitch:
    """An icon already handed to a widget follows a later theme switch."""

    def test_the_same_icon_redraws_in_the_new_theme(self, qapp, monkeypatch):
        icons.clear_icon_cache()
        monkeypatch.setattr(icons, "_is_dark_theme", lambda: False)
        held = icons.icon("go-next")
        assert _first_opaque_color(held) == icons.THEME_ICON_COLOR_LIGHT
        monkeypatch.setattr(icons, "_is_dark_theme", lambda: True)
        assert _first_opaque_color(held) == icons.THEME_ICON_COLOR_DARK

    def test_a_custom_colour_ignores_the_theme(self, qapp, monkeypatch):
        icons.clear_icon_cache()
        monkeypatch.setattr(icons, "_is_dark_theme", lambda: True)
        assert _first_opaque_color(icons.themed_icon("go-next", "#ff0000")) == "#ff0000"


class TestDisabledActionButtons:
    """A disabled Start/Stop/Compare button has the theme's face, so its glyph
    must follow the theme instead of a fixed dark grey."""

    def test_a_disabled_action_button_uses_the_dark_theme_colour(self, window, monkeypatch):
        icons.clear_icon_cache()
        monkeypatch.setattr(icons, "_is_dark_theme", lambda: True)
        for button in (window._btn_start, window._btn_stop, window._btn_preview_changes):
            button.setEnabled(False)
        window._apply_button_styles()
        for button in (window._btn_start, window._btn_stop, window._btn_preview_changes):
            assert _first_opaque_color(button.icon()) == icons.THEME_ICON_COLOR_DARK

    def test_an_enabled_action_button_keeps_its_white_glyph(self, window, monkeypatch):
        icons.clear_icon_cache()
        monkeypatch.setattr(icons, "_is_dark_theme", lambda: False)
        window._btn_start.setEnabled(True)
        window._apply_button_styles()
        assert _first_opaque_color(window._btn_start.icon()) == "#ffffff"
