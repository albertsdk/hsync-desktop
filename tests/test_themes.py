# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.themes module."""

import re

import pytest
from PySide6.QtGui import QColor

import hsync_desktop.themes as themes


def _relative_luminance(color: QColor) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (
        0.2126 * channel(color.red())
        + 0.7152 * channel(color.green())
        + 0.0722 * channel(color.blue())
    )


def _contrast_ratio(first: QColor, second: QColor) -> float:
    light = max(_relative_luminance(first), _relative_luminance(second))
    dark = min(_relative_luminance(first), _relative_luminance(second))
    return (light + 0.05) / (dark + 0.05)


def _group_box_border(qss: str) -> str:
    """Return the ``QGroupBox`` frame colour from *qss* (lowercase hex)."""
    rule = re.search(r"QGroupBox \{[^}]*\}", qss)
    assert rule is not None
    match = re.search(r"border:\s*1px solid (#[0-9A-Fa-f]{6})", rule.group(0))
    assert match is not None
    return match.group(1).lower()


def _push_button_border(qss: str) -> str:
    """Return the ``QPushButton`` border colour from *qss* (lowercase hex)."""
    rule = re.search(r"QPushButton \{[^}]*\}", qss)
    assert rule is not None
    match = re.search(r"border:\s*1px solid (#[0-9A-Fa-f]{6})", rule.group(0))
    assert match is not None
    return match.group(1).lower()


def _qss_rule(qss: str, selector: str) -> str:
    """Return the body of exactly *selector*'s block (doubled ``{{``/``}}``).

    ``_COMMON_QSS`` is an ``str.format`` template, so its braces are doubled; the
    body ends at the closing ``}}`` line, not at the first single ``}``.
    """
    rule = re.search(re.escape(selector) + r"\s*\{\{(.*?)\n\}\}", qss, re.DOTALL)
    assert rule is not None, selector
    return rule.group(1)


def _tooltip_max_width(qss: str) -> int:
    """Return the ``QToolTip`` ``max-width`` in px from *qss*."""
    rule = re.search(r"QToolTip \{[^}]*\}", qss)
    assert rule is not None
    match = re.search(r"max-width:\s*(\d+)\s*px", rule.group(0))
    assert match is not None
    return int(match.group(1))


class TestThemeConstants:
    """Test theme constants."""

    def test_theme_light(self):
        assert themes.THEME_LIGHT == "light"

    def test_theme_dark(self):
        assert themes.THEME_DARK == "dark"


class TestStatusColors:
    """Test status color constants."""

    def test_color_connected(self):
        # QColor.name() returns lowercase hex
        assert themes.COLOR_CONNECTED.name().lower() == "#2ea043"

    def test_color_disconnected(self):
        assert themes.COLOR_DISCONNECTED.name().lower() == "#cf222e"

    def test_color_waiting(self):
        assert themes.COLOR_WAITING.name().lower() == "#bf8700"


class TestLightPalette:
    """Test light palette generation."""

    def test_light_palette_builds(self):
        """Light palette should build without errors."""
        palette = themes._build_light_palette()
        assert palette is not None
        # Check some colors (lowercase for comparison)
        assert palette.color(themes.QPalette.ColorRole.Window).name().lower() == "#f5f5f5"
        assert palette.color(themes.QPalette.ColorRole.WindowText).name().lower() == "#1e1e1e"
        assert palette.color(themes.QPalette.ColorRole.Base).name().lower() == "#ffffff"


class TestDarkPalette:
    """Test dark palette generation."""

    def test_dark_palette_builds(self):
        """Dark palette should build without errors."""
        palette = themes._build_dark_palette()
        assert palette is not None
        # Check some colors (lowercase for comparison)
        assert palette.color(themes.QPalette.ColorRole.Window).name().lower() == "#1e1e1e"
        assert palette.color(themes.QPalette.ColorRole.WindowText).name().lower() == "#d4d4d4"
        assert palette.color(themes.QPalette.ColorRole.Base).name().lower() == "#252526"


