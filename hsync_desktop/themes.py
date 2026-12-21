# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Theme management for HSYNC Desktop.

Light and dark themes. Windows and macOS keep their native Qt style and get
only the app's own widget rules; Linux gets the app palette plus the full Fusion
stylesheet (see ``hsync_desktop/platform_ui.py``).
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from hsync_desktop.kde import config_home, read_ini
from hsync_desktop.platform_ui import uses_native_style

# Theme identifiers
THEME_LIGHT = "light"
THEME_DARK = "dark"
# Follow the desktop colour scheme (resolved at launch and on live changes).
THEME_SYSTEM = "system"


def _qt_color_scheme() -> Qt.ColorScheme | None:
    """Qt's view of the desktop scheme, or ``None`` when unavailable."""
    if QApplication.instance() is None:
        return None
    try:
        return QGuiApplication.styleHints().colorScheme()
    except (AttributeError, RuntimeError):
        return None


def _strip_gvariant(value: str | None) -> str:
    return (value or "").strip().strip("'\"").lower()


def _kde_color_scheme() -> str | None:
    """Read ``[General] ColorScheme`` from ``kdeglobals`` (KDE/Plasma)."""
    parser = read_ini(config_home() / "kdeglobals")
    if parser is None:
        return None
    scheme = parser.get("General", "ColorScheme", fallback="").strip().lower()
    return scheme or None


def _gtk_ini_prefers_dark() -> bool | None:
    """Read the GTK 3/4 ``settings.ini`` preference, if present."""
    for directory in ("gtk-4.0", "gtk-3.0"):
        parser = read_ini(config_home() / directory / "settings.ini")
        if parser is None:
            continue
        prefer = parser.get("Settings", "gtk-application-prefer-dark-theme", fallback="")
        if prefer.strip().lower() in {"1", "true", "yes"}:
            return True
        theme = parser.get("Settings", "gtk-theme-name", fallback="").strip().lower()
        if theme:
            return "dark" in theme
    return None


def _linux_desktop_is_dark() -> bool | None:
    """Best-effort Linux scheme when Qt's platform theme reports ``Unknown``.

    The app forces ``QT_QPA_PLATFORMTHEME=generic`` on Linux (see
    ``main.py::_harden_linux_gsettings``) to avoid a GTK plugin crash, which
    also hides the desktop scheme from ``styleHints()``. Read the host settings
    directly instead: an explicit ``GTK_THEME``, GNOME gsettings, KDE
    ``kdeglobals``, then the GTK ``settings.ini``.
    """
    gtk_theme = os.environ.get("GTK_THEME", "").strip().lower()
    if gtk_theme:
        return "dark" in gtk_theme

    # Reuse the host gsettings reader (it strips the bundled-library env so the
    # host binary and schemas are used); the local import avoids a cycle.
    from hsync_desktop.fonts import _gsettings_values

    values = _gsettings_values(("color-scheme", "gtk-theme"))
    scheme = _strip_gvariant(values.get("color-scheme"))
    if scheme == "prefer-dark":
        return True
    if scheme == "prefer-light":
        return False
    theme = _strip_gvariant(values.get("gtk-theme"))
    if theme:
        return "dark" in theme

    kde = _kde_color_scheme()
    if kde:
        return "dark" in kde

    return _gtk_ini_prefers_dark()


def detect_system_theme() -> str:
    """Detect the system's color scheme (light or dark).

    Qt's ``styleHints().colorScheme()`` is the primary source. When it reports
    ``Unknown`` (Linux with the hardened generic platform theme), the desktop
    settings are read directly; the host palette is the last fallback.
    """
    scheme = _qt_color_scheme()
    if scheme == Qt.ColorScheme.Dark:
        return THEME_DARK
    if scheme == Qt.ColorScheme.Light:
        return THEME_LIGHT
    if sys.platform.startswith("linux"):
        desktop = _linux_desktop_is_dark()
        if desktop is not None:
            return THEME_DARK if desktop else THEME_LIGHT
    app = QApplication.instance()
    if isinstance(app, QApplication):
        window = app.palette().color(QPalette.ColorRole.Window)
        if window.lightness() < 128:
            return THEME_DARK
    return THEME_LIGHT


# ─── Color Palette ───────────────────────────────────────────────────────────

# System accent color - will be initialized from system palette
_system_accent: QColor | None = None


