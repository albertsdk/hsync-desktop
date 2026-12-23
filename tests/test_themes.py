# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.themes module."""

import re

import pytest
from PySide6.QtGui import QColor

import hsync_desktop.themes as themes
from hsync_desktop import platform_ui
from tests._helpers import _contrast_ratio, _every_desktop_surfaces


def _qss(dark: bool, *, native: bool = False) -> str:
    """The stylesheet for this platform's surfaces (stock Adwaita on Linux in tests)."""
    return themes.build_stylesheet(themes.theme_surfaces(dark, native=native), native=native)


def _palette(dark: bool) -> themes.QPalette:
    return themes.build_palette(themes.theme_surfaces(dark))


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


def _qss_rule_text(qss: str, selector: str) -> str:
    """Return the body of *selector*'s first block in a formatted stylesheet."""
    rule = re.search(re.escape(selector) + r" \{([^}]*)\}", qss)
    assert rule is not None, selector
    return rule.group(1)


def _muted_text(qss: str) -> str:
    """Return the ``mutedHint`` colour from a formatted stylesheet."""
    match = re.search(r"color:\s*(#[0-9a-f]{6})", _qss_rule_text(qss, "QLabel#mutedHint"))
    assert match is not None
    return match.group(1)


def _card_field_colours(qss: str) -> tuple[str, str]:
    """Return the background and placeholder colours of a field on a card."""
    body = _qss_rule_text(qss, "QGroupBox QComboBox:editable")
    background = re.search(r"background-color:\s*(#[0-9a-f]{6})", body)
    placeholder = re.search(r"placeholder-text-color:\s*(#[0-9a-f]{6})", body)
    assert background is not None and placeholder is not None
    return background.group(1), placeholder.group(1)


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
    # Up to the rule's closing line: placeholders (``{tooltip_bg}``) sit inside.
    rule = re.search(r"QToolTip \{+.*?\n\}", qss, re.DOTALL)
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


class TestPalette:
    """The Fusion palette carries the surfaces' colours."""

    @pytest.mark.parametrize(
        ("dark", "window", "text", "base"),
        [(False, "#fafafb", "#323237", "#ffffff"), (True, "#222226", "#ffffff", "#1d1d20")],
        ids=["light", "dark"],
    )
    def test_linux_defaults_to_stock_adwaita(self, dark, window, text, base):
        palette = _palette(dark)

        assert palette.color(themes.QPalette.ColorRole.Window).name() == window
        assert palette.color(themes.QPalette.ColorRole.WindowText).name() == text
        assert palette.color(themes.QPalette.ColorRole.Base).name() == base

    @pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
    def test_the_bevel_roles_follow_the_button(self, dark):
        """Fusion draws frames with Light…Shadow: they must bracket the button."""
        palette = _palette(dark)
        button = palette.color(themes.QPalette.ColorRole.Button)

        assert palette.color(themes.QPalette.ColorRole.Light).lightness() > button.lightness()
        assert palette.color(themes.QPalette.ColorRole.Dark).lightness() < button.lightness()


class TestQSSGeneration:
    """Test QSS stylesheet generation."""

    @pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
    def test_every_placeholder_is_filled(self, dark):
        qss = _qss(dark)
        assert re.search(r"\{[a-z_]+\}", qss) is None

    def test_the_lines_come_from_the_surfaces(self):
        """Borders are the text mixed into the window, not a fixed grey."""
        surfaces = themes._YARU[True]
        qss = themes.build_stylesheet(surfaces)

        assert _group_box_border(qss) == themes._mix(surfaces.window, surfaces.window_text, 0.30)
        assert f"background-color: {surfaces.card};" in _qss_rule_text(qss, "QGroupBox")


