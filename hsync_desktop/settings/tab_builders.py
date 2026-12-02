# mypy: disable-error-code="attr-defined"
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Widget builders for the SettingsDialog tabs.

Split out of ``SettingsDialog._load_ui`` (which only orchestrates them); each
builder operates on the dialog instance and sets its widget attributes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.config import (
    BANDWIDTH_MAX_MBPS,
    FONT_SCALE_COMPACT,
    FONT_SCALE_STANDARD,
    GUI_TRASH_MAX_SIZE_GB_MAX,
    MAX_INBOUND_SIZE_MB_MAX,
    MAX_INBOUND_SIZE_MB_MIN,
    MIN_FREE_DISK_SPACE_MB_MAX,
    MIN_FREE_DISK_SPACE_MB_MIN,
    NOTIFICATION_CATEGORIES,
    TRASH_RETENTION_DAYS_MAX,
)
from hsync_desktop.i18n import AUTO_LANGUAGE, SUPPORTED_LANGUAGES, auto_entry_label, tr
from hsync_desktop.icons import icon
from hsync_desktop.settings.form_helpers import (
    _action_row,
    _insert_row_after,
    _replace_checkbox_with_combo,
    _replace_checkbox_with_toggle,
)
from hsync_desktop.settings.tab_indices import (
    _ADVANCED_TAB_INDEX,
    _CONNECTION_TAB_INDEX,
    _GENERAL_TAB_INDEX,
    _SYNC_TAB_INDEX,
)
from hsync_desktop.settings.tab_layout import _CONTENT_MAX_WIDTH, _CenteredColumn
from hsync_desktop.themes import THEME_DARK, THEME_LIGHT, THEME_SYSTEM
from hsync_desktop.widgets.forms import add_row
from hsync_desktop.widgets.labels import muted_label
from hsync_desktop.widgets.secret_reveal import add_reveal_toggle
from hsync_desktop.widgets.toggle_switch import ToggleSwitch

if TYPE_CHECKING:
    from hsync_desktop.settings.dialog import SettingsDialog


def build_connection_banner(dlg: SettingsDialog) -> None:
    """Create the warning banner shown at the top while a sync is active."""

    # Create info banner for when connection is active (hidden by default)
    dlg._connection_banner = QFrame(dlg)
    dlg._connection_banner.setObjectName("connectionBanner")
    dlg._connection_banner.setStyleSheet(
        "QFrame#connectionBanner { "
        "background-color: #fff3cd; "
        "border: 1px solid #ffc107; "
        "border-radius: 4px; "
        "padding: 8px; "
        "}"
    )
    banner_layout = QHBoxLayout(dlg._connection_banner)
    banner_layout.setContentsMargins(8, 4, 8, 4)
    dlg._banner_icon = QLabel("⚠️")
    dlg._banner_text = QLabel()
    dlg._banner_text.setWordWrap(True)
    dlg._banner_text.setStyleSheet("color: #856404;")
    banner_layout.addWidget(dlg._banner_icon)
    banner_layout.addWidget(dlg._banner_text, 1)
    dlg._connection_banner.hide()

    # Insert banner at the top of the main layout
    main_layout = dlg.findChild(QVBoxLayout, "mainLayout")
    if main_layout:
        main_layout.insertWidget(0, dlg._connection_banner)


