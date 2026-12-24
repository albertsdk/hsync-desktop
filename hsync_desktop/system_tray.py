# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
System tray integration for HSYNC Desktop.

Provides a tray icon with context menu for quick access to
Show/Hide, Start/Stop, Preview changes, the notification pause, Settings and Quit.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from hsync_desktop.i18n import register_language_callback, tr
from hsync_desktop.icons import ICONS_DIR
from hsync_desktop.platform_ui import preferences_entry, uses_native_menu_bar
from hsync_desktop.themes import COLOR_DISCONNECTED, COLOR_WAITING

_APP_ICON_FILE = "hsync-desktop.svg"
_MARK_ICON_FILE = "hsync-mark.svg"

# Connection status → i18n key, shared by the tooltip builder.
_STATUS_KEYS = {
    "connected": "status.connected",
    "transferring": "status.transferring",
    "disconnected": "status.disconnected",
    "connecting": "status.connecting",
    "waiting": "status.waiting",
    "stopping": "status.stopping",
    "error": "status.error",
    "stopped": "status.stopped",
}


# Tray icon look per link state: the app icon as-is while the link is up, grey
# while idle/stopped, a badge while waiting or failing.
_ICON_STATE_BY_STATUS = {
    "connected": "connected",
    "transferring": "connected",
    "connecting": "waiting",
    "waiting": "waiting",
    "stopping": "waiting",
    "error": "error",
}
_ICON_STATES = ("connected", "waiting", "error", "idle")
_TRAY_SIZES = (16, 22, 24, 32, 48, 64)
_BADGE_COLORS = {"waiting": COLOR_WAITING, "error": COLOR_DISCONNECTED}
# Opacity of the idle macOS template glyph: the menu bar's own convention for an
# inactive status item.
_IDLE_MASK_OPACITY = 0.45


def _icon_state(status: str) -> str:
    return _ICON_STATE_BY_STATUS.get(status, "idle")


def _render_svg(name: str, size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(ICONS_DIR / name)).render(painter)
    painter.end()
    return image


def _badge_rect(size: int) -> QRectF:
    diameter = size * 0.5
    return QRectF(size - diameter, size - diameter, diameter, diameter)


def _colour_pixmap(state: str, size: int) -> QPixmap:
    """The app icon, greyed when idle, with a coloured corner badge."""
    image = _render_svg(_APP_ICON_FILE, size)
    if state == "idle":
        image = image.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(
            QImage.Format.Format_ARGB32_Premultiplied
        )
        _restore_alpha(image, _render_svg(_APP_ICON_FILE, size))
    pixmap = QPixmap.fromImage(image)
    color = _BADGE_COLORS.get(state)
    if color is not None:
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = _badge_rect(size)
        painter.setBrush(color)
        painter.setPen(QPen(QColor("#FFFFFF"), max(1.0, size / 16)))
        painter.drawEllipse(rect.adjusted(1, 1, -1, -1))
        painter.end()
    return pixmap


def _restore_alpha(image: QImage, source: QImage) -> None:
    """Copy *source*'s alpha onto *image* (a greyscale conversion drops it)."""
    painter = QPainter(image)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    painter.drawImage(0, 0, source)
    painter.end()