class TestSurfaceContrast:
    """Every desktop look keeps the app's frames and dimmed text readable."""

    @pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
    def test_text_and_muted_text_reach_wcag_aa(self, dark):
        for name, surfaces in _every_desktop_surfaces(dark).items():
            muted = QColor(_muted_text(themes.build_stylesheet(surfaces)))
            for background in (surfaces.window, surfaces.card):
                assert _contrast_ratio(muted, QColor(background)) >= 4.5, (name, background)
            window = QColor(surfaces.window)
            assert _contrast_ratio(QColor(surfaces.window_text), window) >= 4.5, name
            assert _contrast_ratio(QColor(surfaces.view_text), QColor(surfaces.view)) >= 4.5, name

    def test_dark_section_frames_stand_out_from_the_window(self):
        """At 1.6:1 the Settings section frames disappeared once."""
        for name, surfaces in _every_desktop_surfaces(True).items():
            border = QColor(_group_box_border(themes.build_stylesheet(surfaces)))
            assert _contrast_ratio(border, QColor(surfaces.window)) >= 2.0, name

    @pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
    def test_fields_on_a_card_stay_readable(self, dark):
        for name, surfaces in _every_desktop_surfaces(dark).items():
            field, placeholder = _card_field_colours(themes.build_stylesheet(surfaces))
            text = QColor(surfaces.view_text)
            assert _contrast_ratio(text, QColor(field)) >= 4.5, name
            assert _contrast_ratio(QColor(placeholder), QColor(field)) >= 4.5, name

    def test_dark_fields_are_lifted_off_the_card(self):
        """The dark views are darker than the cards: a field must not look like a hole."""
        for name, surfaces in _every_desktop_surfaces(True).items():
            field, _ = _card_field_colours(themes.build_stylesheet(surfaces))
            assert QColor(field).lightness() > QColor(surfaces.card).lightness(), name

    def test_light_fields_keep_the_view_colour(self):
        for name, surfaces in _every_desktop_surfaces(False).items():
            field, _ = _card_field_colours(themes.build_stylesheet(surfaces))
            assert field == surfaces.view, name

    def test_native_styles_keep_their_own_fields(self):
        assert "QGroupBox QLineEdit" not in _qss(True, native=True)

    def test_dark_buttons_keep_a_visible_outline(self):
        """Fusion looks only: the native styles draw their own buttons."""
        looks = _every_desktop_surfaces(True)
        del looks["native"]
        for name, surfaces in looks.items():
            border = QColor(_push_button_border(themes.build_stylesheet(surfaces)))
            assert _contrast_ratio(border, QColor(surfaces.button)) >= 2.0, name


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
        assert _tooltip_max_width(_qss(False)) == 400
        assert _tooltip_max_width(_qss(True)) == 400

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
        for qss in (_qss(False), _qss(True)):
            assert "QToolButton#problemsBadge" in qss
            assert "{problems_" not in qss  # every placeholder was substituted

    def test_the_sync_state_label_paints_its_warning_level(self):
        """``EventsMixin._apply_stale_level`` sets the property; the theme paints it.

        Without the matching selector the "check failed" reason would read like a
        neutral one, and the token must come from the theme so dark mode keeps
        contrast.
        """
        assert 'QLabel#syncStateLabel[stale="warning"] {' in themes._COMMON_QSS
        for qss in (_qss(False), _qss(True)):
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
            qapp.setPalette(_palette(True))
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
        assert f"QPlainTextEdit#{name} {{" in _qss(False)
        assert f"QPlainTextEdit#{name} {{" in _qss(True)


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
        qss = _qss(False, native=True) + _qss(True, native=True)
        for selector in ("QPushButton {", "QMenu {", "QMenuBar {", "QStatusBar {"):
            assert selector not in qss, selector
        # The one class rule is the section-title weight: a font-only rule
        # leaves the native style to draw the box.
        blocks = re.findall(r"^QGroupBox \{\{?\n(.*?)\}", qss, re.MULTILINE | re.DOTALL)
        assert blocks and all(b.split() == ["font-weight:", "bold;"] for b in blocks), blocks
        assert "QToolButton#problemsBadge {" in qss
        assert _tooltip_max_width(qss) == 400

    def test_fusion_qss_keeps_the_generic_rules(self):
        qss = _qss(False)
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
        assert window.name() == "#222226"
        assert "QPushButton {" in app.sheet

    def test_system_setting_resolves_through_detection(self, qapp, monkeypatch):
        monkeypatch.setattr(themes, "detect_system_theme", lambda: themes.THEME_DARK)
        app = _FakeApp()
        assert themes.apply_theme(app, themes.THEME_SYSTEM, platform="linux") == "dark"
        assert "#222226" in app.sheet


# Bound at import, before the suite-wide fixture swaps the module attributes out.
_real_linux_desktop_accent = themes._linux_desktop_accent
_real_linux_desktop_surfaces = themes._linux_desktop_surfaces

_BREEZE_DARK_KDEGLOBALS = """\
[Colors:Window]
BackgroundNormal=42,46,50
ForegroundNormal=239,240,241

[Colors:View]
BackgroundNormal=27,30,32
ForegroundNormal=239,240,241

[Colors:Button]
BackgroundNormal=bogus
"""