def build_sync_tab(dlg: SettingsDialog) -> None:
    """Build the Sync-tab widgets and their dynamic rows."""

    # Sync tab widgets (now first tab, index 0)
    dlg.shared_path = dlg.findChild(QLineEdit, "sharedPath")
    dlg.btn_browse_shared = dlg.findChild(QToolButton, "btnBrowseShared")
    dlg.bucket = dlg.findChild(QLineEdit, "bucket")
    dlg.continuous, dlg._lbl_continuous = _replace_checkbox_with_toggle(dlg, "continuous")
    dlg.deletion_policy, dlg._lbl_deletion_policy = _replace_checkbox_with_combo(
        dlg, "deletionPolicy"
    )

    # Sync direction combo – inject BEFORE deletion-policy row (so direction comes first)
    dlg.sync_direction_combo = QComboBox(dlg)
    dlg.sync_direction_combo.addItem("", "bidirectional")
    dlg.sync_direction_combo.addItem("", "upload-only")
    dlg.sync_direction_combo.addItem("", "download-only")
    dlg._lbl_sync_direction = QLabel(dlg)
    # Find the Sync tab form layout and inject before deletion-policy row
    sync_tab = dlg._tabs.widget(_SYNC_TAB_INDEX)
    if sync_tab:
        for child in sync_tab.findChildren(QFormLayout):
            form: QFormLayout = child
            # Find the deletion-policy row and insert before it
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                if item and item.widget() is dlg.deletion_policy:
                    add_row(form, dlg._lbl_sync_direction, dlg.sync_direction_combo, row)
                    break
            break
    dlg.resync = dlg.findChild(QSpinBox, "resync")
    dlg.retry_delay = dlg.findChild(QSpinBox, "retryDelay")
    dlg.stability_delay = dlg.findChild(QSpinBox, "stabilityDelay")
    dlg.max_wait = dlg.findChild(QSpinBox, "maxWait")
    dlg.filter_path = dlg.findChild(QLineEdit, "filterPath")
    dlg.min_free_disk_space = QSpinBox()
    dlg.min_free_disk_space.setObjectName("minFreeDiskSpace")
    dlg.min_free_disk_space.setRange(MIN_FREE_DISK_SPACE_MB_MIN, MIN_FREE_DISK_SPACE_MB_MAX)
    dlg.min_free_disk_space.setSuffix(" MB")
    dlg.min_free_disk_space.setSpecialValueText(tr("settings.disabled"))
    dlg.max_inbound_size = QSpinBox()
    dlg.max_inbound_size.setObjectName("maxInboundSize")
    dlg.max_inbound_size.setRange(MAX_INBOUND_SIZE_MB_MIN, MAX_INBOUND_SIZE_MB_MAX)
    dlg.max_inbound_size.setSuffix(" MB")
    dlg.max_inbound_size.setSpecialValueText(tr("settings.disabled"))
    dlg.compression_enabled, dlg._lbl_compression_enabled = _replace_checkbox_with_toggle(
        dlg, "noCompression"
    )
    dlg.dry_run, dlg._lbl_dry_run = _replace_checkbox_with_toggle(dlg, "dryRun")
    dlg.auto_sync, dlg._lbl_auto_sync = _replace_checkbox_with_toggle(dlg, "autoSync")
    dlg.auto_apply, dlg._lbl_auto_apply = _replace_checkbox_with_toggle(dlg, "autoApply")
    # Trash (ADR-0056): whether an applied deletion keeps its bytes, and for how
    # long. The switch owns "off", so the window never needs a magic 0 — the
    # client reads `--trash-retention 0` as "keep until the size budget evicts".
    dlg.trash_enabled = ToggleSwitch(dlg)
    dlg.trash_enabled.setObjectName("trashEnabled")
    dlg._lbl_trash_enabled = QLabel(dlg)
    dlg.trash_retention = QSpinBox(dlg)
    dlg.trash_retention.setObjectName("trashRetention")
    dlg.trash_retention.setRange(1, TRASH_RETENTION_DAYS_MAX)
    dlg._lbl_trash_retention = QLabel(dlg)
    # A window (and a store budget) with the trash off would promise something
    # nothing backs: both spins follow the switch.
    dlg.trash_enabled.toggled.connect(dlg._set_trash_controls_enabled)
    # The store's budget (ADR-0056): 0 hands the cap back to the client, which
    # derives a share of the hosting filesystem.
    dlg.trash_max_size = QSpinBox(dlg)
    dlg.trash_max_size.setObjectName("trashMaxSize")
    dlg.trash_max_size.setRange(0, GUI_TRASH_MAX_SIZE_GB_MAX)
    dlg.trash_max_size.setSuffix(" GB")
    dlg.trash_max_size.setSpecialValueText(tr("settings.auto"))
    dlg._lbl_trash_max_size = QLabel(dlg)

    # Hidden-file / .hsyncignore controls (dynamic, no .ui counterpart)
    dlg.ignore_patterns = QLineEdit(dlg)
    dlg.ignore_patterns.setObjectName("ignorePatterns")
    dlg.ignore_patterns.setPlaceholderText("*.log, /build/, /dist/")
    dlg._lbl_ignore_patterns = QLabel(dlg)
    dlg.btn_edit_hsyncignore = QPushButton(dlg)
    dlg.btn_edit_hsyncignore.setObjectName("btnEditHsyncignore")
    # Client-side sync-state reset (merge bases + deletion markers). Lives in the
    # client because only it can take the per-directory instance lock.
    dlg.btn_reset_state = QPushButton(dlg)
    dlg.btn_reset_state.setObjectName("btnResetState")

    # Reorganize sync tab into grouped sections
    dlg._reorganize_sync_tab()


def build_connection_tab(dlg: SettingsDialog) -> None:
    """Build the connection tab: the mode choice plus both modes' fields.

    The two ways of reaching the other devices are one decision, so they share
    one page: the radio pair says which one is in use and the matching half of
    the page is the only one shown (see ``SettingsDialog._apply_connection_mode``).
    """
    dlg.mode_direct = QRadioButton(dlg)
    dlg.mode_direct.setObjectName("modeDirect")
    dlg.mode_server = QRadioButton(dlg)
    dlg.mode_server.setObjectName("modeServer")
    dlg._mode_group = QButtonGroup(dlg)
    dlg._mode_group.addButton(dlg.mode_direct)
    dlg._mode_group.addButton(dlg.mode_server)
    dlg.mode_direct.toggled.connect(dlg._apply_connection_mode)

    _build_server_fields(dlg)
    _build_direct_fields(dlg)

    dlg._reorganize_connection_tab()