def _get_system_accent() -> QColor:
    """Get the system's accent/highlight color, with fallback to blue."""
    global _system_accent
    if _system_accent is None:
        app = QApplication.instance()
        if app and isinstance(app, QApplication):
            # Get highlight color from system palette before we override it
            _system_accent = app.palette().color(QPalette.ColorRole.Highlight)
        else:
            _system_accent = QColor("#0078D4")  # Fallback blue
    return _system_accent


def _get_accent_hover() -> QColor:
    """Get a darker version of the accent color for hover states."""
    accent = _get_system_accent()
    return accent.darker(115)


# Status colors
COLOR_CONNECTED = QColor("#2EA043")
COLOR_DISCONNECTED = QColor("#CF222E")
COLOR_WAITING = QColor("#BF8700")


_LIGHT_COLORS: dict[QPalette.ColorRole, str] = {
    QPalette.ColorRole.Window: "#F5F5F5",
    QPalette.ColorRole.WindowText: "#1E1E1E",
    QPalette.ColorRole.Base: "#FFFFFF",
    QPalette.ColorRole.AlternateBase: "#F0F0F0",
    QPalette.ColorRole.Text: "#1E1E1E",
    QPalette.ColorRole.Button: "#E8E8E8",
    QPalette.ColorRole.ButtonText: "#1E1E1E",
    QPalette.ColorRole.HighlightedText: "#FFFFFF",
    QPalette.ColorRole.ToolTipBase: "#FFFFFF",
    QPalette.ColorRole.ToolTipText: "#1E1E1E",
    QPalette.ColorRole.PlaceholderText: "#888888",
    QPalette.ColorRole.Link: "#0969DA",
    QPalette.ColorRole.LinkVisited: "#8250DF",
    QPalette.ColorRole.Light: "#FFFFFF",
    QPalette.ColorRole.Midlight: "#E0E0E0",
    QPalette.ColorRole.Mid: "#C0C0C0",
    QPalette.ColorRole.Dark: "#A0A0A0",
    QPalette.ColorRole.Shadow: "#707070",
}

_DARK_COLORS: dict[QPalette.ColorRole, str] = {
    QPalette.ColorRole.Window: "#1E1E1E",
    QPalette.ColorRole.WindowText: "#D4D4D4",
    QPalette.ColorRole.Base: "#252526",
    QPalette.ColorRole.AlternateBase: "#2D2D2D",
    QPalette.ColorRole.Text: "#D4D4D4",
    QPalette.ColorRole.Button: "#333333",
    QPalette.ColorRole.ButtonText: "#D4D4D4",
    QPalette.ColorRole.HighlightedText: "#FFFFFF",
    QPalette.ColorRole.ToolTipBase: "#2D2D2D",
    QPalette.ColorRole.ToolTipText: "#D4D4D4",
    QPalette.ColorRole.PlaceholderText: "#666666",
    QPalette.ColorRole.Link: "#58A6FF",
    QPalette.ColorRole.LinkVisited: "#BC8CFF",
    QPalette.ColorRole.Light: "#404040",
    QPalette.ColorRole.Midlight: "#353535",
    QPalette.ColorRole.Mid: "#2A2A2A",
    QPalette.ColorRole.Dark: "#1A1A1A",
    QPalette.ColorRole.Shadow: "#0A0A0A",
}


def _build_palette(colors: dict[QPalette.ColorRole, str]) -> QPalette:
    """Build a QPalette from a role→hex map, with the live system accent.

    ``Highlight`` is never listed in the maps: it is always taken from the
    system accent so both themes track the desktop's accent color.
    """
    palette = QPalette()
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.ColorRole.Highlight, _get_system_accent())
    return palette


def _build_light_palette() -> QPalette:
    """Build the light theme palette."""
    return _build_palette(_LIGHT_COLORS)


def _build_dark_palette() -> QPalette:
    """Build the dark theme palette."""
    return _build_palette(_DARK_COLORS)


# ─── Global QSS ─────────────────────────────────────────────────────────────

