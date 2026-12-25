# mypy: disable-error-code="attr-defined"
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Apply the i18n strings to every ShareEditor widget.

Split out of ``ShareEditor`` (pure presentation on the editor instance);
``ShareEditor`` keeps a thin wrapper calling this.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLabel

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


def apply_translations(dlg: ShareEditor) -> None:
    """Apply i18n translations to UI elements."""
    refresh_count_units(dlg)

    # Tab titles
    dlg._tabs.setTabText(_SYNC_TAB_INDEX, escape_mnemonics(tr("settings.sync")))
    dlg._tabs.setTabText(_CONNECTION_TAB_INDEX, escape_mnemonics(tr("settings.connection")))
    dlg._tabs.setTabText(_DELETED_FILES_TAB_INDEX, escape_mnemonics(tr("settings.deleted_files")))
    dlg._tabs.setTabText(_ADVANCED_TAB_INDEX, escape_mnemonics(tr("settings.advanced")))

    dlg._name_browse_buttons()

    # Plain labels defined in the .ui file.
    for name, key in _LABEL_TEXTS.items():
        _set_label_text(dlg, name, key)

    # Server Mode tab labels
    dlg._lbl_insecure.setText(tr("settings.insecure"))
    dlg._lbl_server_trust.setText(tr("settings.server_trust"))
    dlg._populate_server_trust()
    dlg.btn_test_connection.setText(
        escape_mnemonics(
            tr("common.checking")
            if getattr(dlg, "_probe_target", None) == "server"
            else tr("settings.test_connection")
        )
    )

    # Sync tab labels
    dlg._lbl_continuous.setText(tr("settings.watch"))
    dlg._lbl_deletion_policy.setText(tr("settings.deletion_policy"))
    dlg._populate_deletion_policy()
    dlg._lbl_sync_direction.setText(tr("settings.sync_direction"))
    dlg.sync_direction_combo.setItemText(0, tr("settings.sync_direction.bidirectional"))
    dlg.sync_direction_combo.setItemText(1, tr("settings.sync_direction.upload_only"))
    dlg.sync_direction_combo.setItemText(2, tr("settings.sync_direction.download_only"))
    dlg.resync.setSpecialValueText(tr("settings.disabled"))
    dlg.stability_delay.setSpecialValueText(tr("settings.auto"))
    dlg._lbl_min_free_disk_space.setText(tr("settings.min_free_disk_space"))
    dlg.min_free_disk_space.setSpecialValueText(tr("settings.disabled"))
    dlg._lbl_max_inbound_size.setText(tr("settings.max_inbound_size"))
    dlg.max_inbound_size.setSpecialValueText(tr("settings.disabled"))
    dlg._lbl_compression_enabled.setText(tr("settings.compression_enabled"))
    dlg._lbl_dry_run.setText(tr("settings.dry_run"))
    dlg._lbl_auto_sync.setText(tr("settings.auto_sync"))
    dlg._lbl_auto_apply.setText(tr("settings.auto_apply"))
    dlg._lbl_trash_enabled.setText(tr("settings.trash_enabled"))
    dlg._lbl_trash_retention.setText(tr("settings.trash_retention"))
    dlg._lbl_trash_max_size.setText(tr("settings.trash_max_size"))
    dlg.trash_max_size.setSpecialValueText(tr("settings.auto"))
    dlg._lbl_ignore_patterns.setText(tr("settings.ignore_patterns"))
    dlg.btn_edit_hsyncignore.setText(escape_mnemonics(tr("settings.edit_hsyncignore")))
    dlg.btn_reset_state.setText(escape_mnemonics(tr("settings.reset_state.button")))

    # Sync tab group box titles
    dlg._grp_path.setTitle(escape_mnemonics(tr("settings.group.path_bucket")))
    dlg._grp_sync.setTitle(escape_mnemonics(tr("settings.group.sync_mode")))
    dlg._grp_scope.setTitle(escape_mnemonics(tr("settings.group.what_to_sync")))
    dlg._grp_timing.setTitle(escape_mnemonics(tr("settings.group.timing")))
    dlg._grp_transfer.setTitle(escape_mnemonics(tr("settings.group.transfer")))
    dlg._grp_mode.setTitle(escape_mnemonics(tr("settings.group.connection_mode")))
    dlg._grp_p2p_group.setTitle(escape_mnemonics(tr("settings.group.p2p_group")))
    dlg._grp_p2p_clock.setTitle(escape_mnemonics(tr("settings.group.p2p_clock")))
    dlg._grp_p2p_rendezvous.setTitle(escape_mnemonics(tr("settings.group.p2p_rendezvous")))
    dlg._grp_p2p_role.setTitle(escape_mnemonics(tr("settings.group.p2p_role")))
    dlg._grp_p2p_sharing.setTitle(escape_mnemonics(tr("settings.group.sharing")))
    dlg._grp_server.setTitle(escape_mnemonics(tr("settings.group.server")))
    dlg._grp_server_certificates.setTitle(
        escape_mnemonics(tr("settings.group.server_certificates"))
    )

    # Deleted files tab group box titles
    dlg._grp_trash.setTitle(escape_mnemonics(tr("settings.group.trash")))
    dlg._grp_deletion_guard.setTitle(escape_mnemonics(tr("settings.group.deletion_protection")))

    # Advanced tab group box titles
    dlg._grp_advanced_perf.setTitle(escape_mnemonics(tr("settings.group.performance")))
    dlg._grp_advanced_delta.setTitle(escape_mnemonics(tr("settings.group.delta")))
    dlg._grp_advanced_early.setTitle(escape_mnemonics(tr("settings.group.early_transfer")))
    dlg._lbl_reset_state.setText(tr("settings.reset_state.hint"))
    dlg._grp_advanced_logging.setTitle(escape_mnemonics(tr("settings.group.logging")))
    dlg._grp_advanced_maintenance.setTitle(escape_mnemonics(tr("settings.group.maintenance")))

    # p2p tab labels
    dlg.mode_direct.setText(tr("settings.p2p"))
    dlg.mode_server.setText(tr("settings.server_mode"))
    dlg._lbl_mode_direct_desc.setText(tr("settings.p2p.description"))
    dlg._lbl_mode_server_desc.setText(tr("settings.server_mode.description"))
    dlg._apply_connection_mode()
    dlg._lbl_p2p_rendezvous.setText(optional_label("settings.p2p_rendezvous"))
    dlg._lbl_p2p_rendezvous_trust.setText(tr("settings.p2p_rendezvous_trust"))
    dlg._populate_rendezvous_trust()
    dlg._lbl_p2p_rendezvous_transport.setText(tr("settings.p2p_rendezvous_transport"))
    dlg._populate_rendezvous_transport()
    dlg.btn_manage_trusted_keys.setText(escape_mnemonics(tr("settings.manage_trusted_keys")))
    dlg.btn_manage_trusted_keys_server.setText(escape_mnemonics(tr("settings.manage_trusted_keys")))
    dlg.btn_show_group_key.setText(escape_mnemonics(tr("settings.show_group_key")))
    dlg.btn_test_rendezvous.setText(
        escape_mnemonics(
            tr("common.checking")
            if getattr(dlg, "_probe_target", None) == "rendezvous"
            else tr("settings.test_connection")
        )
    )
    dlg._lbl_p2p_upnp.setText(tr("settings.p2p_upnp"))
    dlg._lbl_no_mdns.setText(tr("settings.p2p_no_mdns"))
    dlg._lbl_p2p_key_rdv_warning.setText(tr("settings.p2p_key_rdv_warning"))
    dlg._lbl_ntp_hosts.setText(tr("settings.ntp_hosts"))
    dlg._lbl_prefer_master.setText(tr("settings.prefer_master"))
    dlg._lbl_never_master.setText(tr("settings.never_master"))
    dlg._lbl_p2p_trust.setText(tr("settings.p2p_trust"))
    dlg._populate_p2p_trust()
    dlg._lbl_serve_blocks.setText(tr("settings.serve_blocks"))
    dlg._lbl_fetch_from_peers.setText(tr("settings.fetch_from_peers"))
    dlg._lbl_publish_inventory.setText(tr("settings.publish_inventory"))
    dlg._lbl_peer_read_cap.setText(tr("settings.peer_read_cap"))
    dlg._lbl_peer_sources_max.setText(tr("settings.peer_sources_max"))

    # Advanced tab labels (engine tuning + logging)
    dlg._lbl_autotune.setText(tr("settings.autotune"))
    dlg._lbl_max_concurrent.setText(tr("settings.max_concurrent_transfers"))
    dlg._lbl_delta_enabled.setText(tr("settings.delta_enabled"))
    dlg._lbl_delta_min.setText(tr("settings.delta_min_file_size"))
    dlg._lbl_delta_min_p2p.setText(tr("settings.delta_min_file_size"))
    dlg._lbl_early_transfer.setText(tr("settings.early_transfer"))
    dlg._lbl_early_transfer_note.setText(tr("settings.early_transfer_note"))
    dlg._lbl_mass_delete_guard.setText(tr("settings.mass_delete_guard"))
    dlg._lbl_guard_threshold.setText(tr("settings.mass_delete_threshold"))
    dlg._lbl_guard_percent.setText(tr("settings.mass_delete_percent"))
    dlg.max_concurrent_transfers.setSpecialValueText(tr("settings.auto"))
    dlg.mass_delete_threshold.setSpecialValueText(tr("settings.disabled"))
    dlg.mass_delete_percent.setSpecialValueText(tr("settings.disabled"))

    # Contextual documentation links: one per tab, above its first group (fixed
    # URLs; only the text is localized).
    set_help_link_text(dlg._lbl_help_sync, "help.settings_sync")
    set_help_link_text(dlg._lbl_help_connection, "help.settings_connection")
    set_help_link_text(dlg._lbl_help_deleted_files, "help.settings_deleted_files")
    set_help_link_text(dlg._lbl_help_advanced, "help.settings_advanced")