def _build_server_fields(dlg: SettingsDialog) -> None:
    """Create the server-mode fields and the action row they carry."""

    dlg.server_url = dlg.findChild(QLineEdit, "serverUrl")
    # A bare host (or host:port) is enough: https:// and the default port are implied.
    dlg.server_url.setPlaceholderText("hsync.example.com")
    dlg.api_key = dlg.findChild(QLineEdit, "apiKey")
    # Inline eye toggle: the key is masked but must be readable so it can be
    # copied to another device.
    dlg._api_key_reveal = add_reveal_toggle(dlg.api_key)
    dlg.insecure, dlg._lbl_insecure = _replace_checkbox_with_toggle(dlg, "insecure")
    dlg.ca_cert = dlg.findChild(QLineEdit, "caCert")
    dlg.http_timeout = dlg.findChild(QSpinBox, "httpTimeout")

    # Server TLS trust policy combo (ADR-0036), inserted after http_timeout.
    dlg.server_trust = QComboBox(dlg)
    dlg.server_trust.setObjectName("serverTrust")
    dlg._lbl_server_trust = QLabel(dlg)

    dlg.btn_test_connection = QPushButton()
    dlg.btn_test_connection.setObjectName("btnTestConnection")

    # Server-side twin of the direct-mode "Manage trusted keys" button, opening
    # the dialog on the Servers tab.
    dlg.btn_manage_trusted_keys_server = QPushButton()
    dlg.btn_manage_trusted_keys_server.setObjectName("btnManageTrustedKeysServer")
    dlg.btn_manage_trusted_keys_server.clicked.connect(dlg._open_server_trusted_keys)

    conn_tab = dlg._tabs.widget(_CONNECTION_TAB_INDEX)
    if conn_tab:
        conn_layout = conn_tab.layout()
        if isinstance(conn_layout, QFormLayout):
            # Insert the server trust-policy combo after the http_timeout row,
            # then the trusted-keys + Test Connection buttons below it.
            for row in range(conn_layout.rowCount()):
                item = conn_layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
                if item and item.widget() == dlg.http_timeout:
                    conn_layout.insertRow(row + 1, dlg._lbl_server_trust, dlg.server_trust)
                    conn_layout.insertRow(
                        row + 2,
                        "",
                        _action_row(
                            dlg.btn_manage_trusted_keys_server,
                            dlg.btn_test_connection,
                        ),
                    )
                    break