class TestQSSGeneration:
    """Test QSS stylesheet generation."""

    def test_light_qss_is_string(self):
        """Light QSS should be a non-empty string."""
        qss = themes._light_qss()
        assert isinstance(qss, str)
        assert len(qss) > 0

    def test_dark_qss_is_string(self):
        """Dark QSS should be a non-empty string."""
        qss = themes._dark_qss()
        assert isinstance(qss, str)
        assert len(qss) > 0

    def test_light_qss_contains_light_colors(self):
        """Light QSS should contain light theme colors."""
        qss = themes._light_qss()
        # Light theme border should be light gray (without extra quotes)
        assert "#D0D0D0" in qss

    def test_dark_qss_contains_dark_colors(self):
        """Dark QSS should contain dark theme colors."""
        qss = themes._dark_qss()
        # Dark theme border should be darker (without extra quotes)
        assert "#404040" in qss

    def test_dark_group_box_border_is_visible(self):
        """The Settings section frames must stand out from the window background."""
        hex_value = _group_box_border(themes._dark_qss())
        window = themes._build_dark_palette().color(themes.QPalette.ColorRole.Window)

        # A dedicated colour, not the shared (too faint) dark border.
        assert hex_value != "#404040"
        assert _contrast_ratio(QColor(hex_value), window) >= 2.0

    def test_light_group_box_border_is_unchanged(self):
        assert _group_box_border(themes._light_qss()) == "#d0d0d0"

    def test_dark_push_button_border_is_visible(self):
        """Buttons must keep a visible outline on the dark button surface."""
        hex_value = _push_button_border(themes._dark_qss())
        surface = themes._build_dark_palette().color(themes.QPalette.ColorRole.Button)

        # A dedicated colour, not the shared (invisible) dark border.
        assert hex_value != "#404040"
        assert _contrast_ratio(QColor(hex_value), surface) >= 2.0

    def test_light_push_button_border_is_unchanged(self):
        assert _push_button_border(themes._light_qss()) == "#d0d0d0"


class TestCommonQSS:
    """Test common QSS contains expected selectors."""

    def test_common_qss_has_qtooltip(self):
        """Common QSS should have QToolTip styles."""
        assert "QToolTip" in themes._COMMON_QSS

    def test_tooltips_are_width_bounded(self):
        """The cap bounds the width; the rich-text filter makes the tip wrap.

        Qt only word-wraps rich text, so the cap alone would clip a long plain
        tip (see hsync_desktop/widgets/tooltips.py::TooltipWrapFilter)."""
        assert _tooltip_max_width(themes._COMMON_QSS) == 400
        assert _tooltip_max_width(themes._light_qss()) == 400
        assert _tooltip_max_width(themes._dark_qss()) == 400

    def test_common_qss_has_qpushbutton(self):
        """Common QSS should have QPushButton styles."""
        assert "QPushButton" in themes._COMMON_QSS

    def test_common_qss_has_qgroupbox(self):
        """Common QSS should have QGroupBox styles."""
        assert "QGroupBox" in themes._COMMON_QSS

    def test_common_qss_has_qmenubar(self):
        """Common QSS should have QMenuBar styles."""
        assert "QMenuBar" in themes._COMMON_QSS

    def test_common_qss_has_qmenu(self):
        assert "QMenu" in themes._COMMON_QSS

    def test_common_qss_does_not_pin_a_font_family(self):
        """The font comes from the desktop (see hsync_desktop/fonts.py)."""
        assert "font-family" not in themes._COMMON_QSS

    def test_the_problems_badge_has_a_rule_for_both_severities(self):
        """The badge's ``severity`` property must actually paint something.

        ``UiBuildMixin._refresh_problems_badge`` sets the dynamic property and
        repolishes the button; without a matching selector the error and warning
        states would look identical.
        """
        assert "QToolButton#problemsBadge {" in themes._COMMON_QSS
        assert 'QToolButton#problemsBadge[severity="error"] {' in themes._COMMON_QSS

    def test_each_theme_paints_the_problems_badge(self):
        """Both palettes provide the badge's colours (the format would raise)."""
        for qss in (themes._light_qss(), themes._dark_qss()):
            assert "QToolButton#problemsBadge" in qss
            assert "{problems_" not in qss  # every placeholder was substituted

    def test_the_sync_state_label_paints_its_warning_level(self):
        """``EventsMixin._apply_stale_level`` sets the property; the theme paints it.

        Without the matching selector the "check failed" reason would read like a
        neutral one, and the token must come from the theme so dark mode keeps
        contrast.
        """
        assert 'QLabel#syncStateLabel[stale="warning"] {' in themes._COMMON_QSS
        for qss in (themes._light_qss(), themes._dark_qss()):
            assert 'QLabel#syncStateLabel[stale="warning"]' in qss
            assert "{problems_" not in qss  # every placeholder was substituted

    def test_action_card_is_neutral_so_it_never_looks_selected(self):
        """The action card is an action, not a persisted choice.

        A selected mode card uses the ``card_selected`` fill; the action card
        must not borrow it, or the wizard looks preselected on open.
        """
        block = _qss_rule(themes._COMMON_QSS, "QPushButton#actionCard")
        assert "background-color: transparent" in block
        assert "card_selected" not in block
        assert "border: 1px solid {border}" in block

    def test_action_card_focus_does_not_fill_the_card(self):
        block = _qss_rule(themes._COMMON_QSS, "QPushButton#actionCard:focus")
        assert "card_selected" not in block
        assert "background-color" not in block


