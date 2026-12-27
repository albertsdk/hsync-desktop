# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The binding table behind the share editor's plain controls."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QSpinBox

from hsync_desktop.settings.form_helpers import apply_capability_gate
from hsync_desktop.settings.share_bindings import Binding, load_bindings, store_bindings
from hsync_desktop.shares.keys import SHARE_KEYS


@pytest.fixture
def store(tmp_path) -> QSettings:
    return QSettings(str(tmp_path / "bindings.ini"), QSettings.Format.IniFormat)


class TestBindings:
    def test_an_unset_key_shows_the_registry_default(self, qtbot, store):
        spin = QSpinBox()
        spin.setMaximum(10_000)
        toggle = QCheckBox()
        text = QLineEdit("stale")
        bindings = [
            Binding("sync/resync", spin),
            Binding("sync/continuous", toggle),
            Binding("sync/filter_path", text),
        ]

        load_bindings(bindings, store)

        assert spin.value() == SHARE_KEYS["sync/resync"][0]
        assert toggle.isChecked() is SHARE_KEYS["sync/continuous"][0]
        assert text.text() == SHARE_KEYS["sync/filter_path"][0]

    def test_stored_values_are_typed_by_the_registry(self, qtbot, store):
        # The INI backend hands back strings: the registry's type is what makes
        # "false" a False and "30" a 30.
        store.setValue("sync/dry_run", "false")
        store.setValue("sync/max_wait", "300")
        store.sync()
        toggle = QCheckBox()
        toggle.setChecked(True)
        spin = QSpinBox()
        spin.setMaximum(10_000)

        load_bindings([Binding("sync/dry_run", toggle), Binding("sync/max_wait", spin)], store)

        assert toggle.isChecked() is False
        assert spin.value() == 300

    def test_a_combo_selects_its_stored_entry_or_the_first(self, qtbot, store):
        combo = QComboBox()
        combo.addItem("Propagate", "propagate")
        combo.addItem("Keep", "keep")
        binding = Binding("sync/deletion_policy", combo)

        store.setValue("sync/deletion_policy", "keep")
        load_bindings([binding], store)
        assert combo.currentData() == "keep"

        store.setValue("sync/deletion_policy", "unheard-of")
        load_bindings([binding], store)
        assert combo.currentData() == "propagate"

    def test_store_writes_each_widget_by_its_kind(self, qtbot, store):
        spin = QSpinBox()
        spin.setMaximum(10_000)
        spin.setValue(42)
        toggle = QCheckBox()
        toggle.setChecked(True)
        text = QLineEdit("  home  ")
        combo = QComboBox()
        combo.addItem("Keep", "keep")

        store_bindings(
            [
                Binding("sync/retry_delay", spin),
                Binding("sync/auto_sync", toggle),
                Binding("p2p/group", text, store=str.strip),
                Binding("sync/deletion_policy", combo),
            ],
            store,
        )

        assert store.value("sync/retry_delay", 0, int) == 42
        assert store.value("sync/auto_sync", False, bool) is True
        assert store.value("p2p/group", "", str) == "home"
        assert store.value("sync/deletion_policy", "", str) == "keep"

    def test_an_empty_combo_stores_the_registry_default(self, qtbot, store):
        store_bindings([Binding("sync/deletion_policy", QComboBox())], store)

        assert store.value("sync/deletion_policy", "", str) == SHARE_KEYS["sync/deletion_policy"][0]

    def test_an_unsupported_widget_is_a_programming_error(self, qtbot, store):
        from PySide6.QtWidgets import QLabel

        with pytest.raises(TypeError):
            load_bindings([Binding("sync/filter_path", QLabel())], store)
        with pytest.raises(TypeError):
            store_bindings([Binding("sync/filter_path", QLabel())], store)


class TestEditorBindingsCoverTheRegistry:
    def test_every_bound_key_is_a_share_key(self, dialog):
        keys = [b.key for bindings in dialog._bindings.values() for b in bindings]

        assert set(keys) <= set(SHARE_KEYS)
        assert len(keys) == len(set(keys))

    def test_a_round_trip_through_the_editor_keeps_every_bound_value(self, dialog):
        target = dialog._target.settings
        dialog.max_wait.setValue(dialog.max_wait.maximum())
        dialog.no_mdns.setChecked(not dialog.no_mdns.isChecked())
        dialog.filter_path.setText("docs/sub")
        dialog.ntp_hosts.setText("time.example.org , time.example.net")

        dialog._applier.flush()  # the filter is stored once its check accepted it

        for area in ("sync", "p2p", "advanced", "connection", "output"):
            dialog._persist(area)

        assert target.value("sync/max_wait", 0, int) == dialog.max_wait.maximum()
        assert target.value("p2p/no_mdns", False, bool) is dialog.no_mdns.isChecked()
        assert target.value("sync/filter_path", "", str) == "docs/sub"
        # A canonical list: separators normalised on the way to the settings.
        assert target.value("p2p/ntp_hosts", "", str) == "time.example.org, time.example.net"


class TestCapabilityGate:
    def test_the_gate_disables_records_and_explains(self, qtbot):
        from hsync_desktop.i18n import tr

        widget = QSpinBox()
        unsupported: set = set()
        unsupported_labels: set = set()
        from PySide6.QtWidgets import QLabel

        label = QLabel()

        apply_capability_gate(widget, label, unsupported, unsupported_labels)

        assert not widget.isEnabled()
        assert not label.isEnabled()
        assert unsupported == {widget}
        assert unsupported_labels == {label}
        assert widget.toolTip() == tr("tip.capability_unsupported")

    def test_a_gate_without_a_label_only_touches_the_widget(self, qtbot):
        widget = QCheckBox()
        unsupported: set = set()

        apply_capability_gate(widget, None, unsupported)

        assert not widget.isEnabled()
        assert unsupported == {widget}