def _build_direct_fields(dlg: SettingsDialog) -> None:
    """Create the direct-mode fields and their dynamic rows."""

    dlg.p2p_group = dlg.findChild(QLineEdit, "p2pGroup")
    dlg.p2p_key = dlg.findChild(QLineEdit, "p2pKey")
    # Inline eye toggle: the shared password is masked but the user must be able
    # to read it to type the same value on another device.
    dlg._p2p_key_reveal = add_reveal_toggle(dlg.p2p_key)
    # Inline warning shown while the shared password no longer derives the key a
    # configured discovery server expects (see ``_refresh_rdv_key_warning``).
    dlg._lbl_p2p_key_rdv_warning = QLabel(dlg)
    dlg._lbl_p2p_key_rdv_warning.setObjectName("lblP2pKeyRdvWarning")
    dlg._lbl_p2p_key_rdv_warning.setWordWrap(True)
    dlg._lbl_p2p_key_rdv_warning.setVisible(False)
    # Reveal/copy the derived group key for a protected discovery server. No
    # token is typed anywhere: the app derives it from the shared password, so
    # this is the only place a server operator gets the value to provision.
    dlg.btn_show_group_key = QPushButton(dlg)
    dlg.btn_show_group_key.setObjectName("btnShowGroupKey")
    dlg.btn_show_group_key.clicked.connect(dlg._on_show_group_key)
    dlg.p2p_key.textChanged.connect(dlg._refresh_group_key_button)
    dlg.p2p_port = dlg.findChild(QSpinBox, "p2pPort")
    dlg.rendezvous_timeout = dlg.findChild(QSpinBox, "rendezvousTimeout")

    # Rendezvous (optional) – cross-network rendezvous through a rdv/1 node.
    # Dynamic, no .ui counterpart; inserted right after the group row.
    dlg.p2p_rendezvous = QLineEdit(dlg)
    dlg.p2p_rendezvous.setObjectName("p2pRendezvous")
    dlg.p2p_rendezvous.setPlaceholderText("rdv.example.net")
    dlg._lbl_p2p_rendezvous = QLabel(dlg)
    _insert_row_after(dlg.p2p_group, dlg._lbl_p2p_rendezvous, dlg.p2p_rendezvous)

    # Trust policy (ADR-0035): how the client authenticates the rendezvous.
    # Own form row so the label aligns under "Rendezvous (optional)".
    dlg.p2p_rendezvous_trust = QComboBox(dlg)
    dlg.p2p_rendezvous_trust.setObjectName("p2pRendezvousTrust")
    dlg._lbl_p2p_rendezvous_trust = QLabel(dlg)
    trust_container = QWidget(dlg)
    hl_trust = QHBoxLayout(trust_container)
    hl_trust.setContentsMargins(0, 0, 0, 0)
    hl_trust.addWidget(dlg.p2p_rendezvous_trust)
    hl_trust.addStretch()
    dlg._populate_rendezvous_trust()
    _insert_row_after(dlg.p2p_rendezvous, dlg._lbl_p2p_rendezvous_trust, trust_container)

    # Transport selector (RFC 8305): how the client reaches the discovery
    # server(s) — auto races QUIC/UDP (preferred) and TLS/TCP, quic/tcp use one
    # transport only. Own form row, under the trust policy.
    dlg.p2p_rendezvous_transport = QComboBox(dlg)
    dlg.p2p_rendezvous_transport.setObjectName("p2pRendezvousTransport")
    dlg._lbl_p2p_rendezvous_transport = QLabel(dlg)
    transport_container = QWidget(dlg)
    hl_transport = QHBoxLayout(transport_container)
    hl_transport.setContentsMargins(0, 0, 0, 0)
    hl_transport.addWidget(dlg.p2p_rendezvous_transport)
    hl_transport.addStretch()
    dlg._populate_rendezvous_transport()
    _insert_row_after(trust_container, dlg._lbl_p2p_rendezvous_transport, transport_container)

    # Manage trusted keys (ADR-0035): opens the known-hosts / known-peers
    # dialog that edits the shared stores via the hsync CLI.
    dlg.btn_manage_trusted_keys = QPushButton(dlg)
    dlg.btn_manage_trusted_keys.setObjectName("btnManageTrustedKeys")
    dlg.btn_manage_trusted_keys.clicked.connect(dlg._open_trusted_keys)

    # Verify the configured rendezvous answers (probes its certificate via the
    # client; mirrors the server panel's Test Connection button).
    dlg.btn_test_rendezvous = QPushButton(dlg)
    dlg.btn_test_rendezvous.setObjectName("btnTestRendezvous")
    dlg.btn_test_rendezvous.clicked.connect(dlg._on_test_rendezvous)

    manage_container = _action_row(dlg.btn_manage_trusted_keys, dlg.btn_test_rendezvous)
    _insert_row_after(transport_container, QLabel(""), manage_container)

    # UPnP toggle for the master TCP port (only effective with a rendezvous).
    dlg.p2p_upnp = ToggleSwitch(dlg)
    dlg.p2p_upnp.setObjectName("p2pUpnp")
    dlg._lbl_p2p_upnp = QLabel(dlg)
    _insert_row_after(manage_container, dlg._lbl_p2p_upnp, dlg.p2p_upnp)

    # "Exclude the local network": disable mDNS discovery and rely on the
    # configured discovery server(s) only. Placed with the other discovery-scope
    # controls; enabled only while a discovery server is configured (see
    # ``SettingsDialog._refresh_no_mdns_enabled``).
    dlg.no_mdns = ToggleSwitch(dlg)
    dlg.no_mdns.setObjectName("noMdns")
    dlg._lbl_no_mdns = QLabel(dlg)
    _insert_row_after(dlg.p2p_upnp, dlg._lbl_no_mdns, dlg.no_mdns)

    # NTP hosts (ADR-0023) – comma-separated SNTP servers passed to
    # hsync-client via the HSYNC_NTP_HOSTS environment variable. Dynamic,
    # no .ui counterpart; inserted right after the rendezvous_timeout row.
    dlg.ntp_hosts = QLineEdit(dlg)
    dlg.ntp_hosts.setObjectName("ntpHosts")
    dlg.ntp_hosts.setPlaceholderText("pool.ntp.org, time.cloudflare.com, time.google.com")
    dlg._lbl_ntp_hosts = QLabel(dlg)
    disc_container = dlg.rendezvous_timeout.parent()
    if isinstance(disc_container, QWidget):
        disc_layout = disc_container.layout()
        if isinstance(disc_layout, QFormLayout):
            for row in range(disc_layout.rowCount()):
                item = disc_layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
                if item and item.widget() is dlg.rendezvous_timeout:
                    disc_layout.insertRow(row + 1, dlg._lbl_ntp_hosts, dlg.ntp_hosts)
                    break

    dlg.prefer_master, dlg._lbl_prefer_master = _replace_checkbox_with_toggle(dlg, "preferMaster")

    # Never Master toggle (dynamic, no .ui counterpart) – mutually
    # exclusive with Prefer Master. Inserted right after the prefer_master row.
    dlg.never_master = ToggleSwitch(dlg)
    dlg.never_master.setObjectName("neverMaster")
    dlg._lbl_never_master = QLabel(dlg)
    fm_container = dlg.prefer_master.parent()
    if isinstance(fm_container, QWidget):
        fm_parent = fm_container.parent()
        fm_layout = fm_parent.layout() if isinstance(fm_parent, QWidget) else None
        if isinstance(fm_layout, QFormLayout):
            for row in range(fm_layout.rowCount()):
                item = fm_layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
                if item and item.widget() is dlg.prefer_master:
                    add_row(fm_layout, dlg._lbl_never_master, dlg.never_master, row + 1)
                    break

    # New-primary trust policy (dynamic, no .ui counterpart): how a first-seen
    # master certificate becomes trusted (ADR-0040). Inserted after never_master.
    dlg.p2p_trust = QComboBox(dlg)
    dlg.p2p_trust.setObjectName("p2pTrust")
    dlg._lbl_p2p_trust = QLabel(dlg)
    nm_container = dlg.never_master.parent()
    if isinstance(nm_container, QWidget):
        nm_layout = nm_container.layout()
        if isinstance(nm_layout, QFormLayout):
            for row in range(nm_layout.rowCount()):
                item = nm_layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
                if item and item.widget() is dlg.never_master:
                    add_row(nm_layout, dlg._lbl_p2p_trust, dlg.p2p_trust, row + 1)
                    break

    # Peer-mesh roles (p2p only): serve blocks to other devices, download
    # them from other devices, publish this device's file index. One switch
    # per capability, each with its own --no-* flag; the caps are env-only
    # (HSYNC_P2P_PEER_READ_CAP, HSYNC_P2P_PEER_SOURCES_MAX).
    dlg.serve_blocks = ToggleSwitch(dlg)
    dlg.serve_blocks.setObjectName("serveBlocks")
    dlg._lbl_serve_blocks = QLabel(dlg)
    dlg.fetch_from_peers = ToggleSwitch(dlg)
    dlg.fetch_from_peers.setObjectName("fetchFromPeers")
    dlg._lbl_fetch_from_peers = QLabel(dlg)
    dlg.publish_inventory = ToggleSwitch(dlg)
    dlg.publish_inventory.setObjectName("publishInventory")
    dlg._lbl_publish_inventory = QLabel(dlg)
    dlg.peer_read_cap = QSpinBox(dlg)
    dlg.peer_read_cap.setObjectName("peerReadCap")
    dlg.peer_read_cap.setRange(1, 32)
    dlg._lbl_peer_read_cap = QLabel(dlg)
    dlg.peer_sources_max = QSpinBox(dlg)
    dlg.peer_sources_max.setObjectName("peerSourcesMax")
    dlg.peer_sources_max.setRange(1, 8)
    dlg._lbl_peer_sources_max = QLabel(dlg)