class TestDesktopSurfaces:
    """On Linux the app takes the background colours of the desktop's own apps."""

    @pytest.fixture(autouse=True)
    def _isolated_host(self, monkeypatch, tmp_path):
        import hsync_desktop.fonts as fonts

        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        monkeypatch.setattr(fonts, "_gsettings_values", lambda keys: {})

    @staticmethod
    def _host(monkeypatch, desktop: str, gtk_theme: str | None = None) -> None:
        import hsync_desktop.fonts as fonts

        monkeypatch.setattr(platform_ui, "desktop", lambda: desktop)
        values = {} if gtk_theme is None else {"gtk-theme": f"'{gtk_theme}'"}
        monkeypatch.setattr(fonts, "_gsettings_values", lambda keys: values)

    @pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
    def test_ubuntu_gets_yaru(self, monkeypatch, dark):
        self._host(monkeypatch, "gnome", "Yaru-blue-dark" if dark else "Yaru-blue")

        assert _real_linux_desktop_surfaces(dark) == themes._YARU[dark]

    def test_yaru_dark_matches_ubuntu_settings(self):
        """The window and card greys of GNOME Settings on Ubuntu, dark style."""
        assert themes._YARU[True].window == "#2c2c2c"
        assert themes._YARU[True].card == "#3d3d3d"

    def test_stock_gnome_gets_adwaita(self, monkeypatch, qapp):
        self._host(monkeypatch, "gnome", "Adwaita")

        assert _real_linux_desktop_surfaces(True) is None
        monkeypatch.setattr(themes, "_linux_desktop_surfaces", _real_linux_desktop_surfaces)
        assert themes.theme_surfaces(True) == themes._ADWAITA[True]

    def test_plasma_scheme_is_read_over_breeze(self, monkeypatch, tmp_path):
        self._host(monkeypatch, "kde")
        (tmp_path / "kdeglobals").write_text(_BREEZE_DARK_KDEGLOBALS, encoding="utf-8")

        surfaces = _real_linux_desktop_surfaces(True)

        assert surfaces.window == "#2a2e32"
        assert surfaces.window_text == "#eff0f1"
        assert surfaces.view == "#1b1e20"
        # Kirigami cards are View-coloured.
        assert surfaces.card == "#1b1e20"
        # Missing or malformed keys keep Breeze's own value, as KDE does.
        assert surfaces.button == themes._BREEZE[True].button
        assert surfaces.tooltip == themes._BREEZE[True].tooltip

    def test_plasma_without_a_scheme_is_breeze(self, monkeypatch):
        self._host(monkeypatch, "kde")

        assert _real_linux_desktop_surfaces(False) == themes._BREEZE[False]

    def test_a_forced_brightness_uses_that_breeze_variant(self, monkeypatch, tmp_path):
        """Light forced in the app on a dark Plasma scheme: Breeze Light, not dark greys."""
        self._host(monkeypatch, "kde")
        (tmp_path / "kdeglobals").write_text(_BREEZE_DARK_KDEGLOBALS, encoding="utf-8")

        assert _real_linux_desktop_surfaces(False) == themes._BREEZE[False]

    def test_native_platforms_never_read_the_host(self, monkeypatch):
        def fail(dark):
            raise AssertionError("host read on a native platform")

        monkeypatch.setattr(themes, "_linux_desktop_surfaces", fail)

        assert themes.theme_surfaces(True, native=True) == themes._NEUTRAL[True]

    def test_apply_theme_paints_the_desktop_surfaces(self, monkeypatch, qapp):
        monkeypatch.setattr(themes, "_linux_desktop_surfaces", lambda dark: themes._YARU[dark])
        app = _FakeApp()

        themes.apply_theme(app, themes.THEME_DARK, platform="linux")

        assert app.palette_set.color(themes.QPalette.ColorRole.Window).name() == "#2c2c2c"
        assert "background-color: #3d3d3d;" in _qss_rule_text(app.sheet, "QGroupBox")


