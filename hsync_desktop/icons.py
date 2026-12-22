# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Icon management for HSYNC Desktop.

Provides cross-platform icon support with consistent appearance:
- Always uses bundled SVG icons when available for uniformity across platforms
- Falls back to system theme icons only when no bundled icon exists

Usage:
    from hsync_desktop.icons import icon

    btn.setIcon(icon("network-cloud"))
    tab.setIcon(icon("emblem-synchronizing"))
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QObject, QRect, QSize, Qt
from PySide6.QtGui import QIcon, QIconEngine, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox, QStyleOption


def _is_dark_theme() -> bool:
    """Check if the current application theme is dark.

    Compares the text color luminance with the background color luminance.
    """
    app = QApplication.instance()
    if not app or not isinstance(app, QApplication):
        return False
    palette = app.palette()
    bg = palette.color(QPalette.ColorRole.Window)
    # Use luminance formula: darker backgrounds have lower luminance
    luminance = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
    return luminance < 128


def is_dark_theme() -> bool:
    """Whether the application palette is dark right now (see ``_is_dark_theme``)."""
    return _is_dark_theme()


THEME_ICON_COLOR_LIGHT = "#424242"
THEME_ICON_COLOR_DARK = "#e0e0e0"


def theme_icon_color() -> str:
    """The ``currentColor`` an uncoloured bundled icon is drawn with right now."""
    return THEME_ICON_COLOR_DARK if _is_dark_theme() else THEME_ICON_COLOR_LIGHT


class _ThemedSvgEngine(QIconEngine):
    """Draws a bundled SVG with its ``currentColor`` resolved at paint time.

    An icon coloured once at creation keeps the old theme's colour on every widget
    that already holds it (a dark glyph on a dark background after a live theme
    switch). Resolving the colour when Qt asks for a pixmap makes every open
    window follow the theme on the repaint the stylesheet change triggers. A
    ``custom_color`` is fixed and ignores the theme.
    """

    def __init__(self, svg_text: str, custom_color: str | None) -> None:
        super().__init__()
        self._svg_text = svg_text
        self._custom_color = custom_color
        self._pixmaps: dict[tuple[int, int, QIcon.Mode, str], QPixmap] = {}

    def _render(self, size: QSize, mode: QIcon.Mode) -> QPixmap:
        color = self._custom_color or theme_icon_color()
        key = (size.width(), size.height(), mode, color)
        cached = self._pixmaps.get(key)
        if cached is not None:
            return cached
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        renderer = QSvgRenderer(QByteArray(self._svg_text.replace("currentColor", color).encode()))
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        if mode == QIcon.Mode.Disabled:
            app = QApplication.instance()
            if isinstance(app, QApplication):
                pixmap = app.style().generatedIconPixmap(mode, pixmap, QStyleOption())
        if len(self._pixmaps) >= _MAX_ENGINE_PIXMAPS:
            self._pixmaps.clear()
        self._pixmaps[key] = pixmap
        return pixmap

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        return self._render(size, mode)

    def scaledPixmap(
        self, size: QSize, mode: QIcon.Mode, state: QIcon.State, scale: float
    ) -> QPixmap:
        pixmap = QPixmap(self._render(size * scale, mode))
        pixmap.setDevicePixelRatio(scale)
        return pixmap

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        scale = painter.device().devicePixelRatioF() if painter.device() else 1.0
        painter.drawPixmap(rect, self._render(rect.size() * scale, mode))

    def clone(self) -> QIconEngine:
        return _ThemedSvgEngine(self._svg_text, self._custom_color)


# Sizes x modes x themes one icon realistically renders; a bound, not a tuning.
_MAX_ENGINE_PIXMAPS = 32


def _load_themed_svg(svg_path: Path, custom_color: str | None = None) -> QIcon:
    """Load a bundled SVG whose ``currentColor`` follows the theme (or *custom_color*)."""
    try:
        svg_content = svg_path.read_text(encoding="utf-8")
    except OSError:
        return QIcon()
    return QIcon(_ThemedSvgEngine(svg_content, custom_color))