class TestSystemThemeDetection:
    """Qt's scheme first; the Linux desktop settings when Qt reports Unknown."""

    def test_qt_dark_wins(self, monkeypatch):
        monkeypatch.setattr(themes, "_qt_color_scheme", lambda: themes.Qt.ColorScheme.Dark)
        assert themes.detect_system_theme() == themes.THEME_DARK

    def test_qt_light_wins(self, monkeypatch):
        monkeypatch.setattr(themes, "_qt_color_scheme", lambda: themes.Qt.ColorScheme.Light)
        assert themes.detect_system_theme() == themes.THEME_LIGHT

    def test_unknown_uses_linux_desktop_dark(self, monkeypatch):
        monkeypatch.setattr(themes, "_qt_color_scheme", lambda: themes.Qt.ColorScheme.Unknown)
        monkeypatch.setattr(themes, "_linux_desktop_is_dark", lambda: True)
        monkeypatch.setattr(themes.sys, "platform", "linux")
        assert themes.detect_system_theme() == themes.THEME_DARK

    def test_unknown_uses_linux_desktop_light(self, monkeypatch):
        monkeypatch.setattr(themes, "_qt_color_scheme", lambda: themes.Qt.ColorScheme.Unknown)
        monkeypatch.setattr(themes, "_linux_desktop_is_dark", lambda: False)
        monkeypatch.setattr(themes.sys, "platform", "linux")
        assert themes.detect_system_theme() == themes.THEME_LIGHT

    def test_gtk_theme_env_is_honoured(self, monkeypatch):
        monkeypatch.setenv("GTK_THEME", "Adwaita:dark")
        assert themes._linux_desktop_is_dark() is True

    def test_gnome_prefer_dark(self, monkeypatch):
        import hsync_desktop.fonts as fonts

        monkeypatch.delenv("GTK_THEME", raising=False)
        monkeypatch.setattr(
            fonts,
            "_gsettings_values",
            lambda keys: {"color-scheme": "'prefer-dark'", "gtk-theme": "'Adwaita'"},
        )
        assert themes._linux_desktop_is_dark() is True

    def test_kde_dark_scheme(self, monkeypatch, tmp_path):
        import hsync_desktop.fonts as fonts

        (tmp_path / "kdeglobals").write_text(
            "[General]\nColorScheme=BreezeDark\n", encoding="utf-8"
        )
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        monkeypatch.delenv("GTK_THEME", raising=False)
        monkeypatch.setattr(fonts, "_gsettings_values", lambda keys: {})
        assert themes._linux_desktop_is_dark() is True

    def test_gtk_ini_dark_theme(self, monkeypatch, tmp_path):
        import hsync_desktop.fonts as fonts

        settings = tmp_path / "gtk-3.0"
        settings.mkdir()
        (settings / "settings.ini").write_text(
            "[Settings]\ngtk-application-prefer-dark-theme=1\n", encoding="utf-8"
        )
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        monkeypatch.delenv("GTK_THEME", raising=False)
        monkeypatch.setattr(fonts, "_gsettings_values", lambda keys: {})
        assert themes._linux_desktop_is_dark() is True

    def test_palette_fallback_is_dark(self, monkeypatch, qapp):
        monkeypatch.setattr(themes, "_qt_color_scheme", lambda: themes.Qt.ColorScheme.Unknown)
        monkeypatch.setattr(themes, "_linux_desktop_is_dark", lambda: None)
        monkeypatch.setattr(themes.sys, "platform", "linux")
        original = qapp.palette()
        try:
            qapp.setPalette(themes._build_dark_palette())
            assert themes.detect_system_theme() == themes.THEME_DARK
        finally:
            qapp.setPalette(original)