class TestLinuxDesktopAccent:
    """The generic platform theme hides the desktop accent: read it from the host."""

    @pytest.fixture(autouse=True)
    def _no_kde(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    def test_a_gnome_accent_name_maps_to_its_colour(self, monkeypatch):
        import hsync_desktop.fonts as fonts

        monkeypatch.setattr(fonts, "_gsettings_values", lambda keys: {"accent-color": "'teal'"})

        assert _real_linux_desktop_accent() == QColor("#2190A4")

    def test_plasma_accent_colour(self, monkeypatch, tmp_path):
        import hsync_desktop.fonts as fonts

        monkeypatch.setattr(fonts, "_gsettings_values", lambda keys: {})
        (tmp_path / "kdeglobals").write_text(
            "[General]\nAccentColor=61,174,233\n", encoding="utf-8"
        )

        assert _real_linux_desktop_accent() == QColor(61, 174, 233)

    def test_plasma_selection_colour_without_an_accent(self, monkeypatch, tmp_path):
        import hsync_desktop.fonts as fonts

        monkeypatch.setattr(fonts, "_gsettings_values", lambda keys: {})
        (tmp_path / "kdeglobals").write_text(
            "[Colors:Selection]\nBackgroundNormal=200,10,20\n", encoding="utf-8"
        )

        assert _real_linux_desktop_accent() == QColor(200, 10, 20)

    def test_nothing_readable_means_no_desktop_accent(self, monkeypatch, tmp_path):
        import hsync_desktop.fonts as fonts

        monkeypatch.setattr(fonts, "_gsettings_values", lambda keys: {"accent-color": "'neon'"})
        (tmp_path / "kdeglobals").write_text("[General]\nAccentColor=bogus\n", encoding="utf-8")

        assert _real_linux_desktop_accent() is None

    def test_the_desktop_accent_wins_over_fusions_default(self, monkeypatch, qapp):
        monkeypatch.setattr(themes, "uses_native_style", lambda platform=None: False)
        monkeypatch.setattr(themes, "_linux_desktop_accent", lambda: QColor("#9141AC"))

        assert themes._get_system_accent() == QColor("#9141AC")
        assert "#9141ac" in _qss(False).lower()

    def test_native_platforms_keep_the_palette_accent(self, monkeypatch, qapp):
        monkeypatch.setattr(themes, "uses_native_style", lambda platform=None: True)
        monkeypatch.setattr(themes, "_linux_desktop_accent", lambda: QColor("#9141AC"))

        assert themes._get_system_accent() == qapp.palette().color(
            themes.QPalette.ColorRole.Highlight
        )

    def test_a_reset_reads_the_accent_again(self, monkeypatch, qapp):
        monkeypatch.setattr(themes, "uses_native_style", lambda platform=None: False)
        accent = {"value": QColor("#3584E4")}
        monkeypatch.setattr(themes, "_linux_desktop_accent", lambda: accent["value"])
        assert themes._get_system_accent() == QColor("#3584E4")

        accent["value"] = QColor("#E62D42")
        assert themes._get_system_accent() == QColor("#3584E4")  # cached
        themes.reset_system_accent()

        assert themes._get_system_accent() == QColor("#E62D42")


class TestTextOnAccent:
    """Text on an accent fill stays readable whatever accent the desktop picks."""

    @pytest.mark.parametrize("accent", [*themes._GNOME_ACCENTS.values(), "#0078D4", "#007AFF"])
    def test_the_desktop_accents_keep_white_text(self, accent):
        assert themes.on_accent_color(QColor(accent)) == QColor("#FFFFFF")

    @pytest.mark.parametrize("accent", ["#99EBFF", "#4CC2FF", "#3DAEE9", "#FFC600"])
    def test_a_light_accent_gets_dark_text(self, accent):
        text = themes.on_accent_color(QColor(accent))

        assert text != QColor("#FFFFFF")
        assert _contrast_ratio(text, QColor(accent)) >= 4.5

    def test_the_palette_and_stylesheet_follow_the_accent(self, monkeypatch, qapp):
        monkeypatch.setattr(themes, "uses_native_style", lambda platform=None: False)
        monkeypatch.setattr(themes, "_linux_desktop_accent", lambda: QColor("#3DAEE9"))
        themes.reset_system_accent()

        dark = QColor("#1E1E1E")
        palette = _palette(False)
        assert palette.color(themes.QPalette.ColorRole.HighlightedText) == dark
        assert 'QPushButton[primary="true"]' in themes._COMMON_QSS
        start = re.search(r'QPushButton\[primary="true"\] \{(.*?)\}', _qss(False), re.DOTALL)
        assert start is not None
        assert f"color: {dark.name()};" in start.group(1).lower()


class TestTooltipColours:
    """The Fusion tooltip uses each theme's own tones, not one yellow for both."""

    @pytest.mark.parametrize(
        ("qss", "palette"),
        [
            (lambda: _qss(False), lambda: _palette(False)),
            (lambda: _qss(True), lambda: _palette(True)),
        ],
    )
    def test_the_tooltip_matches_the_palette(self, qss, palette, qapp):
        rule = re.search(r"QToolTip \{(.*?)\}", qss(), re.DOTALL)
        assert rule is not None
        colours = palette()
        base = colours.color(themes.QPalette.ColorRole.ToolTipBase).name()
        text = colours.color(themes.QPalette.ColorRole.ToolTipText).name()

        assert f"background-color: {base};" in rule.group(1).lower()
        assert f"color: {text};" in rule.group(1).lower()
        assert _contrast_ratio(QColor(base), QColor(text)) >= 4.5