def _mask_pixmap(state: str, size: int) -> QPixmap:
    """The black logomark for a macOS template image, the state in its shape.

    A template image is drawn by the menu bar in its own colour, so the state
    cannot be a colour: idle is dimmed, waiting a ring badge, error a solid one.
    """
    image = _render_svg(_MARK_ICON_FILE, size)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = _badge_rect(size)
    if state in _BADGE_COLORS:
        # Clear a margin around the badge so it reads against the glyph.
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        painter.setBrush(QColor("#000000"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(rect)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        inner = rect.adjusted(size / 16, size / 16, -size / 16, -size / 16)
        if state == "error":
            painter.setBrush(QColor("#000000"))
            painter.drawEllipse(inner)
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            pen_width = max(1.0, size / 16)
            painter.setPen(QPen(QColor("#000000"), pen_width))
            half = pen_width / 2
            painter.drawEllipse(inner.adjusted(half, half, -half, -half))
    elif state == "idle":
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.fillRect(image.rect(), QColor(0, 0, 0, round(255 * _IDLE_MASK_OPACITY)))
    painter.end()
    return QPixmap.fromImage(image)


def _make_icon(state: str, *, mask: bool) -> QIcon:
    """The tray icon for *state* at every size a tray asks for."""
    render = _mask_pixmap if mask else _colour_pixmap
    result = QIcon()
    for size in _TRAY_SIZES:
        result.addPixmap(render(state, size))
    if mask:
        result.setIsMask(True)
    return result


def tray_is_reachable(tray: QSystemTrayIcon | None) -> bool:
    """Whether *tray* is shown and a tray host can actually display it.

    ``isVisible`` reports only the icon's own flag: with no host (GNOME on
    Wayland without the AppIndicator extension) it stays ``True`` while nothing
    is on screen, so neither a hidden window nor a balloon could be reached.
    """
    return tray is not None and tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable()


class SystemTray(QSystemTrayIcon):
    """System tray icon with context menu."""

    # Signals for menu actions
    toggle_window = Signal()
    start_requested = Signal()
    preview_changes_requested = Signal()
    stop_requested = Signal()
    shares_requested = Signal()
    preferences_requested = Signal()
    wizard_requested = Signal()
    about_requested = Signal()
    open_folder_requested = Signal()
    quit_requested = Signal()
    # A system notification raised by this icon was clicked: the window must come
    # forward. Qt forwards the platform event (a balloon/notification-centre
    # click) through ``messageClicked``; this signal spells out what the window
    # should do with it.
    notification_clicked = Signal()
    # Silence every system notification for the given number of seconds, or end
    # that silence now.
    pause_notifications_requested = Signal(int)
    resume_notifications_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mask = uses_native_menu_bar()
        self._icons = {state: _make_icon(state, mask=mask) for state in _ICON_STATES}
        self.setIcon(self._icons["idle"])

        # Track whether the main window is currently visible
        self._window_visible = False

        # Context menu. The order follows the desktop convention for a status
        # icon: current state, window/folder navigation, run controls, the
        # configuration flows, app info, then Quit.
        # Parent the menu to the main window: QSystemTrayIcon does not own a
        # context menu, and a top-level QMenu left alive past the window is a
        # classic PySide shutdown abort. The Python reference keeps it alive if
        # no QWidget parent was supplied (tests construct ``SystemTray()``).
        menu = QMenu(parent)
        self._menu = menu
        # The run entries carry a tooltip (see below); a menu shows them only
        # when asked, and QMenu defaults to off.
        menu.setToolTipsVisible(True)

        # The state line is a label, not an action: the icon and the tooltip
        # carry the same fact, and naming it keeps the menu readable when the
        # icon is small.
        self._act_status = QAction("", menu)
        self._act_status.setEnabled(False)
        menu.addAction(self._act_status)
        menu.addSeparator()

        self._act_show = QAction(tr("tray.show"), menu)
        self._act_show.triggered.connect(self.toggle_window.emit)
        menu.addAction(self._act_show)

        # Navigation, not a run control: opening the synced folder from a
        # tray-only window is the everyday shortcut of a sync agent.
        self._act_open_folder = QAction(tr("tray.open_folder"), menu)
        self._act_open_folder.triggered.connect(self.open_folder_requested.emit)
        self._act_open_folder.setEnabled(False)
        menu.addAction(self._act_open_folder)

        menu.addSeparator()

        self._act_start = QAction(tr("tray.start"), menu)
        self._act_start.setToolTip(tr("tip.start"))
        self._act_start.triggered.connect(self.start_requested.emit)
        menu.addAction(self._act_start)

        self._act_stop = QAction(tr("tray.stop"), menu)
        self._act_stop.triggered.connect(self.stop_requested.emit)
        self._act_stop.setEnabled(False)
        menu.addAction(self._act_stop)

        self._act_preview_changes = QAction(tr("tray.preview_changes"), menu)
        self._act_preview_changes.setToolTip(tr("tip.preview_changes"))
        self._act_preview_changes.triggered.connect(self.preview_changes_requested.emit)
        menu.addAction(self._act_preview_changes)

        # Muting must not cost a trip to Settings: the pause lives where the
        # icon is, the way every mainstream sync client offers it.
        self._menu_notifications = QMenu(tr("tray.notifications"), menu)
        self._act_pause_30 = QAction(tr("tray.notifications_pause_30"), self._menu_notifications)
        self._act_pause_30.triggered.connect(
            lambda: self.pause_notifications_requested.emit(30 * 60)
        )
        self._menu_notifications.addAction(self._act_pause_30)
        self._act_pause_60 = QAction(tr("tray.notifications_pause_60"), self._menu_notifications)
        self._act_pause_60.triggered.connect(
            lambda: self.pause_notifications_requested.emit(60 * 60)
        )
        self._menu_notifications.addAction(self._act_pause_60)
        # Only meaningful while a pause runs; the timer below retires it on its
        # own, so the entry can never outlive the silence it describes.
        self._act_resume = QAction(tr("tray.notifications_resume"), self._menu_notifications)
        self._act_resume.setVisible(False)
        self._act_resume.triggered.connect(self.resume_notifications_requested.emit)
        self._menu_notifications.addAction(self._act_resume)
        menu.addMenu(self._menu_notifications)
        self._notifications_paused = False
        self._pause_timer = QTimer(self)
        self._pause_timer.setSingleShot(True)
        self._pause_timer.timeout.connect(self.clear_notifications_paused)

        menu.addSeparator()
        self._act_shares = QAction(tr("tray.shares"), menu)
        self._act_shares.triggered.connect(self.shares_requested.emit)
        menu.addAction(self._act_shares)

        self._act_preferences = QAction(tr(preferences_entry().label_key), menu)
        self._act_preferences.triggered.connect(self.preferences_requested.emit)
        menu.addAction(self._act_preferences)

        self._act_setup_wizard = QAction(tr("tray.setup_wizard"), menu)
        self._act_setup_wizard.triggered.connect(self.wizard_requested.emit)
        menu.addAction(self._act_setup_wizard)

        menu.addSeparator()
        # App info: the About window is the same one the Help menu opens.
        self._act_about = QAction(tr("menu.help.about"), menu)
        self._act_about.triggered.connect(self.about_requested.emit)
        menu.addAction(self._act_about)

        menu.addSeparator()
        self._act_quit = QAction(tr("tray.quit"), menu)
        self._act_quit.triggered.connect(self.quit_requested.emit)
        menu.addAction(self._act_quit)

        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)
        self.messageClicked.connect(self.notification_clicked.emit)

        # Track current status for tooltip updates
        self._current_status = "stopped"
        # Simulation Mode note in the tooltip (set by the main window).
        self._simulation = False
        # The window's "last sync" wording, mirrored so the tooltip answers the
        # same question the status bar does while the window is closed.
        self._last_sync = ""
        self._act_status.setText(self._status_text())
        self._update_tooltip()

        # Register for language change notifications
        register_language_callback(self._apply_translations)

    # ── Public helpers ───────────────────────────────────────────────────

    def update_status(self, status: str) -> None:
        """Update the tray icon, the state line and the tooltip."""
        self._current_status = status
        self.setIcon(self._icons[_icon_state(status)])
        self._act_status.setText(self._status_text())
        self._update_tooltip()

    def _status_text(self) -> str:
        """Translated label of the current link state (the disabled state line)."""
        return tr(_STATUS_KEYS.get(self._current_status, "status.unknown"))

    def set_open_folder_enabled(self, enabled: bool) -> None:
        """Enable the "open synced folder" entry when a folder can be opened."""
        self._act_open_folder.setEnabled(enabled)

    def set_simulation(self, simulation: bool) -> None:
        """Append the Simulation Mode note to the tooltip while it is active."""
        self._simulation = simulation
        self._update_tooltip()

    def _update_tooltip(self) -> None:
        """Tray tooltip: app, connection status, last sync and, if active, the mode."""
        key = _STATUS_KEYS.get(self._current_status, self._current_status)
        text = f"HSYNC Desktop - {tr(key)}"
        if self._last_sync:
            text += f"\n{self._last_sync}"
        if self._simulation:
            text += f" ({tr('simulation.badge')})"
        self.setToolTip(text)

    def set_last_sync(self, text: str) -> None:
        """Mirror the window's last-sync headline into the tray tooltip."""
        self._last_sync = text
        self._update_tooltip()

    def set_running(self, running: bool) -> None:
        """Update the run actions; the comparison entry is set by the window.

        ``set_preview_changes_enabled`` carries the window's own rule (a
        comparison in flight disables it), so this method must not touch it: the
        comparison answers while a sync runs too.
        """
        self._act_start.setEnabled(not running)
        self._act_stop.setEnabled(running)

    def set_preview_changes_enabled(self, enabled: bool) -> None:
        """Mirror the window's "can compare now" rule for the tray entry."""
        self._act_preview_changes.setEnabled(enabled)

    def set_preview_changes_tooltip(self, text: str) -> None:
        """Show the window's state-dependent wording on the comparison entry.

        The entry means the same in both engine states, but *how* it answers
        changes with the state, and only the window knows which one holds.
        """
        self._act_preview_changes.setToolTip(text)

    def set_stopping(self) -> None:
        """Disable the run actions while a stop is in flight.

        The run is still alive until the engine reports its exit, so Start must
        stay disabled too. ``set_running(False)`` restores the menu afterwards.
        """
        self._act_start.setEnabled(False)
        self._act_preview_changes.setEnabled(False)
        self._act_stop.setEnabled(False)

    def set_window_visible(self, visible: bool) -> None:
        """Update the Show/Minimize action text based on window visibility."""
        self._window_visible = visible
        self._act_show.setText(tr("tray.minimize") if visible else tr("tray.show"))

    def set_temporary_locked(self, locked: bool, *, can_restart: bool = False) -> None:
        """Gate the tray controls while a temporary share owns the engine.

        Start exists only to restart an exited session; Stop enters the typed end
        flow; Preview, Shares and the setup wizard stay disabled. The
        preferences stay available: nothing in them affects the session.
        """
        if not locked:
            self._act_preview_changes.setEnabled(True)
            self._act_shares.setEnabled(True)
            self._act_setup_wizard.setEnabled(True)
            return
        self._act_start.setEnabled(can_restart)
        self._act_stop.setEnabled(True)
        self._act_preview_changes.setEnabled(False)
        self._act_shares.setEnabled(False)
        self._act_setup_wizard.setEnabled(False)

    def set_start_enabled(self, enabled: bool) -> None:
        """Enable or disable the Start entry in the tray menu.

        The comparison entry has its own rule (it answers while a sync runs too),
        set by ``set_preview_changes_enabled``.
        """
        self._act_start.setEnabled(enabled)

    def show_notifications_paused(self, seconds: int) -> None:
        """Show the Resume entry for as long as the pause lasts."""
        self._notifications_paused = True
        self._act_resume.setVisible(True)
        self._pause_timer.start(max(int(seconds * 1000), 1))

    def clear_notifications_paused(self) -> None:
        """Retire the Resume entry: the pause ended, or the user ended it."""
        self._notifications_paused = False
        self._pause_timer.stop()
        self._act_resume.setVisible(False)

    @property
    def notifications_paused(self) -> bool:
        """True while the menu offers *Resume notifications*."""
        return self._notifications_paused

    def _apply_translations(self) -> None:
        """Apply i18n translations to menu items."""
        self._act_show.setText(tr("tray.minimize") if self._window_visible else tr("tray.show"))
        self._act_start.setText(tr("tray.start"))
        self._act_start.setToolTip(tr("tip.start"))
        self._act_preview_changes.setText(tr("tray.preview_changes"))
        # Default wording only: the window overwrites it with the state-dependent
        # text (``set_preview_changes_tooltip``).
        self._act_preview_changes.setToolTip(tr("tip.preview_changes"))
        self._menu_notifications.setTitle(tr("tray.notifications"))
        self._act_pause_30.setText(tr("tray.notifications_pause_30"))
        self._act_pause_60.setText(tr("tray.notifications_pause_60"))
        self._act_resume.setText(tr("tray.notifications_resume"))
        self._act_stop.setText(tr("tray.stop"))
        self._act_shares.setText(tr("tray.shares"))
        self._act_preferences.setText(tr(preferences_entry().label_key))
        self._act_setup_wizard.setText(tr("tray.setup_wizard"))
        self._act_open_folder.setText(tr("tray.open_folder"))
        self._act_about.setText(tr("menu.help.about"))
        self._act_status.setText(self._status_text())
        self._act_quit.setText(tr("tray.quit"))
        self._update_tooltip()

    # ── Slots ────────────────────────────────────────────────────────────

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_window.emit()