def build_advanced_tab(dlg: SettingsDialog) -> None:
    """Build the Advanced-tab widgets (engine tuning + logging)."""

    dlg.autotune, dlg._lbl_autotune = _replace_checkbox_with_toggle(dlg, "autotuneEnabled")
    dlg.delta_enabled, dlg._lbl_delta_enabled = _replace_checkbox_with_toggle(dlg, "deltaEnabled")
    dlg.mass_delete_guard, dlg._lbl_mass_delete_guard = _replace_checkbox_with_toggle(
        dlg, "massDeleteGuard"
    )

    dlg.verbose, dlg._lbl_verbose = _replace_checkbox_with_toggle(dlg, "verbose")
    # NOTE: Quiet mode is hidden because hsync-desktop depends on parsing
    # stdout for status updates, file transfers, auth errors, etc.
    dlg.quiet, dlg._lbl_quiet = _replace_checkbox_with_toggle(dlg, "quiet")
    dlg.quiet.hide()
    dlg._lbl_quiet.hide()
    dlg.logfile = dlg.findChild(QLineEdit, "logfile")

    dlg.max_concurrent_transfers = QSpinBox()
    dlg.max_concurrent_transfers.setObjectName("maxConcurrentTransfers")
    dlg.max_concurrent_transfers.setRange(0, 20)
    dlg.max_concurrent_transfers.setSpecialValueText(tr("settings.auto"))

    dlg.delta_min_file_size = QSpinBox()
    dlg.delta_min_file_size.setObjectName("deltaMinFileSize")
    dlg.delta_min_file_size.setRange(0, 10_000_000)
    dlg.delta_min_file_size.setSuffix(" KB")

    dlg.delta_min_file_size_p2p = QSpinBox()
    dlg.delta_min_file_size_p2p.setObjectName("deltaMinFileSizeP2p")
    dlg.delta_min_file_size_p2p.setRange(0, 10_000_000)
    dlg.delta_min_file_size_p2p.setSuffix(" KB")

    dlg.mass_delete_threshold = QSpinBox()
    dlg.mass_delete_threshold.setObjectName("massDeleteThreshold")
    dlg.mass_delete_threshold.setRange(0, 1_000_000)
    dlg.mass_delete_threshold.setSpecialValueText(tr("settings.disabled"))

    dlg.mass_delete_percent = QSpinBox()
    dlg.mass_delete_percent.setObjectName("massDeletePercent")
    dlg.mass_delete_percent.setRange(0, 100)
    dlg.mass_delete_percent.setSuffix(" %")
    dlg.mass_delete_percent.setSpecialValueText(tr("settings.disabled"))

    dlg.bandwidth_upload = QDoubleSpinBox()
    dlg.bandwidth_upload.setObjectName("bandwidthUpload")
    dlg.bandwidth_upload.setRange(0.0, BANDWIDTH_MAX_MBPS)
    dlg.bandwidth_upload.setDecimals(2)
    dlg.bandwidth_upload.setSuffix(" MB/s")
    dlg.bandwidth_upload.setSpecialValueText(tr("settings.unlimited"))

    dlg.bandwidth_download = QDoubleSpinBox()
    dlg.bandwidth_download.setObjectName("bandwidthDownload")
    dlg.bandwidth_download.setRange(0.0, BANDWIDTH_MAX_MBPS)
    dlg.bandwidth_download.setDecimals(2)
    dlg.bandwidth_download.setSuffix(" MB/s")
    dlg.bandwidth_download.setSpecialValueText(tr("settings.unlimited"))

    # The deletion-risk notice can be silenced from its own dialog; this is the
    # way back to it, so it lives with the other deletion-protection controls.
    dlg._lbl_deletion_risk_reset = muted_label()
    dlg.btn_deletion_risk_reset = QPushButton(dlg)
    dlg.btn_deletion_risk_reset.setObjectName("btnDeletionRiskReset")

    dlg._reorganize_advanced_tab()