# Rules for Qt's own widget classes. They are applied only under Fusion (Linux):
# any stylesheet rule on a widget class makes Qt draw that class through the
# stylesheet engine, so on Windows/macOS these would replace the native
# ``windows11``/``macos`` rendering with a generic look.
_GENERIC_WIDGET_QSS = """
QToolTip {{
    background-color: #FFFFC8;
    color: #1E1E1E;
    padding: 4px 8px;
    border: 1px solid #C0A000;
    border-radius: 4px;
    /* Caps the tooltip width. The wrapping itself comes from the rich-text
       filter (hsync_desktop/widgets/tooltips.py): Qt wraps only rich text, so
       a plain tip would stay on one line and this cap would just clip it. */
    max-width: 400px;
}}
/* min-height is the content box: 22 + 2 × 4 padding + 2 × 1 border = 32 px,
   the height of a Windows 11 or GNOME button. */
QPushButton {{
    padding: 4px 14px;
    border: 1px solid {button_border};
    border-radius: 6px;
    min-height: 22px;
}}
QPushButton:disabled {{
    color: {disabled_text};
}}
QPushButton:hover {{
    background-color: {btn_hover};
}}
QPushButton:pressed {{
    background-color: {btn_pressed};
}}
QToolButton:disabled {{
    color: {disabled_text};
}}
/* A settings section reads as a card under its heading (the boxed lists of
   Windows 11, GNOME and macOS settings), not a title cut into a frame. */
QGroupBox {{
    background-color: {card_bg};
    border: 1px solid {group_border};
    border-radius: 8px;
    margin-top: 1.5em;
    padding: 6px 4px 4px 4px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 2px;
    padding: 0 0 4px 0;
}}
QStatusBar {{
    border-top: 1px solid {border};
}}
QMenuBar {{
    padding: 2px 0px;
}}
QMenuBar::item {{
    padding: 6px 10px;
    border: none;
    border-radius: 4px;
}}
QMenuBar::item:selected {{
    background-color: {menu_hover};
}}
QMenuBar::item:pressed {{
    background-color: {accent};
    color: #FFFFFF;
}}
QMenuBar::item:disabled {{
    color: {disabled_text};
}}
QMenu {{
    padding: 4px 0px;
}}
QMenu::item {{
    padding: 6px 24px;
    border: none;
    border-radius: 4px;
    margin: 2px 4px;
}}
QMenu::item:selected {{
    background-color: {menu_hover};
}}
QMenu::item:disabled {{
    color: {disabled_text};
}}
QLineEdit:disabled {{
    color: {disabled_text};
}}
QSpinBox:disabled {{
    color: {disabled_text};
}}
QComboBox:disabled {{
    color: {disabled_text};
}}
QCheckBox:disabled {{
    color: {disabled_text};
}}
QRadioButton:disabled {{
    color: {disabled_text};
}}
QLabel:disabled {{
    color: {disabled_text};
}}
"""

