# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Helpers shared by the hsync-desktop test modules.

Kept out of ``conftest.py`` because they are plain functions/classes, not
fixtures; the shared fixtures live in ``conftest.py``.
"""

from __future__ import annotations

import importlib

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QMessageBox

# ``app_settings`` owns the shared getters (``is_p2p_enabled``) the window reads.
_WINDOW_MODULES = (
    importlib.import_module("hsync_desktop.app_settings"),
    *(
        importlib.import_module(f"hsync_desktop.main_window.{name}")
        for name in ("actions", "events", "lifecycle", "start", "trust", "ui", "window")
    ),
)


def _patch_all(monkeypatch, name: str, value) -> None:
    """Patch *name* in every main_window submodule that defines it."""
    for module in _WINDOW_MODULES:
        if hasattr(module, name):
            monkeypatch.setattr(module, name, value)


def _isolate_startup_sweep(monkeypatch) -> None:
    """Keep window tests out of the user's real ``~/HSYNC Sessions``.

    The window schedules the empty-folder sweep at startup; a test that builds
    one must not walk the developer's home nor leave a worker thread it never
    joins.
    """
    monkeypatch.setattr(
        "hsync_desktop.main_window.temporary_share.start_folder_sweep",
        lambda *_a, **_k: None,
    )


def _patch_settings_qsettings(monkeypatch, settings) -> None:
    """Isolate QSettings in every settings consumer the dialog reaches.

    The settings UI opens ``QSettings(SETTINGS_ORG, SETTINGS_APP)`` directly in
    its own submodules *and* through ``load_secret`` in ``crypto`` and
    ``i18n``; without isolation a host's saved values (e.g.
    ``p2p/rendezvous_transport``) leak into the dialog tests and make them depend
    on the machine they run on.
    """
    import pkgutil

    import hsync_desktop.app_settings as app_settings
    import hsync_desktop.crypto as crypto
    import hsync_desktop.i18n as i18n
    import hsync_desktop.preferences.dialog as preferences_dialog
    import hsync_desktop.settings as settings_pkg
    import hsync_desktop.shares.dialog as shares_dialog
    import hsync_desktop.widgets.config_window as config_window

    modules = [app_settings, crypto, i18n, preferences_dialog, shares_dialog, config_window]
    for info in pkgutil.iter_modules(settings_pkg.__path__):
        modules.append(importlib.import_module(f"{settings_pkg.__name__}.{info.name}"))
    for module in modules:
        if hasattr(module, "QSettings"):
            monkeypatch.setattr(module, "QSettings", lambda *a, **k: settings)
        # A module that imported the factory holds its own name for it, which a
        # fixture (``_restore_language``) may already have redirected elsewhere.
        if callable(getattr(module, "app_settings", None)):
            monkeypatch.setattr(module, "app_settings", lambda *a, **k: settings)


TEST_SHARE_ID = "share-under-test"


def flat_target(settings=None, share_id: str = TEST_SHARE_ID):
    """The active share's target: the flat keys, with the share's own accounts.

    *settings* defaults to the store the share editor module opens, so a test
    that patched ``app_settings`` edits that store.
    """
    from hsync_desktop.settings import share_editor
    from hsync_desktop.shares.target import ShareTarget

    store = settings if settings is not None else share_editor.app_settings()
    return ShareTarget(
        settings=store,
        share_id=share_id,
        is_active=True,
        secret_account=lambda key: f"shares/{share_id}/{key}",
    )


def make_share_editor(qtbot=None, *, target=None, **kwargs):
    """A ``ShareEditor`` on *target* (default: ``flat_target()``), owned by qtbot."""
    from hsync_desktop.settings import ShareEditor

    editor = ShareEditor(target=target if target is not None else flat_target(), **kwargs)
    if qtbot is not None:
        qtbot.addWidget(editor)
    return editor


def make_preferences(qtbot=None):
    """A ``PreferencesDialog``, owned by qtbot."""
    from hsync_desktop.preferences import PreferencesDialog

    window = PreferencesDialog()
    if qtbot is not None:
        qtbot.addWidget(window)
    return window


def _settings(tmp_path) -> QSettings:
    s = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    s.setValue("p2p/enabled", True)
    s.setValue("p2p/rendezvous_server_endpoints", "rdv.example.net")
    s.setValue("p2p/rendezvous_server_trust", "ask")
    return s


class _FakeKeyring:
    """In-memory stand-in for the ``keyring`` module.

    Tests never touch the developer's real OS credential store: the autouse
    ``_isolated_credential_store`` fixture installs one of these in its place,
    and a test that needs the platform store opts back in explicitly.
    """

    def __init__(
        self, *, fail_on_write: bool = False, drop_writes: bool = False, fail_on_read: bool = False
    ) -> None:
        self.entries: dict[tuple[str, str], str] = {}
        self.fail_on_write = fail_on_write
        self.drop_writes = drop_writes
        self.fail_on_read = fail_on_read

    def set_password(self, service: str, user: str, password: str) -> None:
        if self.fail_on_write:
            raise RuntimeError("the store is unavailable")
        if not self.drop_writes:
            self.entries[(service, user)] = password

    def get_password(self, service: str, user: str) -> str | None:
        if self.fail_on_read:
            raise RuntimeError("the store is locked")
        return self.entries.get((service, user))

    def delete_password(self, service: str, user: str) -> None:
        if (service, user) not in self.entries:
            raise KeyError("no such entry")
        del self.entries[(service, user)]


def _resolve_dialog(monkeypatch, label: str | None) -> list[int]:
    """Make QMessageBox.exec a no-op recording the call and clickedButton pick *label*.

    *label* None simulates a dialog dismissed without pressing a button (window
    close), for which ``clickedButton()`` is None. Returns the exec-call counter.
    """
    calls: list[int] = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: calls.append(1) or 0)

    def fake_clicked(self):
        if label is None:
            return None
        for button in self.buttons():
            if button.text() == label:
                return button
        return None

    monkeypatch.setattr(QMessageBox, "clickedButton", fake_clicked)
    return calls


class _FakeCompleted:
    """Minimal stand-in for subprocess.CompletedProcess."""

    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def _capture(signal) -> list:
    """Record every emission of *signal* as a tuple of its arguments."""
    received: list = []
    signal.connect(lambda *args: received.append(args))
    return received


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
    """WCAG 2.x contrast ratio between two colours (1.0 to 21.0)."""
    light = max(_relative_luminance(first), _relative_luminance(second))
    dark = min(_relative_luminance(first), _relative_luminance(second))
    return (light + 0.05) / (dark + 0.05)


def _every_desktop_surfaces(dark: bool) -> dict[str, object]:
    """Every built-in desktop look of one brightness, keyed by name (test ids)."""
    from hsync_desktop import themes

    return {
        "adwaita": themes._ADWAITA[dark],
        "yaru": themes._YARU[dark],
        "breeze": themes._BREEZE[dark],
        "native": themes._NEUTRAL[dark],
    }
