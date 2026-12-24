# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Theme management for HSYNC Desktop.

Light and dark themes. Windows and macOS keep their native Qt style and get
only the app's own widget rules; Linux gets the app palette plus the full Fusion
stylesheet (see ``hsync_desktop/platform_ui.py``), coloured like the desktop's
own apps (``theme_surfaces``): Adwaita, Ubuntu's Yaru, or the Plasma scheme.
"""

from __future__ import annotations

import os
import sys
from configparser import ConfigParser
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from hsync_desktop import platform_ui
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

# GNOME 47+ names its accent (``org.gnome.desktop.interface accent-color``); these
# are the matching libadwaita ``accent_bg_color`` values.
_GNOME_ACCENTS = {
    "blue": "#3584E4",
    "teal": "#2190A4",
    "green": "#3A944A",
    "yellow": "#C88800",
    "orange": "#ED5B00",
    "red": "#E62D42",
    "pink": "#D56199",
    "purple": "#9141AC",
    "slate": "#6F8396",
}


def _kde_rgb(parser: ConfigParser, section: str, key: str) -> QColor | None:
    """A ``kdeglobals`` colour (``r,g,b``), or ``None`` when absent or malformed."""
    parts = parser.get(section, key, fallback="").split(",")
    if len(parts) < 3:
        return None
    try:
        color = QColor(*(int(part) for part in parts[:3]))
    except ValueError:
        return None
    return color if color.isValid() else None


def _kde_accent() -> QColor | None:
    """The Plasma accent: ``AccentColor``, else the selection colour (``r,g,b``)."""
    parser = read_ini(config_home() / "kdeglobals")
    if parser is None:
        return None
    for section, key in (("General", "AccentColor"), ("Colors:Selection", "BackgroundNormal")):
        color = _kde_rgb(parser, section, key)
        if color is not None:
            return color
    return None


def _linux_desktop_accent() -> QColor | None:
    """The desktop accent, read from the host settings.

    Qt's palette cannot provide it: the hardened ``generic`` platform theme
    (``main.py::_harden_linux_gsettings``) hands every app Fusion's default
    highlight, whatever the desktop is set to.
    """
    # Local import: ``fonts`` owns the host gsettings reader (see
    # ``_linux_desktop_is_dark``).
    from hsync_desktop.fonts import _gsettings_values

    name = _strip_gvariant(_gsettings_values(("accent-color",)).get("accent-color"))
    if name in _GNOME_ACCENTS:
        return QColor(_GNOME_ACCENTS[name])
    return _kde_accent()


def reset_system_accent() -> None:
    """Forget the cached accent so the next theme application reads it again."""
    global _system_accent
    _system_accent = None


def _get_system_accent() -> QColor:
    """Get the system's accent/highlight color, with fallback to blue."""
    global _system_accent
    if _system_accent is None:
        desktop = _linux_desktop_accent() if not uses_native_style() else None
        app = QApplication.instance()
        if desktop is not None:
            _system_accent = desktop
        elif app and isinstance(app, QApplication):
            # Get highlight color from system palette before we override it
            _system_accent = app.palette().color(QPalette.ColorRole.Highlight)
        else:
            _system_accent = QColor("#0078D4")  # Fallback blue
    return _system_accent


def _relative_luminance(color: QColor) -> float:
    """WCAG relative luminance of ``color``."""

    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (
        0.2126 * channel(color.red())
        + 0.7152 * channel(color.green())
        + 0.0722 * channel(color.blue())
    )


# The dark text used on a light accent: the dark theme's window text tone.
_DARK_ON_ACCENT = QColor("#1E1E1E")
# White stays on the accent while it reaches WCAG's minimum for UI components.
_ON_ACCENT_MIN_CONTRAST = 3.0


