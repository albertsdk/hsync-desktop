# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Every per-share key the Settings dialog writes is in the share registry.

``ShareStore`` snapshots and restores only ``SHARE_KEYS``: a key the dialog
writes under a share prefix but the registry lacks stays in the flat keys
across a switch, so every share silently inherits the last value written.
"""

from __future__ import annotations

from hsync_desktop.settings import dialog as dialog_mod
from hsync_desktop.settings.dialog import SettingsDialog
from hsync_desktop.shares.keys import SHARE_KEYS, SHARE_PREFIXES
from tests._helpers import _patch_settings_qsettings, _settings

# Every writer of ``SettingsDialog._persist`` except ``appearance``, which holds
# the application-wide preferences.
_SHARE_AREAS = ("connection", "sync", "advanced", "p2p", "output")


def test_the_dialog_writes_no_unregistered_share_key(qtbot, monkeypatch, tmp_path):
    store = _settings(tmp_path)
    _patch_settings_qsettings(monkeypatch, store)
    monkeypatch.setattr(dialog_mod, "QSettings", lambda *a, **k: store)
    dlg = SettingsDialog()
    qtbot.addWidget(dlg)

    for area in _SHARE_AREAS:
        dlg._persist(area)

    written = {key for key in store.allKeys() if key.startswith(SHARE_PREFIXES)}
    assert written - SHARE_KEYS.keys() == set()