def build_general_tab(dlg: SettingsDialog) -> None:
    """Build the General-tab widgets (interface + startup)."""

    dlg.theme_combo = dlg.findChild(QComboBox, "themeCombo")
    dlg.lang_combo = dlg.findChild(QComboBox, "langCombo")
    # Theme items: Light (0) and Dark (1) keep their indices; append "System
    # default" (2) with stable item data.
    dlg.theme_combo.setItemData(0, THEME_LIGHT)
    dlg.theme_combo.setItemData(1, THEME_DARK)
    dlg.theme_combo.addItem("", THEME_SYSTEM)
    dlg.notifications_enabled, dlg._lbl_notifications = _replace_checkbox_with_toggle(
        dlg, "notificationsEnabled"
    )
    dlg.tooltips_enabled, dlg._lbl_tooltips = _replace_checkbox_with_toggle(dlg, "tooltipsEnabled")
    dlg.show_log_panel, dlg._lbl_show_log_panel = _replace_checkbox_with_toggle(dlg, "showLogPanel")
    dlg.start_at_login, dlg._lbl_start_at_login = _replace_checkbox_with_toggle(dlg, "startAtLogin")

    # "Notifications for": the heading and one row per category are flattened
    # into the group's own form by ``reorganize_general_tab``, so every caption
    # and every switch shares the page's two columns like the rest of the form.
    dlg._lbl_notifications_categories = muted_label(tr("settings.notifications_categories"))
    dlg.notification_toggles = {}
    for category in NOTIFICATION_CATEGORIES:
        toggle = ToggleSwitch(dlg)
        toggle.setObjectName(f"notification{category.replace('_', ' ').title().replace(' ', '')}")
        label = QLabel(dlg)
        dlg.notification_toggles[category] = (toggle, label)
    dlg._set_notification_categories_enabled(dlg.notifications_enabled.isChecked())
    dlg.notifications_enabled.toggled.connect(dlg._set_notification_categories_enabled)

    dlg.font_scale_combo = QComboBox(dlg)
    dlg.font_scale_combo.setObjectName("fontScaleCombo")
    dlg.font_scale_combo.addItem("", FONT_SCALE_STANDARD)
    dlg.font_scale_combo.addItem("", FONT_SCALE_COMPACT)
    dlg._lbl_font_scale = QLabel(dlg)

    # "Check for updates at startup" (ADR-0048): the same preference the Help
    # dialog exposes, edited here too so the two surfaces cannot diverge. Its
    # state lives in ``updates`` (one QSettings key), not in this dialog.
    dlg.update_check = ToggleSwitch(dlg)
    dlg.update_check.setObjectName("updateCheck")
    dlg._lbl_update_check = QLabel(dlg)

    # "Show advanced options" toggle (no .ui counterpart): hides the Advanced tab
    # and the advanced sections in the Sync/p2p/Server tabs.
    dlg.show_advanced = ToggleSwitch(dlg)
    dlg.show_advanced.setObjectName("showAdvanced")
    dlg._lbl_show_advanced = QLabel(dlg)
    # The page is rebuilt into grouped sections (``tab_layout.py::
    # reorganize_general_tab``): this builder only creates the widgets.
    dlg._reorganize_general_tab()