class TestObjectNameSelectors:
    """QSS rules must target object names the widgets actually carry."""

    def test_log_view_rule_matches_the_main_window_widget(self):
        from pathlib import Path

        ui = (Path(themes.__file__).parent / "ui" / "main_window.ui").read_text(encoding="utf-8")
        match = re.search(r'<widget class="QPlainTextEdit" name="([^"]+)"', ui)
        assert match is not None, "no QPlainTextEdit in main_window.ui"
        name = match.group(1)
        # A renamed widget silently orphaned the #logViewer rule once.
        assert f"QPlainTextEdit#{name} {{" in themes._light_qss()
        assert f"QPlainTextEdit#{name} {{" in themes._dark_qss()


class _FakeHints:
    def __init__(self) -> None:
        self.calls: list[object] = []

    def setColorScheme(self, scheme) -> None:
        self.calls.append(scheme)

    def unsetColorScheme(self) -> None:
        self.calls.append("unset")


class _FakeApp:
    """Records what apply_theme asks of the application (no global Qt state)."""

    def __init__(self) -> None:
        self.hints = _FakeHints()
        self.palette_set: object | None = None
        self.sheet = ""

    def styleHints(self) -> _FakeHints:
        return self.hints

    def setPalette(self, palette) -> None:
        self.palette_set = palette

    def setStyleSheet(self, sheet: str) -> None:
        self.sheet = sheet


class TestPlatformStyle:
    """Windows/macOS keep the native style; Fusion gets the full app styling."""

    def test_native_qss_leaves_qt_widget_classes_alone(self):
        qss = themes._light_qss(native=True) + themes._dark_qss(native=True)
        for selector in ("QPushButton {", "QMenu {", "QMenuBar {", "QStatusBar {"):
            assert selector not in qss, selector
        # The one class rule is the section-title weight: a font-only rule
        # leaves the native style to draw the box.
        blocks = re.findall(r"^QGroupBox \{\{?\n(.*?)\}", qss, re.MULTILINE | re.DOTALL)
        assert blocks and all(b.split() == ["font-weight:", "bold;"] for b in blocks), blocks
        assert "QToolButton#problemsBadge {" in qss
        assert _tooltip_max_width(qss) == 400

    def test_fusion_qss_keeps_the_generic_rules(self):
        qss = themes._light_qss()
        assert "QPushButton {" in qss and "QGroupBox {" in qss
        assert "QToolButton#problemsBadge {" in qss

    @pytest.mark.parametrize("platform", ["win32", "darwin"])
    def test_native_theme_requests_the_scheme_and_keeps_the_palette(self, qapp, platform):
        app = _FakeApp()
        effective = themes.apply_theme(app, themes.THEME_DARK, platform=platform)
        assert effective == themes.THEME_DARK
        assert app.hints.calls == [themes.Qt.ColorScheme.Dark]
        assert app.palette_set is None
        assert "QPushButton {" not in app.sheet
        assert "QToolButton#problemsBadge {" in app.sheet

    def test_native_system_theme_withdraws_an_explicit_request(self, qapp, monkeypatch):
        app = _FakeApp()
        monkeypatch.setattr(themes, "detect_system_theme", lambda: themes.THEME_LIGHT)
        effective = themes.apply_theme(app, themes.THEME_SYSTEM, platform="darwin")
        assert effective == themes.THEME_LIGHT
        assert app.hints.calls == ["unset"]

    def test_linux_installs_the_app_palette_and_stylesheet(self, qapp):
        app = _FakeApp()
        effective = themes.apply_theme(app, themes.THEME_DARK, platform="linux")
        assert effective == themes.THEME_DARK
        assert app.hints.calls == []
        window = app.palette_set.color(themes.QPalette.ColorRole.Window)
        assert window.name().upper() == "#1E1E1E"
        assert "QPushButton {" in app.sheet

    def test_system_setting_resolves_through_detection(self, qapp, monkeypatch):
        monkeypatch.setattr(themes, "detect_system_theme", lambda: themes.THEME_DARK)
        app = _FakeApp()
        assert themes.apply_theme(app, themes.THEME_SYSTEM, platform="linux") == "dark"
        assert "#1E1E1E" in app.sheet