def on_accent_color(accent: QColor | None = None) -> QColor:
    """The text and glyph colour for a surface filled with ``accent``.

    White, as the desktops draw on their own accents, while it keeps WCAG's
    3:1 for UI components; a light accent (Windows' dark-mode accents, Breeze
    blue, macOS yellow) gets dark text instead, which reads far better there.
    Defaults to the live system accent.
    """
    lum = _relative_luminance(accent if accent is not None else _get_system_accent())
    return (
        QColor("#FFFFFF")
        if 1.05 / (lum + 0.05) >= _ON_ACCENT_MIN_CONTRAST
        else QColor(_DARK_ON_ACCENT)
    )


def _get_accent_hover() -> QColor:
    """Get a darker version of the accent color for hover states."""
    accent = _get_system_accent()
    return accent.darker(115)


# Status colors
COLOR_CONNECTED = QColor("#2EA043")
COLOR_DISCONNECTED = QColor("#CF222E")
COLOR_WAITING = QColor("#BF8700")
# No run: a resting state, not a failure, so neutral rather than red.
COLOR_STOPPED = QColor("#6E7781")


@dataclass(frozen=True)
class Surfaces:
    """A theme's background and text colours (``#rrggbb``), one desktop's look.

    The borders, hover fills and dimmed text are not listed: the stylesheet
    derives them by mixing ``window_text`` into ``window`` (``_mix``), as
    libadwaita does, so they stay consistent with whatever desktop supplied
    the surfaces.
    """

    dark: bool
    window: str
    window_text: str
    view: str
    view_alt: str
    view_text: str
    button: str
    button_text: str
    card: str
    tooltip: str
    tooltip_text: str


def _mix(base: str, top: str, amount: float) -> str:
    """``top`` laid over ``base`` at ``amount`` opacity, as an opaque colour."""
    a, b = QColor(base), QColor(top)
    channels = (
        round(x + (y - x) * amount)
        for x, y in ((a.red(), b.red()), (a.green(), b.green()), (a.blue(), b.blue()))
    )
    return QColor(*channels).name()


def _libadwaita(
    dark: bool, *, window: str, text: str, view: str, card: str, popover: str
) -> Surfaces:
    """Surfaces from libadwaita's named colours (``@define-color …_bg_color``).

    libadwaita has no alternate row colour and fills buttons with the text at
    10 %; both are derived the same way here.
    """
    return Surfaces(
        dark=dark,
        window=window,
        window_text=text,
        view=view,
        view_alt=_mix(view, text, 0.04),
        view_text=text,
        button=_mix(window, text, 0.10),
        button_text=text,
        card=card,
        tooltip=popover,
        tooltip_text=text,
    )


# Stock libadwaita. Its light text is rgb(0 0 6 / 80%) and its dark cards are
# white at 8 %, flattened here over the window colour.
_ADWAITA = {
    False: _libadwaita(
        False,
        window="#fafafb",
        text=_mix("#fafafb", "#000006", 0.80),
        view="#ffffff",
        card="#ffffff",
        popover="#ffffff",
    ),
    True: _libadwaita(
        True,
        window="#222226",
        text="#ffffff",
        view="#1d1d20",
        card=_mix("#222226", "#ffffff", 0.08),
        popover="#36363a",
    ),
}

# Ubuntu's libadwaita with the Yaru stylesheet (gtk-theme ``Yaru*``): neutral
# greys instead of Adwaita's blue-tinted ones; the view colour is stock.
_YARU = {
    False: _libadwaita(
        False,
        window="#fafafa",
        text="#3d3d3d",
        view="#ffffff",
        card="#ffffff",
        popover="#fafafa",
    ),
    True: _libadwaita(
        True,
        window="#2c2c2c",
        text="#f7f7f7",
        view="#1d1d20",
        card=_mix("#2c2c2c", "#ffffff", 0.08),
        popover="#3e3e3e",
    ),
}