# Directory containing fallback icons
ICONS_DIR = Path(__file__).parent / "resources" / "icons"

# Side of the square used by the header icon labels (folder / sync direction /
# remote endpoint). The labels are fixed to this size, so every pixmap drawn
# there must be rendered at the same size: QLabel does not scale, it centers and
# clips, which turned an edge-to-edge glyph (the cloud) into a blob.
HEADER_ICON_PX = 24

# Glyph of the header's group/endpoint slot while a temporary share runs: the
# session's users, on a clock (the share ends with the session). It must differ
# from the LAN glyph of a persistent p2p share, because a temporary session is its
# own kind of share and can also run through a discovery server; the reach never
# changes this glyph, it is named in the tooltip.
TEMPORARY_SHARE_ICON = "share-temporary"

# Mapping of FreeDesktop icon names to fallback filenames
# Add entries here when you add custom fallback icons
_FALLBACK_MAP: dict[str, str] = {
    # Tab icons
    "network-cloud": "network-cloud.svg",
    "emblem-synchronizing": "emblem-synchronizing.svg",
    "network-p2p": "network-p2p.svg",
    # Temporary share (header group/endpoint slot, see TEMPORARY_SHARE_ICON)
    TEMPORARY_SHARE_ICON: "share-temporary.svg",
    "utilities-log-viewer": "utilities-log-viewer.svg",
    "preferences-desktop-theme": "preferences-desktop-theme.svg",
    "preferences-other": "preferences-other.svg",
    # Action icons
    "folder-open": "folder-open.svg",
    "document-save": "document-save.svg",
    "application-exit": "application-exit.svg",
    "system-search": "system-search.svg",
    "view-filter": "view-filter.svg",
    "view-refresh": "view-refresh.svg",
    "media-playback-start": "media-playback-start.svg",
    "media-playback-stop": "media-playback-stop.svg",
    "preferences-system": "preferences-system.svg",
    # List/record actions (shares manager)
    "list-add": "list-add.svg",
    "edit-copy": "edit-copy.svg",
    "edit-rename": "edit-rename.svg",
    "edit-delete": "edit-delete.svg",
    "edit-clear": "edit-clear.svg",
    # Navigation icons
    "go-previous": "go-previous.svg",
    "go-next": "go-next.svg",
    "go-up": "go-up.svg",
    # Sync direction icons
    "sync-bidirectional": "sync-bidirectional.svg",
    "sync-upload": "sync-upload.svg",
    "sync-download": "sync-download.svg",
    # Window icons
    "window-close": "window-close.svg",
    # Contextual help affordance (the settings tab guide link)
    "help-about": "help-about.svg",
    # Dialog action icons
    "dialog-cancel": "dialog-cancel.svg",
    "dialog-ok": "dialog-ok.svg",
    # Password visibility toggles
    "view-visible": "view-visible.svg",
    "view-hidden": "view-hidden.svg",
    # File type icons (FreeDesktop MIME type names)
    "folder": "folder.svg",
    "image-x-generic": "image-x-generic.svg",
    "audio-x-generic": "audio-x-generic.svg",
    "video-x-generic": "video-x-generic.svg",
    "x-office-spreadsheet": "x-office-spreadsheet.svg",
    "x-office-presentation": "x-office-presentation.svg",
    "x-office-document": "x-office-document.svg",
    "package-x-generic": "package-x-generic.svg",
    "text-x-script": "text-x-script.svg",
    "application-certificate": "application-certificate.svg",
    "font-x-generic": "font-x-generic.svg",
    "application-x-executable": "application-x-executable.svg",
    "text-x-generic": "text-x-generic.svg",
    # Role icons
    "role-master": "role-master.svg",
    "role-client": "role-client.svg",
    # Wizard mode icons
    "backup": "backup.svg",
    "people": "people.svg",
    # Application icon (bundled brand icon; full-colour, not themed)
    "hsync-desktop": "hsync-desktop.svg",
}


