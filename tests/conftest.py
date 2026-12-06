# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Shared pytest fixtures for the hsync-desktop test suite.

Provides ``autouse`` fixtures that guarantee a clean environment for every test,
preventing state leakage between tests — especially critical for Qt-based
projects where a stray ``QApplication`` or registered callback can cascade.
"""

import tempfile
from collections.abc import Generator

import pytest
from PySide6.QtCore import QSettings

from tests._helpers import _FakeKeyring, _patch_all, _patch_settings_qsettings, _settings

# Redirect the default ``QSettings(SETTINGS_ORG, SETTINGS_APP)`` store before any
# test (or import) opens it: a test that forgets to patch ``QSettings`` would
# otherwise write the developer's real ``~/.config`` (several tests call
# ``set_language("en")``, which persists the preference).
_SETTINGS_SANDBOX = tempfile.TemporaryDirectory(prefix="hsync-desktop-tests-")
for _format in (QSettings.Format.NativeFormat, QSettings.Format.IniFormat):
    QSettings.setPath(_format, QSettings.Scope.UserScope, _SETTINGS_SANDBOX.name)
    QSettings.setPath(_format, QSettings.Scope.SystemScope, _SETTINGS_SANDBOX.name)


@pytest.fixture(autouse=True)
def _release_qt_objects_left_in_frames() -> Generator[None]:
    """Let a test that kept a bare ``Widget()`` in a local actually dispose of it.

    A test that never hands its widget to ``qtbot.addWidget`` keeps it reachable
    from its own frame, so pytest postpones that frame's reference cleanup to
    interpreter exit, after PySide6 has destroyed the ``QApplication``: the
    wrapper then points at freed C++ memory and the process segfaults *after* a
    green run (CI reported ``passed`` and then ``Segmentation fault (core
    dumped)``). Deleting the C++ object here drops the wrapper with it.
    """
    frames_before = {id(frame) for frame in _live_frames()}
    yield
    import gc

    import shiboken6
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    ours = [
        obj
        for frame in _live_frames()
        if id(frame) not in frames_before
        for obj in _frame_locals(frame)
        if isinstance(obj, QObject) and obj is not app and shiboken6.isValid(obj)
    ]
    for obj in ours:
        obj.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()


def _live_frames():
    """Yield the frames of the current thread, outermost last."""
    import sys

    frame = sys._getframe()
    while frame is not None:
        yield frame
        frame = frame.f_back


def _frame_locals(frame):
    """Return one frame's locals, tolerating a dead frame."""
    try:
        return list(frame.f_locals.values())
    except RuntimeError:
        return []


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Destroy every widget still alive before PySide tears the app down.

    At interpreter exit ``PySide::destroyQCoreApplication`` walks the remaining
    wrappers and deletes the ones whose C++ object Qt already freed, which
    segfaults *after* a green run (PySide6 6.12: exit 139 on Linux and macOS, 1
    on Windows). Deleting them here, while their C++ side is still alive, leaves
    that teardown nothing to crash on. A survivor is reported instead of hidden:
    it would crash the next interpreter exit the same way.
    """
    survivors = _destroy_live_widgets()
    if survivors:
        print(
            f"\n{len(survivors)} Qt widget(s) outlived the session cleanup: "
            f"{sorted({type(widget).__name__ for widget in survivors})}"
        )
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def _destroy_live_widgets(passes: int = 3) -> list:
    """Delete every live widget, returning those that refused to die."""
    import gc

    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return []

    for _ in range(passes):
        live = _live_widgets()
        if not live:
            return []
        for widget in live:
            widget.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        gc.collect()
    return _live_widgets()


def _live_widgets() -> list:
    """Return the widget wrappers whose C++ object still exists."""
    import gc

    import shiboken6
    from PySide6.QtWidgets import QWidget

    return [obj for obj in gc.get_objects() if isinstance(obj, QWidget) and shiboken6.isValid(obj)]


@pytest.fixture(autouse=True)
def _isolated_credential_store(monkeypatch) -> Generator[None]:
    """Never let a test touch the developer's real OS credential store.

    ``hsync_desktop.crypto`` writes secrets to the platform store by default;
    without this every settings test would create entries in the developer's
    keyring. A test that exercises the platform store itself overrides the
    patch explicitly.
    """
    import hsync_desktop.crypto as crypto

    monkeypatch.setattr(crypto, "_keyring", _FakeKeyring())
    monkeypatch.setattr(crypto, "_keyring_warned", False)
    yield


@pytest.fixture
def dialog(qtbot, monkeypatch, settings):
    """A SettingsDialog with isolated QSettings, registered with qtbot.

    Without isolation a host's saved values (e.g. ``p2p/rendezvous_transport``)
    would make the dialog tests depend on the machine they run on.
    """
    from hsync_desktop.settings import SettingsDialog

    _patch_settings_qsettings(monkeypatch, settings)
    dlg = SettingsDialog()
    qtbot.addWidget(dlg)
    return dlg


@pytest.fixture
def settings(tmp_path):
    """An isolated QSettings store with the p2p pre-flight defaults."""
    return _settings(tmp_path)


@pytest.fixture
def window(qtbot, monkeypatch, settings):
    """A MainWindow with QSettings and binary rendezvous patched."""
    from hsync_desktop.engine import HsyncEngine
    from hsync_desktop.main_window import MainWindow

    _patch_all(monkeypatch, "QSettings", lambda *a, **k: settings)
    # The window's own settings readers (settings/cli_args, dialog, ...) open
    # their own QSettings: isolate those too, or a host setting would leak
    # into the test expectations.
    _patch_settings_qsettings(monkeypatch, settings)
    # The last-sync stamp persists into QSettings (``hsync_desktop/sync_stamp.py``):
    # without this a cycle simulated by a test would write the host's own file.
    import hsync_desktop.sync_stamp as sync_stamp_module

    monkeypatch.setattr(sync_stamp_module, "QSettings", lambda *a, **k: settings)
    _patch_all(monkeypatch, "find_hsync_binary", lambda: "/fake/hsync")
    engine = HsyncEngine(binary_path="/fake/hsync")
    win = MainWindow(engine)
    qtbot.addWidget(win)
    return win


@pytest.fixture(autouse=True)
def _reset_i18n_callbacks() -> Generator[None]:
    """Clear registered language-change callbacks before and after each test.

    The ``i18n._language_change_callbacks`` list is module-level state.  A test
    that registers a callback and crashes before removing it would leak a stale
    closure into later tests.  This fixture ensures the list is always clean.
    """
    import hsync_desktop.i18n as i18n

    i18n._language_change_callbacks.clear()
    yield
    i18n._language_change_callbacks.clear()


@pytest.fixture(autouse=True)
def _restore_language(monkeypatch, tmp_path) -> Generator[None]:
    """Restore the interface language after a test that switched it.

    ``i18n`` keeps the active language in module state, so a test that leaves it
    switched would retranslate every later test. ``set_language`` persists the
    preference too, so the restore writes to a throwaway store instead of the
    host's settings.
    """
    from PySide6.QtCore import QSettings

    from hsync_desktop import i18n

    previous = i18n.get_language()
    store = QSettings(str(tmp_path / "language.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(i18n, "QSettings", lambda *a, **k: store)
    yield
    i18n.set_language(previous)


@pytest.fixture(autouse=True)
def _restore_app_font() -> Generator[None]:
    """Restore the application font after a test that scales it.

    The UI-font tests call ``QApplication.setFont``; a leaked larger font changes
    every widget's size hint and breaks later layout assertions that assume the
    default metrics.
    """
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    saved = QFont(app.font()) if app is not None else None
    yield
    if app is not None and saved is not None:
        app.setFont(saved)


class _FakeAutostart:
    """Stand-in for ``hsync_desktop.autostart`` used by the dialog tests.

    Guarantees no test ever writes to (or reads from) the real per-user
    autostart location. ``fail`` makes ``set_enabled`` raise, to exercise the
    dialog's failure path.
    """

    def __init__(self) -> None:
        self.supported = True
        self.enabled = False
        self.fail = False
        self.calls: list[bool] = []

    def is_supported(self) -> bool:
        return self.supported

    def is_enabled(self) -> bool:
        return self.enabled

    def set_enabled(self, enabled: bool) -> None:
        self.calls.append(enabled)
        if self.fail:
            raise OSError("denied")
        self.enabled = enabled


@pytest.fixture(autouse=True)
def fake_autostart(monkeypatch) -> _FakeAutostart:
    """Replace the dialog/wizard autostart module with an isolated fake."""
    import hsync_desktop.settings.dialog as dialog_mod
    import hsync_desktop.wizard.apply as apply_mod

    fake = _FakeAutostart()
    monkeypatch.setattr(dialog_mod, "autostart", fake)
    monkeypatch.setattr(apply_mod, "autostart", fake)
    return fake