def set_tab_icons(dlg: SettingsDialog) -> None:
    """Set the tab icons programmatically (theme icons are not portable)."""

    # Set tab icons programmatically (theme icons don't work cross-platform)
    dlg._tabs.setTabIcon(_SYNC_TAB_INDEX, icon("emblem-synchronizing"))
    dlg._tabs.setTabIcon(_CONNECTION_TAB_INDEX, icon("network-cloud"))
    dlg._tabs.setTabIcon(_GENERAL_TAB_INDEX, icon("preferences-system"))
    dlg._tabs.setTabIcon(_ADVANCED_TAB_INDEX, icon("preferences-other"))


def setup_language_combo(dlg: SettingsDialog) -> None:
    """Populate the language combo: the automatic entry, then the endonyms."""

    # Setup language combo with proper data. The first entry follows the system
    # locale (the default); the rest are the language endonyms, never translated.
    dlg.lang_combo.clear()
    dlg.lang_combo.addItem(auto_entry_label(), AUTO_LANGUAGE)
    for code, name in SUPPORTED_LANGUAGES.items():
        dlg.lang_combo.addItem(name, code)


_SCREEN_SIZE_FRACTION = 0.9


def _available_screen_size(dlg: SettingsDialog) -> QSize | None:
    """The dialog screen's usable size, or ``None`` when the platform reports none."""

    screen = dlg.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        return None
    geometry = screen.availableGeometry()
    if geometry.width() <= 0 or geometry.height() <= 0:
        return None
    return geometry.size()


# Scroll frame + vertical bar + page/dialog margins: the content width must
# leave room for them or the no-horizontal-scroll pages clip the last control.
_CONTENT_WIDTH_MARGIN = 40


def _chrome_width(dlg: SettingsDialog, scroll: QScrollArea) -> int:
    """Width the dialog spends outside the page viewport (frame, bars, tabs).

    Style- and font-dependent, so take it from the live geometry: the constant
    above is only the pre-show estimate, and it under-sizes the dialog where the
    platform rounds its metrics up, leaving the widest row clipped.
    """

    viewport = scroll.viewport().width()
    if viewport <= 0:
        return _CONTENT_WIDTH_MARGIN
    return max(_CONTENT_WIDTH_MARGIN, dlg.width() - viewport)


def _content_width(dlg: SettingsDialog) -> int:
    """Widest tab column plus the scroll chrome, or 0 when not measurable.

    Each column reports ``min(content hint, measure)``, and the measure itself is
    a floor: a page whose content happens to prefer less must not open the dialog
    narrower than the column every other tab uses.
    """
    for index in range(dlg._tabs.count()):
        page = dlg._tabs.widget(index)
        layout = page.layout() if page is not None else None
        if layout is not None:
            layout.activate()
    widest = max(
        (
            max(column.sizeHint().width(), column.max_width)
            for column in dlg.findChildren(_CenteredColumn)
        ),
        default=0,
    )
    return widest + _CONTENT_WIDTH_MARGIN if widest else 0


def _horizontal_insets(widget: QWidget) -> int:
    """Horizontal margins between *widget* and the column that holds it.

    Sums the layout margins on the way up, plus the frame of every framed
    container (a group box border is spacing the layout margins do not report).
    """
    insets = 0
    parent = widget.parentWidget()
    while parent is not None and not isinstance(parent, _CenteredColumn):
        layout = parent.layout()
        if layout is not None:
            margins = layout.contentsMargins()
            insets += margins.left() + margins.right()
        if isinstance(parent, QFrame):
            insets += 2 * parent.frameWidth()
        parent = parent.parentWidget()
    return insets


def _action_button_floor(dlg: SettingsDialog) -> int:
    """Width the reading column needs to seat the widest action button whole."""
    floor = 0
    for index in range(dlg._tabs.count()):
        page = dlg._tabs.widget(index)
        if page is None:
            continue
        for button in page.findChildren(QPushButton):
            # A hidden half (the inactive connection mode, the advanced groups
            # while the toggle is off) does not have to fit.
            if button.isVisibleTo(page):
                floor = max(floor, button.sizeHint().width() + _horizontal_insets(button))
    return floor


