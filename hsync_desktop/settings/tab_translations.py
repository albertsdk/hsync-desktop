# mypy: disable-error-code="attr-defined"
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Apply the i18n strings to every ShareEditor widget.

Split out of ``ShareEditor`` (pure presentation on the editor instance);
``ShareEditor`` keeps a thin wrapper calling this.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLabel, QPushButton

from hsync_desktop.i18n import optional_label, tr
from hsync_desktop.settings.form_helpers import refresh_count_units
from hsync_desktop.settings.tab_indices import (
    _ADVANCED_TAB_INDEX,
    _CONNECTION_TAB_INDEX,
    _DELETED_FILES_TAB_INDEX,
    _SYNC_TAB_INDEX,
)
from hsync_desktop.widgets.links import set_help_link_text
from hsync_desktop.widgets.text import escape_mnemonics

if TYPE_CHECKING:
    from hsync_desktop.settings.share_editor import ShareEditor


# Plain labels that live in the .ui file (accessed via findChild, not as dialog
# attributes): object name → i18n key.
_LABEL_TEXTS: dict[str, str] = {
    "lblSharedPath": "settings.shared_path",
    "lblServerUrl": "settings.server_url",
    "lblApiKey": "settings.api_key",
    "lblCaCert": "settings.ca_cert",
    "lblHttpTimeout": "settings.http_timeout",
    "lblBucket": "settings.bucket",
    "lblResync": "settings.resync",
    "lblRetryDelay": "settings.retry_delay",
    "lblStabilityDelay": "settings.stability_delay",
    "lblMaxWait": "settings.max_wait",
    "lblFilterPath": "settings.filter_path",
    "lblP2pGroup": "settings.p2p_group",
    "lblP2pKey": "settings.p2p_key",
    "lblP2pPort": "settings.p2p_port",
    "lblRendezvousTimeout": "settings.rendezvous_timeout",
    "lblLogfile": "settings.logfile",
}


# The captions of the fields a configuration may leave empty.
_OPTIONAL_LABELS = frozenset({"lblApiKey", "lblFilterPath", "lblP2pKey"})


def _set_label_text(dlg: ShareEditor, name: str, key: str) -> None:
    """Set a ``.ui``-defined label's text; a missing widget is not an error."""
    label = dlg.findChild(QLabel, name)
    if label is not None:
        label.setText(optional_label(key) if name in _OPTIONAL_LABELS else tr(key))


def _set_probe_button_text(dlg: ShareEditor, button: QPushButton, target: str) -> None:
    """Label a connection-test button; it reads "checking" while its probe runs."""
    checking = getattr(dlg, "_probe_target", None) == target
    button.setText(
        escape_mnemonics(tr("common.checking") if checking else tr("settings.test_connection"))
    )


def _apply_label_texts(dlg: ShareEditor) -> None:
    """Translate the captions, the notes and the two connection-mode options."""
    for name, key in _LABEL_TEXTS.items():
        _set_label_text(dlg, name, key)
    dlg._lbl_p2p_rendezvous.setText(optional_label("settings.p2p_rendezvous"))
    for widget, key in (
        (dlg._lbl_insecure, "settings.insecure"),
        (dlg._lbl_server_trust, "settings.server_trust"),
        (dlg._lbl_continuous, "settings.watch"),
        (dlg._lbl_deletion_policy, "settings.deletion_policy"),
        (dlg._lbl_sync_direction, "settings.sync_direction"),
        (dlg._lbl_min_free_disk_space, "settings.min_free_disk_space"),
        (dlg._lbl_max_inbound_size, "settings.max_inbound_size"),
        (dlg._lbl_compression_enabled, "settings.compression_enabled"),
        (dlg._lbl_dry_run, "settings.dry_run"),
        (dlg._lbl_auto_sync, "settings.auto_sync"),
        (dlg._lbl_auto_apply, "settings.auto_apply"),
        (dlg._lbl_trash_enabled, "settings.trash_enabled"),
        (dlg._lbl_trash_retention, "settings.trash_retention"),
        (dlg._lbl_trash_max_size, "settings.trash_max_size"),
        (dlg._lbl_ignore_patterns, "settings.ignore_patterns"),
        (dlg._lbl_reset_state, "settings.reset_state.hint"),
        (dlg.mode_direct, "settings.p2p"),
        (dlg.mode_server, "settings.server_mode"),
        (dlg._lbl_mode_direct_desc, "settings.p2p.description"),
        (dlg._lbl_mode_server_desc, "settings.server_mode.description"),
        (dlg._lbl_p2p_rendezvous_trust, "settings.p2p_rendezvous_trust"),
        (dlg._lbl_p2p_rendezvous_transport, "settings.p2p_rendezvous_transport"),
        (dlg._lbl_p2p_upnp, "settings.p2p_upnp"),
        (dlg._lbl_no_mdns, "settings.p2p_no_mdns"),
        (dlg._lbl_p2p_key_rdv_warning, "settings.p2p_key_rdv_warning"),
        (dlg._lbl_ntp_hosts, "settings.ntp_hosts"),
        (dlg._lbl_prefer_master, "settings.prefer_master"),
        (dlg._lbl_never_master, "settings.never_master"),
        (dlg._lbl_p2p_trust, "settings.p2p_trust"),
        (dlg._lbl_serve_blocks, "settings.serve_blocks"),
        (dlg._lbl_fetch_from_peers, "settings.fetch_from_peers"),
        (dlg._lbl_publish_inventory, "settings.publish_inventory"),
        (dlg._lbl_peer_read_cap, "settings.peer_read_cap"),
        (dlg._lbl_peer_sources_max, "settings.peer_sources_max"),
        (dlg._lbl_autotune, "settings.autotune"),
        (dlg._lbl_max_concurrent, "settings.max_concurrent_transfers"),
        (dlg._lbl_delta_enabled, "settings.delta_enabled"),
        (dlg._lbl_delta_min, "settings.delta_min_file_size"),
        (dlg._lbl_delta_min_p2p, "settings.delta_min_file_size"),
        (dlg._lbl_early_transfer, "settings.early_transfer"),
        (dlg._lbl_early_transfer_note, "settings.early_transfer_note"),
        (dlg._lbl_mass_delete_guard, "settings.mass_delete_guard"),
        (dlg._lbl_guard_threshold, "settings.mass_delete_threshold"),
        (dlg._lbl_guard_percent, "settings.mass_delete_percent"),
    ):
        widget.setText(tr(key))