def _has_icon_theme() -> bool:
    """Check if the system has a usable icon theme.

    Returns True on Linux with a desktop environment,
    False on Windows/macOS or headless Linux.
    """
    # Windows and macOS don't have FreeDesktop icon themes
    if sys.platform in ("win32", "darwin"):
        return False

    # On Linux, check if there's a theme set
    theme = QIcon.themeName()
    # hicolor is the fallback theme with minimal icons
    return bool(theme and theme != "hicolor")


# Cache for icons, keyed by (name, is_dark_theme, custom_color)
_icon_cache: dict[tuple[str, bool, str | None], QIcon] = {}

# Maximum cache size to prevent memory issues
_MAX_CACHE_SIZE = 256


def icon(name: str) -> QIcon:
    """Get an icon by FreeDesktop name.

    Always uses bundled icons when available for cross-platform consistency.
    SVG icons are themed based on the current application theme (light/dark).
    Falls back to system theme icons if no bundled icon exists.

    Args:
        name: FreeDesktop icon name (e.g., "network-cloud")

    Returns:
        QIcon instance (may be null if no icon found)

    Example:
        btn.setIcon(icon("network-cloud"))
    """
    return _get_icon_impl(name, None)


def themed_icon(name: str, color: str) -> QIcon:
    """Get an icon with a custom color.

    Args:
        name: FreeDesktop icon name (e.g., "media-playback-start")
        color: Custom color in hex format (e.g., "#FFFFFF" or "#2EA043")

    Returns:
        QIcon instance with the custom color applied

    Example:
        btn.setIcon(themed_icon("media-playback-start", "#FFFFFF"))
    """
    return _get_icon_impl(name, color)