# Rules scoped to the app's own object names (badges, cards, banners) plus the
# validation state: applied on every platform.
_APP_QSS = """
/* The splash is the only plain QWidget top-level window; it opts into
   WA_StyledBackground so this frame is painted at all. */
QWidget#SplashScreen {{
    background-color: {window_bg};
    border: 1px solid {window_border};
}}
QToolButton#sharesButton::menu-indicator {{
    image: none;
}}
QToolButton#btnDetails::menu-indicator {{
    image: none;
}}
QPushButton#primaryButton {{
    background-color: {accent};
    color: #FFFFFF;
    border: none;
}}
QPushButton#primaryButton:hover {{
    background-color: {accent_hover};
}}
/* The main window's one primary action (Start), set while it is enabled. */
QPushButton[primary="true"] {{
    background-color: {accent};
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 5px 15px;
}}
QPushButton[primary="true"]:hover {{
    background-color: {accent_hover};
}}
QPushButton#actionCard {{
    text-align: left;
    border: 1px solid {border};
    border-radius: 8px;
    background-color: transparent;
    padding: 0;
}}
QPushButton#actionCard:hover {{
    border-color: {accent};
}}
QPushButton#actionCard:focus {{
    border: 2px solid {accent};
}}
QPushButton#actionCard:disabled {{
    color: {disabled_text};
    border-color: {border};
    background-color: transparent;
}}
QFrame#radioCard {{
    border: 1px solid {border};
    border-radius: 8px;
    background-color: transparent;
}}
QFrame#radioCard:hover {{
    border-color: {accent};
}}
QFrame#radioCard[selected="true"] {{
    border: 2px solid {accent};
    background-color: {card_selected};
}}
QLabel#stepBadgeCurrent {{
    background-color: {accent};
    color: #FFFFFF;
    border-radius: 11px;
    font-weight: bold;
}}
QLabel#stepBadgeDone {{
    background-color: {card_selected};
    color: {muted_text};
    border: 1px solid {border};
    border-radius: 11px;
}}
QLabel#stepBadgeTodo {{
    color: {muted_text};
    border: 1px solid {border};
    border-radius: 11px;
}}
QPlainTextEdit#logView {{
    border: 1px solid {border};
    border-radius: 6px;
    padding: 4px;
}}
QLabel#simulationBadge {{
    background-color: {simulation_bg};
    color: {simulation_fg};
    border: 1px solid {simulation_border};
    border-radius: 4px;
    padding: 1px 8px;
}}
QToolButton#problemsBadge {{
    background-color: {problems_warning_bg};
    color: {problems_warning_fg};
    border: 1px solid {problems_warning_border};
    border-radius: 4px;
    padding: 1px 8px;
}}
QToolButton#problemsBadge[severity="error"] {{
    background-color: {problems_error_bg};
    color: {problems_error_fg};
    border: 1px solid {problems_error_border};
}}
QLabel#inlineError {{
    color: {error_text};
}}
QLabel#statusOk {{
    color: {success_text};
}}
QLabel#statusError {{
    color: {error_text};
}}
QLabel#mutedHint {{
    color: {muted_text};
}}
QLabel#inlineWarning {{
    background-color: {problems_warning_bg};
    color: {problems_warning_fg};
    border: 1px solid {problems_warning_border};
    border-radius: 4px;
    padding: 4px 8px;
}}
/* The plan confirmation states what it will delete in a banner, not in
   coloured text: amber when the deletions are recoverable or will be paused,
   red when they cannot be undone. */
QLabel#planWarning {{
    background-color: {problems_warning_bg};
    color: {problems_warning_fg};
    border: 1px solid {problems_warning_border};
    border-radius: 6px;
    padding: 8px 10px;
}}
QLabel#planWarning[severity="error"] {{
    background-color: {problems_error_bg};
    color: {problems_error_fg};
    border: 1px solid {problems_error_border};
}}
/* Section titles are bold on every platform. A font-only rule leaves the
   native style to draw the box (windows11, macOS); the card look stays in the
   Fusion-only rules. Qt does not propagate a stylesheet font to children, so
   the fields inside keep the regular weight. */
QGroupBox {{
    font-weight: bold;
}}
QListWidget#settingsSidebar {{
    background-color: transparent;
    border: none;
    border-right: 1px solid {border};
    padding: 8px 8px;
    outline: 0;
}}
QListWidget#settingsSidebar::item {{
    padding: 6px 8px;
    border-radius: 6px;
    margin: 1px 0;
}}
QListWidget#settingsSidebar::item:selected {{
    background-color: {sidebar_selected};
    color: palette(window-text);
}}
QListWidget#settingsSidebar::item:hover:!selected:enabled {{
    background-color: {menu_hover};
}}
/* Section headings are the disabled (non-selectable) entries. */
QListWidget#settingsSidebar::item:disabled {{
    color: {muted_text};
    padding-top: 12px;
}}
QFrame#connectionBanner {{
    background-color: {problems_warning_bg};
    border: 1px solid {problems_warning_border};
    border-radius: 4px;
    padding: 8px;
}}
QFrame#connectionBanner QLabel {{
    color: {problems_warning_fg};
}}
QLabel#syncStateLabel[stale="warning"] {{
    color: {problems_warning_fg};
}}
QLabel#mutedHint:disabled {{
    color: {disabled_text};
}}
QLineEdit[error="true"], QComboBox[error="true"], QSpinBox[error="true"] {{
    border: 1px solid {error_text};
}}
"""

# The full Fusion stylesheet template.
_COMMON_QSS = _GENERIC_WIDGET_QSS + _APP_QSS


# Native styles keep their own tooltip, but the width cap still applies so a
# long rich-text tip wraps the same way on every platform.
_NATIVE_TOOLTIP_QSS = """
QToolTip {{
    max-width: 400px;
}}
"""


def _accent_tint(alpha: float) -> str:
    """The system accent as a translucent QSS colour (selection fills)."""
    accent = _get_system_accent()
    return f"rgba({accent.red()}, {accent.green()}, {accent.blue()}, {alpha})"