# Plasma's Breeze schemes: what KDE itself uses for a key ``kdeglobals`` omits.
_BREEZE = {
    False: Surfaces(
        dark=False,
        window="#eff0f1",
        window_text="#232629",
        view="#ffffff",
        view_alt="#f7f7f7",
        view_text="#232629",
        button="#fcfcfc",
        button_text="#232629",
        card="#ffffff",
        tooltip="#f7f7f7",
        tooltip_text="#232629",
    ),
    True: Surfaces(
        dark=True,
        window="#202326",
        window_text="#fcfcfc",
        view="#141618",
        view_alt="#1d1f22",
        view_text="#fcfcfc",
        button="#292c30",
        button_text="#fcfcfc",
        card="#141618",
        tooltip="#292c30",
        tooltip_text="#fcfcfc",
    ),
}

# Windows and macOS keep the native palette; these only colour the app's own
# widgets there (``_APP_QSS``).
_NEUTRAL = {
    False: Surfaces(
        dark=False,
        window="#f5f5f5",
        window_text="#1e1e1e",
        view="#ffffff",
        view_alt="#f0f0f0",
        view_text="#1e1e1e",
        button="#e8e8e8",
        button_text="#1e1e1e",
        card="#ffffff",
        tooltip="#ffffff",
        tooltip_text="#1e1e1e",
    ),
    True: Surfaces(
        dark=True,
        window="#1e1e1e",
        window_text="#d4d4d4",
        view="#252526",
        view_alt="#2d2d2d",
        view_text="#d4d4d4",
        button="#333333",
        button_text="#d4d4d4",
        card="#222222",
        tooltip="#2d2d2d",
        tooltip_text="#d4d4d4",
    ),
}

# Surfaces field → ``kdeglobals`` colour.
_KDE_KEYS = {
    "window": ("Colors:Window", "BackgroundNormal"),
    "window_text": ("Colors:Window", "ForegroundNormal"),
    "view": ("Colors:View", "BackgroundNormal"),
    "view_alt": ("Colors:View", "BackgroundAlternate"),
    "view_text": ("Colors:View", "ForegroundNormal"),
    "button": ("Colors:Button", "BackgroundNormal"),
    "button_text": ("Colors:Button", "ForegroundNormal"),
    "tooltip": ("Colors:Tooltip", "BackgroundNormal"),
    "tooltip_text": ("Colors:Tooltip", "ForegroundNormal"),
}


def _kde_surfaces(dark: bool) -> Surfaces:
    """The Plasma colour scheme from ``kdeglobals``, over Breeze's defaults.

    A scheme of the other brightness (the app forced to light on a dark
    desktop, or the reverse) is not used: Breeze's own light or dark variant
    is, so the app still looks like a KDE app.
    """
    breeze = _BREEZE[dark]
    parser = read_ini(config_home() / "kdeglobals")
    if parser is None:
        return breeze
    found = {field: _kde_rgb(parser, *where) for field, where in _KDE_KEYS.items()}
    window = found["window"]
    if window is not None and (window.lightness() < 128) != dark:
        return breeze

    def pick(field: str) -> str:
        color = found[field]
        return color.name() if color is not None else str(getattr(breeze, field))

    return Surfaces(
        dark=dark,
        window=pick("window"),
        window_text=pick("window_text"),
        view=pick("view"),
        view_alt=pick("view_alt"),
        view_text=pick("view_text"),
        button=pick("button"),
        button_text=pick("button_text"),
        # Kirigami draws its cards in the View colour set.
        card=pick("view"),
        tooltip=pick("tooltip"),
        tooltip_text=pick("tooltip_text"),
    )


def _linux_desktop_surfaces(dark: bool) -> Surfaces | None:
    """The host desktop's surfaces, or ``None`` for stock Adwaita.

    The hardened ``generic`` platform theme (``main.py::_harden_linux_gsettings``)
    leaves Qt with Fusion's palette, and libadwaita does not publish its
    colours, so the desktop is identified and its known values used: the Plasma
    scheme on KDE, Yaru when GNOME's ``gtk-theme`` names it (Ubuntu).
    """
    # Local import: ``fonts`` owns the host probes (see ``_linux_desktop_is_dark``).
    from hsync_desktop.fonts import _gsettings_values

    if platform_ui.desktop() == platform_ui.KDE:
        return _kde_surfaces(dark)
    theme = _strip_gvariant(_gsettings_values(("gtk-theme",)).get("gtk-theme"))
    if theme.startswith("yaru"):
        return _YARU[dark]
    return None