def _get_icon_impl(name: str, custom_color: str | None) -> QIcon:
    """Internal implementation for getting icons with optional custom color."""
    is_dark = _is_dark_theme()
    cache_key = (name, is_dark, custom_color)

    if cache_key in _icon_cache:
        return _icon_cache[cache_key]

    # If cache is too large, clear old entries (FIFO-style approximation)
    if len(_icon_cache) >= _MAX_CACHE_SIZE:
        # Remove approximately 25% of oldest entries
        keys_to_remove = list(_icon_cache.keys())[: _MAX_CACHE_SIZE // 4]
        for key in keys_to_remove:
            del _icon_cache[key]

    # Always prefer bundled icons for cross-platform uniformity
    fallback_name = _FALLBACK_MAP.get(name)
    if fallback_name:
        fallback_path = ICONS_DIR / fallback_name
        if fallback_path.exists():
            result = _load_themed_svg(fallback_path, custom_color)
            _icon_cache[cache_key] = result
            return result

    # Fallback to system theme if no bundled icon
    if _has_icon_theme():
        theme_icon = QIcon.fromTheme(name)
        if not theme_icon.isNull():
            _icon_cache[cache_key] = theme_icon
            return theme_icon

    # Last resort: try fromTheme anyway (might work on some systems)
    result = QIcon.fromTheme(name)
    _icon_cache[cache_key] = result
    return result


def clear_icon_cache() -> None:
    """Clear the icon cache. Call this when the theme changes."""
    _icon_cache.clear()


def style_ok_cancel_button_box(
    button_box: QDialogButtonBox,
    *,
    accept_text_key: str = "settings.save",
    accept_icon_key: str = "document-save",
    cancel_text_key: str = "settings.cancel",
) -> None:
    """Label and icon a standard OK/Cancel ``QDialogButtonBox`` with the app theme.

    The accept button is presented as Apply or Save (the label named by
    ``accept_text_key``) and Cancel with the translated labels, both using the
    bundled app-theme icons, so the buttons never fall back to the platform
    theme's icons or the (untranslated) Qt standard labels. The icon follows the
    action: the floppy (``document-save``) means *save to disk*, so an **Apply**
    caller passes ``accept_icon_key="dialog-ok"`` (the app's confirm idiom)
    instead. Applied by the name prompt, the bandwidth dialog, the trusted-keys
    Add dialogs, the ``.hsyncignore`` editor save and the translations
    sub-dialog; any other box is covered app-wide by
    :func:`install_dialog_button_icons`.
    """
    from hsync_desktop.i18n import tr

    ok = button_box.button(QDialogButtonBox.StandardButton.Ok)
    if ok is not None:
        ok.setText(tr(accept_text_key))
        ok.setIcon(icon(accept_icon_key))
    cancel = button_box.button(QDialogButtonBox.StandardButton.Cancel)
    if cancel is not None:
        cancel.setText(tr(cancel_text_key))
        cancel.setIcon(icon("dialog-cancel"))


# ── Dialog-button icon policy ────────────────────────────────────────────────

# Qt assigns no icon to a QMessageBox/QDialogButtonBox standard button; a
# platform theme may paint its own (system) icon instead. The app's helpers
# (``widgets/dialogs.py``, :func:`style_ok_cancel_button_box`) set the app icons
# explicitly; this policy fills the app icon in for every button left without
# one, so a Yes/No or Ok/Cancel choice is consistent on every platform. The
# standard enum values are shared between ``QMessageBox`` and
# ``QDialogButtonBox`` (both use the ``QDialogButtonBox`` constants), so one
# table covers both.
_STANDARD_BUTTON_ICON = {
    QDialogButtonBox.StandardButton.Ok.value: "dialog-ok",
    QDialogButtonBox.StandardButton.Yes.value: "dialog-ok",
    QDialogButtonBox.StandardButton.Save.value: "document-save",
    QDialogButtonBox.StandardButton.Apply.value: "dialog-ok",
    QDialogButtonBox.StandardButton.No.value: "dialog-cancel",
    QDialogButtonBox.StandardButton.Cancel.value: "dialog-cancel",
    QDialogButtonBox.StandardButton.Close.value: "dialog-cancel",
    QDialogButtonBox.StandardButton.Discard.value: "edit-delete",
    QDialogButtonBox.StandardButton.Retry.value: "view-refresh",
}

_BUTTON_ROLE_ICON = {
    QDialogButtonBox.ButtonRole.AcceptRole.value: "dialog-ok",
    QDialogButtonBox.ButtonRole.YesRole.value: "dialog-ok",
    QDialogButtonBox.ButtonRole.ApplyRole.value: "dialog-ok",
    QDialogButtonBox.ButtonRole.RejectRole.value: "dialog-cancel",
    QDialogButtonBox.ButtonRole.NoRole.value: "dialog-cancel",
    QDialogButtonBox.ButtonRole.DestructiveRole.value: "edit-delete",
}


class _DialogButtonIconFilter(QObject):
    """Fill in the app icon on a dialog button that has none, as its box shows."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.Show:
            return False
        if isinstance(obj, (QMessageBox, QDialogButtonBox)):
            for button in obj.buttons():
                if not button.icon().isNull():
                    continue  # an explicit icon (helpers) wins
                name = _STANDARD_BUTTON_ICON.get(obj.standardButton(button).value) or (
                    _BUTTON_ROLE_ICON.get(obj.buttonRole(button).value)
                )
                if name:
                    button.setIcon(icon(name))
        return False


_dialog_button_icon_filter: _DialogButtonIconFilter | None = None


def install_dialog_button_icons(app: QApplication) -> None:
    """Install the app-wide dialog-button icon policy and keep a reference.

    ``installEventFilter`` does not take ownership, so the filter is also stored
    at module level.
    """
    global _dialog_button_icon_filter
    _dialog_button_icon_filter = _DialogButtonIconFilter()
    app.installEventFilter(_dialog_button_icon_filter)
