# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Options that a choice makes meaningless are greyed out with the reason.

Two states are inert: **Simulation Mode** (no plan is applied, so the auto-apply
toggle, the trash and the mass-deletion guard do nothing) and the **never-delete
policy** `keep` (every deletion path refuses, so the trash and the guard have
nothing to do — but the auto-apply toggle still governs the no-deletion
confirmation, so it stays live).
"""

from __future__ import annotations

from hsync_desktop.i18n import tr

_AUTO_APPLY_AND_GUARD = (
    "auto_apply",
    "trash_enabled",
    "trash_retention",
    "trash_max_size",
    "mass_delete_guard",
    "mass_delete_threshold",
    "mass_delete_percent",
)
_TRASH_AND_GUARD = (
    "trash_enabled",
    "trash_retention",
    "trash_max_size",
    "mass_delete_guard",
    "mass_delete_threshold",
    "mass_delete_percent",
)


def _widgets(dialog, names):
    return [getattr(dialog, name) for name in names]


class TestSimulationMode:
    def test_simulation_disables_every_inert_control_with_a_reason(self, dialog):
        dialog.dry_run.setChecked(True)

        for widget in _widgets(dialog, _AUTO_APPLY_AND_GUARD):
            assert widget.isEnabled() is False
            assert widget.toolTip() == tr("tip.inert_simulation")

    def test_leaving_simulation_restores_them(self, dialog):
        dialog.dry_run.setChecked(True)
        dialog.dry_run.setChecked(False)

        for widget in _widgets(dialog, _AUTO_APPLY_AND_GUARD):
            assert widget.isEnabled() is True
        assert dialog.trash_retention.isEnabled() is True
        assert dialog.trash_max_size.isEnabled() is True


class TestNeverDeletePolicy:
    def test_keep_disables_trash_and_guard_but_not_auto_apply(self, dialog):
        index = dialog.deletion_policy.findData("keep")
        dialog.deletion_policy.setCurrentIndex(index)

        for widget in _widgets(dialog, _TRASH_AND_GUARD):
            assert widget.isEnabled() is False
            assert widget.toolTip() == tr("tip.inert_keep_deletions")
        # Auto-apply still decides whether a no-deletion plan skips the dialog.
        assert dialog.auto_apply.isEnabled() is True


class TestComposesWithTheSyncLock:
    def test_a_running_sync_keeps_them_disabled(self, dialog):
        dialog.set_connection_active(True)

        for widget in _widgets(dialog, _AUTO_APPLY_AND_GUARD):
            assert widget.isEnabled() is False

        # When the lock lifts, the simulation state is re-applied.
        dialog.dry_run.setChecked(True)
        dialog.set_connection_active(False)
        for widget in _widgets(dialog, _AUTO_APPLY_AND_GUARD):
            assert widget.isEnabled() is False