def theme_surfaces(dark: bool, *, native: bool = False) -> Surfaces:
    """The surfaces to draw a light or dark theme with on this platform."""
    if native:
        return _NEUTRAL[dark]
    return _linux_desktop_surfaces(dark) or _ADWAITA[dark]


def build_palette(surfaces: Surfaces) -> QPalette:
    """The Fusion palette for ``surfaces``, with the live system accent.

    ``QPalette(button, window)`` derives the bevel roles (``Light`` …
    ``Shadow``) from the button colour. ``Highlight`` is always the system
    accent, so both themes track the desktop's accent colour, and
    ``HighlightedText`` follows it (``on_accent_color``).
    """
    palette = QPalette(QColor(surfaces.button), QColor(surfaces.window))
    roles = {
        QPalette.ColorRole.Window: surfaces.window,
        QPalette.ColorRole.WindowText: surfaces.window_text,
        QPalette.ColorRole.Base: surfaces.view,
        QPalette.ColorRole.AlternateBase: surfaces.view_alt,
        QPalette.ColorRole.Text: surfaces.view_text,
        QPalette.ColorRole.Button: surfaces.button,
        QPalette.ColorRole.ButtonText: surfaces.button_text,
        QPalette.ColorRole.ToolTipBase: surfaces.tooltip,
        QPalette.ColorRole.ToolTipText: surfaces.tooltip_text,
        QPalette.ColorRole.PlaceholderText: _mix(surfaces.view, surfaces.view_text, 0.50),
        QPalette.ColorRole.Link: "#58A6FF" if surfaces.dark else "#0969DA",
        QPalette.ColorRole.LinkVisited: "#BC8CFF" if surfaces.dark else "#8250DF",
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.ColorRole.Highlight, _get_system_accent())
    palette.setColor(QPalette.ColorRole.HighlightedText, on_accent_color())
    return palette


# ─── Global QSS ─────────────────────────────────────────────────────────────

