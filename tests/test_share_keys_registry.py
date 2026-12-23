# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Every key the share editor writes is in the share registry.

``ShareStore`` snapshots and restores only ``SHARE_KEYS``, and a share record
refuses any other key: a key the editor writes but the registry lacks would stay
in the flat keys across a switch (every share silently inheriting the last value
written) or fail on a share that is not active.
"""

from __future__ import annotations

from hsync_desktop.shares import ShareStore
from hsync_desktop.shares.keys import SHARE_KEYS, SHARE_PREFIXES
from hsync_desktop.shares.target import ShareTarget
from tests._helpers import _patch_settings_qsettings, _settings, flat_target, make_share_editor

# Every writer of ``ShareEditor._persist``.
_SHARE_AREAS = ("connection", "sync", "advanced", "p2p", "output")


def test_the_editor_writes_no_unregistered_share_key(qtbot, monkeypatch, tmp_path):
    store = _settings(tmp_path)
    _patch_settings_qsettings(monkeypatch, store)
    dlg = make_share_editor(qtbot, target=flat_target(store))

    for area in _SHARE_AREAS:
        dlg._persist(area)

    written = {key for key in store.allKeys() if key.startswith(SHARE_PREFIXES)}
    assert written - SHARE_KEYS.keys() == set()


def test_every_area_can_be_written_to_another_share(qtbot, monkeypatch, tmp_path):
    store = _settings(tmp_path)
    _patch_settings_qsettings(monkeypatch, store)
    store.setValue("path/local", str(tmp_path / "team"))
    shares = ShareStore(store)
    shares.ensure_first_share()
    other = shares.create_from_active("Photos", str(tmp_path / "photos"))
    dlg = make_share_editor(qtbot, target=ShareTarget.for_share(shares, other.id))

    for area in _SHARE_AREAS:
        dlg._persist(area)

    assert set(shares.get(other.id).values) <= SHARE_KEYS.keys()