def _qss_template(native: bool) -> str:
    return _NATIVE_TOOLTIP_QSS + _APP_QSS if native else _COMMON_QSS


def _light_qss(native: bool = False) -> str:
    return _qss_template(native).format(
        border="#D0D0D0",
        group_border="#D0D0D0",
        button_border="#D0D0D0",
        btn_hover="#DCDCDC",
        btn_pressed="#C8C8C8",
        accent=_get_system_accent().name(),
        accent_hover=_get_accent_hover().name(),
        disabled_text="#A0A0A0",
        menu_hover="#E0E0E0",
        error_text="#C0392B",
        muted_text="#6A6A6A",
        success_text="#2EA043",
        card_selected="#EAF5EE",
        card_bg="#FFFFFF",
        sidebar_selected=_accent_tint(0.16),
        # Window frame of the frameless splash/About overlay: a step stronger
        # than the in-app frames (#D0D0D0) so it reads against any desktop.
        window_bg="#F5F5F5",
        window_border="#C0C0C0",
        # Simulation Mode badge: the warning tone of the info banners, so the
        # "nothing is applied" state reads the same everywhere.
        simulation_bg="#FFF3CD",
        simulation_fg="#856404",
        simulation_border="#FFC107",
        # Problems badge: the same warning tone while only conditions hold, and
        # the error tone the toasts use once a transfer is failing.
        problems_warning_bg="#FFF3CD",
        problems_warning_fg="#856404",
        problems_warning_border="#FFC107",
        problems_error_bg="#F8D7DA",
        problems_error_fg="#842029",
        problems_error_border="#DC3545",
    )


def _dark_qss(native: bool = False) -> str:
    return _qss_template(native).format(
        border="#404040",
        # Lighter than the shared border: #404040 sat at ~1.6:1 against the
        # #1E1E1E window and the Settings section frames disappeared.
        group_border="#555555",
        # The button surface is #333333, so the shared #404040 border was
        # invisible; keep the section-frame tone but a step lighter.
        button_border="#666666",
        btn_hover="#3A3A3A",
        btn_pressed="#454545",
        accent=_get_system_accent().name(),
        accent_hover=_get_accent_hover().name(),
        disabled_text="#606060",
        menu_hover="#3A3A3A",
        error_text="#FF6B6B",
        muted_text="#9A9A9A",
        success_text="#3FB950",
        card_selected="#1F2A23",
        card_bg="#222222",
        sidebar_selected=_accent_tint(0.30),
        window_bg="#1E1E1E",
        window_border="#555555",
        simulation_bg="#3A3000",
        simulation_fg="#FFD866",
        simulation_border="#8A6D00",
        problems_warning_bg="#3A3000",
        problems_warning_fg="#FFD866",
        problems_warning_border="#8A6D00",
        problems_error_bg="#3A1418",
        problems_error_fg="#FFB3B8",
        problems_error_border="#8A2A32",
    )


# ─── Public API ──────────────────────────────────────────────────────────────


_REQUESTED_SCHEME = {
    THEME_LIGHT: Qt.ColorScheme.Light,
    THEME_DARK: Qt.ColorScheme.Dark,
}


def apply_theme(app: QApplication, theme: str = THEME_LIGHT, *, platform: str | None = None) -> str:
    """Apply the theme *setting* (light, dark or system) and return the effective one.

    On Windows/macOS the native style draws the chosen scheme itself
    (``QStyleHints.setColorScheme``) and only the app's own widgets are styled;
    elsewhere the app palette and the full Fusion stylesheet are installed.
    """
    if theme not in (THEME_LIGHT, THEME_DARK, THEME_SYSTEM):
        theme = THEME_LIGHT
    native = uses_native_style(platform)
    if native:
        # Before resolving "system": an earlier explicit request would otherwise
        # still be what styleHints().colorScheme() reports.
        hints = app.styleHints()
        if theme == THEME_SYSTEM:
            hints.unsetColorScheme()
        else:
            hints.setColorScheme(_REQUESTED_SCHEME[theme])
    effective = detect_system_theme() if theme == THEME_SYSTEM else theme
    if effective == THEME_DARK:
        if not native:
            app.setPalette(_build_dark_palette())
        app.setStyleSheet(_dark_qss(native))
    else:
        if not native:
            app.setPalette(_build_light_palette())
        app.setStyleSheet(_light_qss(native))
    return effective