# Rules for Qt's own widget classes. They are applied only under Fusion (Linux):
# any stylesheet rule on a widget class makes Qt draw that class through the
# stylesheet engine, so on Windows/macOS these would replace the native
# ``windows11``/``macos`` rendering with a generic look.
_GENERIC_WIDGET_QSS = """
QToolTip {{
    background-color: {tooltip_bg};
    color: {tooltip_text};
    padding: 4px 8px;
    border: 1px solid {tooltip_border};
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
    color: {on_accent};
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
/* Fields on a section card: the dark views are darker than the cards, so a
   dark field gets the card lifted by its text, as libadwaita fills entries.
   A non-editable combo box is drawn as a button and needs no rule. */
QGroupBox QLineEdit, QGroupBox QAbstractSpinBox, QGroupBox QComboBox:editable {{
    background-color: {field_bg};
    placeholder-text-color: {field_placeholder};
}}
QGroupBox QLineEdit:disabled, QGroupBox QAbstractSpinBox:disabled,
QGroupBox QComboBox:editable:disabled {{
    background-color: {field_disabled_bg};
    color: {field_disabled_text};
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
    color: {on_accent};
    border: none;
}}
QPushButton#primaryButton:hover {{
    background-color: {accent_hover};
}}
/* The main window's one primary action (Start), set while it is enabled. */
QPushButton[primary="true"] {{
    background-color: {accent};
    color: {on_accent};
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
    color: {on_accent};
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
QFrame#settingsSidebarPane {{
    border: none;
    border-right: 1px solid {border};
}}
QListWidget#settingsSidebar {{
    background-color: transparent;
    border: none;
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


# Status tones: the app's own, the same on every desktop.
_STATUS_TONES = {
    False: {
        "error_text": "#C0392B",
        "success_text": "#2EA043",
        # Simulation Mode badge: the warning tone of the info banners, so the
        # "nothing is applied" state reads the same everywhere.
        "simulation_bg": "#FFF3CD",
        "simulation_fg": "#856404",
        "simulation_border": "#FFC107",
        # Problems badge: the same warning tone while only conditions hold, and
        # the error tone the toasts use once a transfer is failing.
        "problems_warning_bg": "#FFF3CD",
        "problems_warning_fg": "#856404",
        "problems_warning_border": "#FFC107",
        "problems_error_bg": "#F8D7DA",
        "problems_error_fg": "#842029",
        "problems_error_border": "#DC3545",
    },
    True: {
        "error_text": "#FF6B6B",
        "success_text": "#3FB950",
        "simulation_bg": "#3A3000",
        "simulation_fg": "#FFD866",
        "simulation_border": "#8A6D00",
        "problems_warning_bg": "#3A3000",
        "problems_warning_fg": "#FFD866",
        "problems_warning_border": "#8A6D00",
        "problems_error_bg": "#3A1418",
        "problems_error_fg": "#FFB3B8",
        "problems_error_border": "#8A2A32",
    },
}


def build_stylesheet(surfaces: Surfaces, *, native: bool = False) -> str:
    """The app stylesheet for ``surfaces``; ``native`` drops the Qt widget rules.

    Lines and fills are ``window_text`` over ``window`` at libadwaita's
    opacities (borders 20 %, hover 15 %, pressed 30 %, dimmed text), with
    two kept stronger for contrast: section frames and the splash frame at
    30 % (2:1 on the window in the dark themes) and button outlines at 35 %
    (2:1 on the button fill).
    """
    window, text = surfaces.window, surfaces.window_text
    tones = _STATUS_TONES[surfaces.dark]
    frame = _mix(window, text, 0.30)
    card, field_text = surfaces.card, surfaces.view_text
    # Light cards are already as light as a field; the outline sets it apart.
    field = _mix(card, field_text, 0.10) if surfaces.dark else surfaces.view
    return _qss_template(native).format(
        field_bg=field,
        # WCAG AA (4.5:1) on the field.
        field_placeholder=_mix(field, field_text, 0.72),
        field_disabled_bg=_mix(card, field_text, 0.04),
        field_disabled_text=_mix(card, field_text, 0.45),
        border=_mix(window, text, 0.20),
        group_border=frame,
        button_border=_mix(window, text, 0.35),
        btn_hover=_mix(window, text, 0.15),
        btn_pressed=_mix(window, text, 0.30),
        accent=_get_system_accent().name(),
        accent_hover=_get_accent_hover().name(),
        on_accent=on_accent_color().name(),
        disabled_text=_mix(window, text, 0.40),
        menu_hover=_mix(window, text, 0.10),
        # WCAG AA (4.5:1) on the window and on the cards.
        muted_text=_mix(window, text, 0.75),
        card_selected=_mix(window, tones["success_text"], 0.12),
        card_bg=surfaces.card,
        # The palette's ToolTipBase/ToolTipText, framed like the windows.
        tooltip_bg=surfaces.tooltip,
        tooltip_text=surfaces.tooltip_text,
        tooltip_border=_mix(surfaces.tooltip, surfaces.tooltip_text, 0.30),
        sidebar_selected=_accent_tint(0.30 if surfaces.dark else 0.16),
        # Frame of the frameless splash/About overlay.
        window_bg=window,
        window_border=frame,
        **tones,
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
    surfaces = theme_surfaces(effective == THEME_DARK, native=native)
    if not native:
        app.setPalette(build_palette(surfaces))
    app.setStyleSheet(build_stylesheet(surfaces, native=native))
    return effective