def _apply_group_titles(dlg: ShareEditor) -> None:
    for group, key in (
        (dlg._grp_path, "settings.group.path_bucket"),
        (dlg._grp_sync, "settings.group.sync_mode"),
        (dlg._grp_scope, "settings.group.what_to_sync"),
        (dlg._grp_timing, "settings.group.timing"),
        (dlg._grp_transfer, "settings.group.transfer"),
        (dlg._grp_mode, "settings.group.connection_mode"),
        (dlg._grp_p2p_group, "settings.group.p2p_group"),
        (dlg._grp_p2p_clock, "settings.group.p2p_clock"),
        (dlg._grp_p2p_rendezvous, "settings.group.p2p_rendezvous"),
        (dlg._grp_p2p_role, "settings.group.p2p_role"),
        (dlg._grp_p2p_sharing, "settings.group.sharing"),
        (dlg._grp_server, "settings.group.server"),
        (dlg._grp_server_certificates, "settings.group.server_certificates"),
        (dlg._grp_trash, "settings.group.trash"),
        (dlg._grp_deletion_guard, "settings.group.deletion_protection"),
        (dlg._grp_advanced_perf, "settings.group.performance"),
        (dlg._grp_advanced_delta, "settings.group.delta"),
        (dlg._grp_advanced_early, "settings.group.early_transfer"),
        (dlg._grp_advanced_logging, "settings.group.logging"),
        (dlg._grp_advanced_maintenance, "settings.group.maintenance"),
    ):
        group.setTitle(escape_mnemonics(tr(key)))


def _apply_button_texts(dlg: ShareEditor) -> None:
    dlg._name_browse_buttons()
    for button, key in (
        (dlg.btn_edit_hsyncignore, "settings.edit_hsyncignore"),
        (dlg.btn_reset_state, "settings.reset_state.button"),
        (dlg.btn_manage_trusted_keys, "settings.manage_trusted_keys"),
        (dlg.btn_manage_trusted_keys_server, "settings.manage_trusted_keys"),
        (dlg.btn_show_group_key, "settings.show_group_key"),
    ):
        button.setText(escape_mnemonics(tr(key)))
    _set_probe_button_text(dlg, dlg.btn_test_connection, "server")
    _set_probe_button_text(dlg, dlg.btn_test_rendezvous, "rendezvous")


def _apply_field_texts(dlg: ShareEditor) -> None:
    """Translate what the fields themselves show: units, choices, special values."""
    refresh_count_units(dlg)
    for field, key in (
        (dlg.resync, "settings.disabled"),
        (dlg.stability_delay, "settings.auto"),
        (dlg.min_free_disk_space, "settings.disabled"),
        (dlg.max_inbound_size, "settings.disabled"),
        (dlg.trash_max_size, "settings.auto"),
        (dlg.max_concurrent_transfers, "settings.auto"),
        (dlg.mass_delete_threshold, "settings.disabled"),
        (dlg.mass_delete_percent, "settings.disabled"),
    ):
        field.setSpecialValueText(tr(key))
    dlg.sync_direction_combo.setItemText(0, tr("settings.sync_direction.bidirectional"))
    dlg.sync_direction_combo.setItemText(1, tr("settings.sync_direction.upload_only"))
    dlg.sync_direction_combo.setItemText(2, tr("settings.sync_direction.download_only"))
    dlg._populate_server_trust()
    dlg._populate_deletion_policy()
    dlg._populate_rendezvous_trust()
    dlg._populate_rendezvous_transport()
    dlg._populate_p2p_trust()


def apply_translations(dlg: ShareEditor) -> None:
    """Apply i18n translations to UI elements."""
    for index, key in (
        (_SYNC_TAB_INDEX, "settings.sync"),
        (_CONNECTION_TAB_INDEX, "settings.connection"),
        (_DELETED_FILES_TAB_INDEX, "settings.deleted_files"),
        (_ADVANCED_TAB_INDEX, "settings.advanced"),
    ):
        dlg._tabs.setTabText(index, escape_mnemonics(tr(key)))
    _apply_label_texts(dlg)
    _apply_group_titles(dlg)
    _apply_button_texts(dlg)
    _apply_field_texts(dlg)
    dlg._apply_connection_mode()

    # Contextual documentation links: one per tab, above its first group (fixed
    # URLs; only the text is localized).
    set_help_link_text(dlg._lbl_help_sync, "help.settings_sync")
    set_help_link_text(dlg._lbl_help_connection, "help.settings_connection")
    set_help_link_text(dlg._lbl_help_deleted_files, "help.settings_deleted_files")
    set_help_link_text(dlg._lbl_help_advanced, "help.settings_advanced")