# Style frames, form spacing and the spanning-row inset are not all reported as
# layout margins, and a page that scrolls loses the vertical bar's width from its
# viewport: both come out of the measure, or a caption that drives it lands on
# the edge (the 200% Russian one did, by six).
_COLUMN_FLOOR_SLACK = 8


def _scrollbar_allowance() -> int:
    """Width the vertical bar takes from a page's viewport (style-dependent)."""
    style = QApplication.style()
    return style.pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent) if style else 0


def fit_column_width(dlg: SettingsDialog) -> None:
    """Set every page's reading column to the one measure the content needs.

    The measure is ``_CONTENT_MAX_WIDTH`` unless an action button is wider: a
    ``QPushButton`` clips its label instead of eliding it and cannot wrap, so a
    long translation — or another platform's larger system metrics, which is how
    the Windows build exposed it — leaves it no way to adapt. The column takes
    the button's width and *every* tab follows, so the pages stay aligned;
    a pair of buttons stays ``_ActionRow``'s business, which stacks instead.
    """
    cap = max(
        _CONTENT_MAX_WIDTH,
        _action_button_floor(dlg) + max(_COLUMN_FLOOR_SLACK, _scrollbar_allowance()),
    )
    for column in dlg.findChildren(_CenteredColumn):
        column.set_max_width(cap)


def finalize_size(dlg: SettingsDialog, *, allow_shrink: bool = True) -> None:
    """Fit the dialog to its content, clamped to the screen so it stays usable.

    Each tab page scrolls (see ``tab_layout``), so a tall page no longer forces a
    tall, fixed window: the dialog is resizable and never larger than the screen.
    Pass ``allow_shrink=False`` when re-fitting after a change (the advanced
    toggle) so a size the user chose is never reduced or de-maximized.
    """

    hint = dlg.sizeHint()
    fit_column_width(dlg)
    content_width = _content_width(dlg)
    available = _available_screen_size(dlg)
    if available is None:
        width = max(hint.width(), 640, content_width)
        height = hint.height()
    else:
        width = max(640, hint.width(), content_width)
        width = min(width, int(available.width() * _SCREEN_SIZE_FRACTION))
        height = min(hint.height(), int(available.height() * _SCREEN_SIZE_FRACTION))
    dlg.setMinimumWidth(width)
    dlg.setMinimumHeight(min(480, height))
    # Never disturb a maximized window; when re-fitting, never shrink a size the
    # user chose (only grow a too-small dialog) and skip no-op resizes.
    if dlg.isMaximized():
        return
    if not allow_shrink and dlg.width() >= width and dlg.height() >= height:
        return
    if dlg.width() == width and dlg.height() == height:
        return
    dlg.resize(width, height)


def fit_current_tab(dlg: SettingsDialog) -> None:
    """Grow the dialog for the current tab when its content fits on screen.

    The scroll area shows its vertical bar as soon as the client area is a few
    pixels shorter than the page (wrapped description, frame). Re-measure after
    the layout settles and grow once, bounded by the same screen fraction as
    ``finalize_size``. Never shrink or disturb a maximized window.
    """
    if not dlg.isVisible() or dlg.isMaximized():
        return
    fit_column_width(dlg)
    page = dlg._tabs.currentWidget()
    column = page.findChild(_CenteredColumn) if page is not None else None
    if column is None:
        return
    viewport = column.parentWidget()
    scroll = viewport.parentWidget() if viewport is not None else None
    if not isinstance(scroll, QScrollArea):
        return
    layout = dlg.layout()
    if layout is not None:
        layout.activate()
    available = _available_screen_size(dlg)
    limit_w = int(available.width() * _SCREEN_SIZE_FRACTION) if available is not None else None
    limit_h = int(available.height() * _SCREEN_SIZE_FRACTION) if available is not None else None

    # Width first: a wider viewport can change the wrapped height.
    needed_w = max(column.sizeHint().width(), column.max_width) + _chrome_width(dlg, scroll)
    target_w = min(needed_w, limit_w) if limit_w is not None else needed_w
    if target_w > dlg.width():
        dlg.resize(target_w, dlg.height())
    dlg.setMinimumWidth(max(dlg.minimumWidth(), target_w))
    if layout is not None:
        layout.activate()

    overflow = scroll.verticalScrollBar().maximum()
    if overflow <= 0:
        return
    frame = max(0, dlg.frameGeometry().height() - dlg.geometry().height())
    target_h = dlg.height() + overflow + frame + 4
    if limit_h is not None:
        target_h = min(target_h, limit_h)
    if target_h > dlg.height():
        dlg.resize(dlg.width(), target_h)
