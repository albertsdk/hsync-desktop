# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Main entry point for HSYNC Desktop.
"""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

from hsync_desktop.app_settings import app_settings
from hsync_desktop.config import (
    APP_DISPLAY_NAME,
    MINIMIZED_FLAG,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from hsync_desktop.main_window import MainWindow

# How long the first-launch welcome overlay stays on top (ms). The main window
# is already visible underneath, so this only controls the branding stay.
SPLASH_MS = 1500


def _stdout_is_usable() -> bool:
    """Whether writing to ``sys.stdout`` reaches a console or a redirection."""
    stream = sys.stdout
    return stream is not None and not getattr(stream, "closed", False)


def _attach_console_stream() -> bool:
    """Rebind ``sys.stdout`` to the launching console (Windows only).

    A GUI-subsystem executable has no console of its own, so PyInstaller leaves
    ``sys.stdout`` as ``None`` when the app is started from cmd/PowerShell;
    attaching to the parent console and reopening ``CONOUT$`` makes
    ``--version``/``--help`` visible and redirectable like any other CLI. Returns
    False when there is no parent console (started from Explorer) or off Windows,
    so the caller falls back to a dialog.
    """
    if os.name != "nt":
        return False
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        if not kernel32.AttachConsole(-1):
            return False
        sys.stdout = open("CONOUT$", "w", encoding="utf-8")
        return True
    except (AttributeError, OSError, ValueError):
        return False


def _report_early(text: str) -> None:
    """Emit early CLI *text*: to the console, or to a dialog when there is none.

    ``--version``/``--help`` are answered before Qt starts (see
    ``_handle_early_cli_args``), so a plain stream is kept whenever one exists —
    scripting and redirected output keep working. A windowed build without a
    usable stream (Windows started from Explorer, any ``--windowed`` macOS
    ``.app``) would otherwise print into nothing, so it shows a dialog instead.
    """
    if _stdout_is_usable():
        print(text)
        return
    if _attach_console_stream() and _stdout_is_usable():
        print(text)
        return

    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication.instance()
    if app is None:
        # Held in a local so the application outlives the modal box.
        app = QApplication([])
    QMessageBox.information(None, APP_DISPLAY_NAME, text)


def _handle_early_cli_args(argv: list[str]) -> int | None:
    """Handle ``--version``/``--help`` without initialising Qt.

    Creating a ``QApplication`` loads the platform theme integration, which
    on some GNOME releases aborts the process when the bundled GLib reads a
    host ``xsettings`` schema that no longer contains the ``antialiasing``
    key. ``--version`` must never pay that price: answer directly.
    """
    if "--version" in argv or "-V" in argv:
        from hsync_desktop import __version__

        _report_early(f"hsync-desktop {__version__}")
        return 0
    if "--help" in argv or "-h" in argv:
        _report_early(
            f"Usage: hsync-desktop [--version] [--help] [{MINIMIZED_FLAG}]\n"
            "HSYNC Desktop - Cross-platform GUI for HSYNC Client."
        )
        return 0
    return None


def _should_start_minimized(argv: list[str], tray_available: bool) -> bool:
    """Whether to start hidden in the tray (``--minimized`` + a usable tray).

    The OS autostart entry launches the app with ``--minimized``. Starting
    hidden without a system tray would leave the process with no way to be
    reached, so the flag is ignored when no tray is available.
    """
    return MINIMIZED_FLAG in argv and tray_available


def _should_show_splash(settings: QSettings) -> bool:
    """First launch only: never shown before and no folder configured yet.

    The ``path/local`` check keeps an existing installation from seeing the
    welcome overlay again after an upgrade (``ui/splash_shown`` is a new key).
    """
    if bool(settings.value("ui/splash_shown", False, bool)):
        return False
    return not str(settings.value("path/local", "", str)).strip()


def _harden_linux_gsettings() -> None:
    """Keep Qt off the host GNOME theme integration on Linux.

    The ``gtk3`` platform-theme plugin reads the host GSettings schemas with
    the GLib bundled by PyInstaller; when the host
    ``org.gnome.settings-daemon.plugins.xsettings`` schema drops a key Qt
    expects (``antialiasing``), GLib raises a fatal ``GLib-GIO-ERROR`` that
    aborts the process before the GUI appears. Forcing the built-in
    ``generic`` theme plugin keeps Qt on its own defaults (the app applies
    its own light/dark QSS anyway). The host's configured fonts are applied
    explicitly instead (``hsync_desktop/fonts.py::apply_system_fonts``).
    Only the frozen build bundles GLib: run from a Python environment, Qt keeps
    the host integration (GTK file dialogs, the desktop colour scheme). Respects
    an explicit user value.
    """
    if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
        os.environ.setdefault("QT_QPA_PLATFORMTHEME", "generic")


def _install_sigint_handler(window: MainWindow) -> None:
    """Make Ctrl+C quit through the normal path instead of interrupting a slot.

    Qt owns the main loop, so CPython's default SIGINT handling raises
    ``KeyboardInterrupt`` inside whatever slot happens to be running: PySide6
    logs a traceback and the app keeps running (Ctrl+C appears to do nothing).
    Route SIGINT to ``MainWindow._quit`` — the same path as the tray "Quit"
    action, including the confirmation while a sync is running — and keep a fast
    no-op timer so the interpreter keeps ticking and runs the handler promptly
    while the C++ event loop is busy.
    """
    import signal

    from PySide6.QtCore import QTimer

    def _on_sigint(_signum: int, _frame: object) -> None:
        window._quit()

    signal.signal(signal.SIGINT, _on_sigint)

    tick = QTimer(window)  # parented to the window so it is not garbage-collected
    tick.timeout.connect(lambda: None)
    tick.start(200)


def _install_shutdown_handlers(app: QApplication, window: MainWindow) -> None:
    """Stop the engine cleanly on termination signals and at session end.

    Neither has a user to answer a prompt: both take
    ``MainWindow.shutdown_unattended``. A SIGHUP the parent chose to ignore
    (``nohup``) stays ignored. Call after ``_install_sigint_handler``, whose
    timer lets the interpreter run signal handlers promptly.
    """
    import signal

    from PySide6.QtCore import QTimer

    app.commitDataRequest.connect(lambda _manager: window.shutdown_unattended())

    def _on_signal(_signum: int, _frame: object) -> None:
        # Leave the interrupted slot before tearing the window down.
        QTimer.singleShot(0, window.shutdown_unattended)

    for name in ("SIGTERM", "SIGHUP"):
        number = getattr(signal, name, None)
        if number is None:
            continue
        if name == "SIGHUP" and signal.getsignal(number) == signal.SIG_IGN:
            continue
        signal.signal(number, _on_signal)


def _install_dock_reopen(
    app: QApplication,
    window: MainWindow,
    reveal: Callable[[], None],
    platform: str | None = None,
) -> None:
    """Show the hidden window again when the app is activated (macOS).

    Closing to the menu bar hides the window but keeps the Dock icon, and a
    Dock click is how a Mac user asks for the window back. Qt has no "reopen"
    signal: the activation the click causes is the one to answer.
    """
    if (platform or sys.platform) != "darwin":
        return
    from PySide6.QtCore import Qt

    def _on_state(state: Qt.ApplicationState) -> None:
        if state == Qt.ApplicationState.ApplicationActive and not window.isVisible():
            reveal()

    app.applicationStateChanged.connect(_on_state)


def _configure_app(app: QApplication) -> None:
    """Set the app identity used by QSettings, the window manager and the taskbar.

    ``setDesktopFileName`` ties the window's WM_CLASS (X11) / app_id (Wayland) to
    the installed ``hsync-desktop.desktop`` (whose ``StartupWMClass`` and ``Icon``
    are ``hsync-desktop``), and ``setWindowIcon`` provides the X11 window icon, so
    the taskbar shows the app icon instead of a generic one.
    """
    from hsync_desktop import __version__
    from hsync_desktop.icons import icon, install_dialog_button_icons

    app.setApplicationName(APP_DISPLAY_NAME)
    app.setOrganizationName("HSYNC")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("hsync-desktop")
    app.setWindowIcon(icon("hsync-desktop"))
    # Every Yes/No and Ok/Cancel dialog uses the app icons, not the platform's.
    install_dialog_button_icons(app)


def main(argv: list[str] | None = None) -> int:
    """Application entry point."""
    args = list(sys.argv[1:] if argv is None else argv)
    early = _handle_early_cli_args(args)
    if early is not None:
        return early

    _harden_linux_gsettings()

    from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

    from hsync_desktop import __version__
    from hsync_desktop.engine import BinaryVersionProbe, HsyncEngine, is_binary_version_compatible
    from hsync_desktop.fonts import apply_system_fonts
    from hsync_desktop.foreground import app_in_foreground
    from hsync_desktop.i18n import init_language, tr
    from hsync_desktop.main_window import MainWindow
    from hsync_desktop.notifications import NotificationManager
    from hsync_desktop.platform_ui import uses_desktop_portal
    from hsync_desktop.portal_notifications import PortalNotifier
    from hsync_desktop.settings import (
        get_saved_font_scale,
        get_theme_setting,
        secure_config_file,
    )
    from hsync_desktop.single_instance import SingleInstance
    from hsync_desktop.splash_screen import SplashScreen
    from hsync_desktop.system_tray import SystemTray
    from hsync_desktop.themes import apply_theme
    from hsync_desktop.widgets.tooltips import install_tooltip_wrap_filter

    app = QApplication([sys.argv[0], *(a for a in args if a != MINIMIZED_FLAG)])
    _configure_app(app)
    # Qt only word-wraps rich-text tooltips; the QSS max-width would otherwise
    # clip long plain-text tips (see hsync_desktop/widgets/tooltips.py).
    install_tooltip_wrap_filter(app)
    # Follow the desktop's configured fonts (the generic platform theme we force
    # on Linux does not read them; see hsync_desktop/fonts.py).
    apply_system_fonts(app, get_saved_font_scale())
    app.setQuitOnLastWindowClosed(False)  # keep running in tray

    # Launched by the OS autostart entry: show only the tray, not the window
    # (unless there is no tray, in which case the window must be shown).
    start_minimized = _should_start_minimized(args, QSystemTrayIcon.isSystemTrayAvailable())

    # Ensure only one instance runs at a time
    single_instance = SingleInstance(app)
    if not single_instance.try_start():
        # Another instance is already running - we signaled it to activate
        return 0

    # Tighten permissions on the QSettings config file (owner-only) in case a
    # previous run created it world-readable.
    secure_config_file()

    # Initialize i18n (must be done before any widget creation)
    init_language()

    # Apply saved theme
    apply_theme(app, get_theme_setting())

    # Create core components
    engine = HsyncEngine()

    # First create window, then pass it to tray
    window = MainWindow(engine, None)  # temp: no tray yet
    tray = SystemTray(window)
    # Now update window with tray and connect tray signals
    window._tray = tray
    tray.toggle_window.connect(window._toggle_visibility)
    # A click on a system notification brings the app forward: the notification
    # only exists while the window is hidden, minimised or in the background.
    tray.notification_clicked.connect(window._on_notification_clicked)
    tray.start_requested.connect(window._on_start)
    tray.preview_changes_requested.connect(window._on_preview_changes)
    tray.stop_requested.connect(window._on_stop)
    tray.shares_requested.connect(window._open_shares)
    tray.preferences_requested.connect(window._open_preferences)
    tray.wizard_requested.connect(window._open_setup_wizard)
    tray.about_requested.connect(window._show_about)
    tray.open_folder_requested.connect(window._open_share_folder)
    tray.quit_requested.connect(window._quit)
    tray.pause_notifications_requested.connect(window._on_pause_notifications)
    tray.resume_notifications_requested.connect(window._on_resume_notifications)
    # Create the notifier now that tray is available. Routine notifications are
    # suppressed while the main window is in the foreground. The window adopts it
    # (``attach_notifier``): that is the one wiring point, so the engine's cycle
    # feed and the tray pause reach the object that actually emits.
    # Where a tray host is optional (Linux, the BSDs) notifications go through the
    # desktop portal first, so they still arrive with no tray icon on screen.
    portal = PortalNotifier(parent=window) if uses_desktop_portal() else None
    if portal is not None:
        portal.clicked.connect(window._on_notification_clicked)
    window.attach_notifier(
        NotificationManager(
            tray,
            # The app counts as "in front" while one of its own dialogs holds the
            # focus, not only when the main window is the active one: otherwise a
            # modal (preview summary, settings, a warning box) made the window look
            # backgrounded and the same message was also pushed to the system tray.
            is_foreground=lambda: app_in_foreground(window),
            portal=portal,
        )
    )
    # The window built its actions with no tray attached, so its enablement rules
    # never reached the tray menu: hand the real state over now, or the tray
    # advertises entries the window would refuse.
    window._update_menu_state()

    # Ctrl+C must shut down cleanly rather than interrupt a random slot.
    _install_sigint_handler(window)
    _install_shutdown_handlers(app, window)

    # Connect single instance activation to window
    def activate_window() -> None:
        window.show()
        window.raise_()
        window.activateWindow()
        # Update tray menu text when window becomes visible
        tray.set_window_visible(True)

    single_instance.activate_requested.connect(activate_window)
    _install_dock_reopen(app, window, activate_window)

    # Reveal the window immediately (a splash must never delay the app), then:
    # * first launch only: a short, click-dismissible welcome overlay, whose
    #   finished signal opens the setup wizard — so the StaysOnTop overlay is
    #   never stacked above the modal wizard;
    # * later launches: no overlay, the wizard hook runs directly.
    # The app stays hidden when the OS autostart entry launched it in the tray;
    # a later manual launch still reveals the window through the single-instance
    # activation signal above.
    if not start_minimized:
        activate_window()
        settings = app_settings()
        if _should_show_splash(settings):
            settings.setValue("ui/splash_shown", True)
            settings.sync()
            splash = SplashScreen()
            splash.finished.connect(window.maybe_show_setup_wizard)
            splash.show_and_dismiss(SPLASH_MS)
        else:
            window.maybe_show_setup_wizard()

    tray.show()

    # Warn if the bundled hsync-client binary is a different major version than
    # this GUI. The two are built and shipped together; a major mismatch means
    # the CLI contract the engine relies on may have changed (version coupling).
    # The probe runs asynchronously (QProcess, cached in QSettings), so it never
    # blocks startup: the warning appears once the result is available.
    probe = BinaryVersionProbe(engine.binary_path, window)

    def _warn_on_mismatch(binary_version: str) -> None:
        if binary_version and not is_binary_version_compatible(binary_version):
            QMessageBox.warning(
                None,
                tr("notif.version_mismatch"),
                tr("notif.version_mismatch_msg")
                .replace("{binary}", binary_version)
                .replace("{expected}", __version__),
            )

    probe.finished.connect(_warn_on_mismatch)
    probe.start()

    # Opt-in release check (ADR-0048). A launch from the OS autostart entry
    # (``--minimized``) stays in the tray, so its check is deferred to the first
    # time the window is revealed instead of popping a dialog over a background
    # start; either way a manual check never postpones it (``updates.py``).
    window.schedule_startup_update_check(deferred=start_minimized)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
