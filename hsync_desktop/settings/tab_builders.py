# mypy: disable-error-code="attr-defined"
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Widget builders for the ShareEditor tabs, and the sizing both windows share.

Split out of ``ShareEditor._load_ui`` (which only orchestrates them); each
builder operates on the editor instance and sets its widget attributes. The
sizing helpers (``finalize_size``, ``fit_current_tab``) also serve the
Preferences window: both keep their pages in ``_tabs``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from hsync_common.defaults import MAX_CONCURRENT_TRANSFERS_MAX
from PySide6.QtCore import QSize
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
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
    DEFAULT_MAX_CONCURRENT_TRANSFERS,
    GUI_TRASH_MAX_SIZE_GB_MAX,
    MASS_DELETE_PERCENT_MAX,
    MASS_DELETE_THRESHOLD_MAX,
    MAX_INBOUND_SIZE_MB_MAX,
    MAX_INBOUND_SIZE_MB_MIN,
    MIN_FREE_DISK_SPACE_MB_MAX,
    MIN_FREE_DISK_SPACE_MB_MIN,
    MIN_RESYNC_INTERVAL,
    RESYNC_MAX,
    TRASH_RETENTION_DAYS_MAX,
)
from hsync_desktop.i18n import tr
from hsync_desktop.icons import icon
from hsync_desktop.settings.form_helpers import (
    _replace_checkbox_with_combo,
    _replace_checkbox_with_toggle,
    _spin_box,
    _toggle_field,
    set_count_unit,
)
from hsync_desktop.settings.tab_indices import (
    _ADVANCED_TAB_INDEX,
    _CONNECTION_TAB_INDEX,
    _DELETED_FILES_TAB_INDEX,
    _SYNC_TAB_INDEX,
)
from hsync_desktop.settings.tab_layout import (
    _CONTENT_MAX_WIDTH,
    _CenteredColumn,
    reorganize_advanced_tab,
    reorganize_connection_tab,
    reorganize_sync_tab,
)
from hsync_desktop.widgets.interval_spin_box import IntervalSpinBox
from hsync_desktop.widgets.labels import muted_label
from hsync_desktop.widgets.rendezvous_suggestions import (
    add_rendezvous_suggestions,
    known_rendezvous,
)
from hsync_desktop.widgets.secret_reveal import add_reveal_toggle
from hsync_desktop.widgets.sidebar_pages import SidebarPages
from hsync_desktop.widgets.toggle_switch import ToggleSwitch

if TYPE_CHECKING:
    from hsync_desktop.settings.share_editor import ShareEditor


def style_browse_button(button: QToolButton) -> None:
    """Show a path field's browse button as a folder icon.

    Its name (tooltip and accessible name) is set with the other translations
    (``tab_translations.py::apply_translations``): a bare "…" told neither a
    sighted user nor a screen reader what the button does.
    """
    button.setText("")
    button.setIcon(icon("folder-open"))


def _browse_button(dlg: ShareEditor, name: str) -> QToolButton:
    """A new browse button for a path field (see ``style_browse_button``)."""
    button = QToolButton(dlg)
    button.setObjectName(name)
    style_browse_button(button)
    return button


def build_connection_banner(dlg: ShareEditor) -> None:
    """Create the warning banner shown at the top while a sync is active."""

    # Create info banner for when connection is active (hidden by default)
    dlg._connection_banner = QFrame(dlg)
    # Coloured by the theme (``themes.py::_APP_QSS``), so it follows dark mode.
    dlg._connection_banner.setObjectName("connectionBanner")
    banner_layout = QHBoxLayout(dlg._connection_banner)
    banner_layout.setContentsMargins(8, 4, 8, 4)
    dlg._banner_icon = QLabel("⚠️")
    dlg._banner_text = QLabel()
    dlg._banner_text.setWordWrap(True)
    banner_layout.addWidget(dlg._banner_icon)
    banner_layout.addWidget(dlg._banner_text, 1)
    dlg._connection_banner.hide()

    # Insert banner at the top of the main layout
    main_layout = dlg.findChild(QVBoxLayout, "mainLayout")
    if main_layout:
        main_layout.insertWidget(0, dlg._connection_banner)


def build_sync_tab(dlg: ShareEditor) -> None:
    """Build the Sync-tab widgets and their dynamic rows."""

    dlg.shared_path = dlg.findChild(QLineEdit, "sharedPath")
    dlg.btn_browse_shared = dlg.findChild(QToolButton, "btnBrowseShared")
    style_browse_button(dlg.btn_browse_shared)
    dlg.bucket = dlg.findChild(QLineEdit, "bucket")
    dlg.continuous, dlg._lbl_continuous = _replace_checkbox_with_toggle(dlg, "continuous")
    dlg.deletion_policy, dlg._lbl_deletion_policy = _replace_checkbox_with_combo(
        dlg, "deletionPolicy"
    )

    dlg.sync_direction_combo = QComboBox(dlg)
    dlg.sync_direction_combo.addItem("", "bidirectional")
    dlg.sync_direction_combo.addItem("", "upload-only")
    dlg.sync_direction_combo.addItem("", "download-only")
    dlg._lbl_sync_direction = QLabel(dlg)
    dlg.resync = IntervalSpinBox(MIN_RESYNC_INTERVAL, RESYNC_MAX, dlg)
    dlg.resync.setObjectName("resync")
    dlg.resync.setSuffix(" s")
    dlg.resync.setSpecialValueText(tr("settings.disabled"))
    dlg.retry_delay = dlg.findChild(QSpinBox, "retryDelay")
    dlg.stability_delay = dlg.findChild(QSpinBox, "stabilityDelay")
    dlg.max_wait = dlg.findChild(QSpinBox, "maxWait")
    dlg.filter_path = dlg.findChild(QLineEdit, "filterPath")
    dlg.min_free_disk_space = _spin_box(
        dlg,
        "minFreeDiskSpace",
        MIN_FREE_DISK_SPACE_MB_MIN,
        MIN_FREE_DISK_SPACE_MB_MAX,
        suffix=" MB",
        special_text=tr("settings.disabled"),
    )
    dlg.max_inbound_size = _spin_box(
        dlg,
        "maxInboundSize",
        MAX_INBOUND_SIZE_MB_MIN,
        MAX_INBOUND_SIZE_MB_MAX,
        suffix=" MB",
        special_text=tr("settings.disabled"),
    )
    dlg.compression_enabled, dlg._lbl_compression_enabled = _replace_checkbox_with_toggle(
        dlg, "noCompression"
    )
    dlg.dry_run, dlg._lbl_dry_run = _replace_checkbox_with_toggle(dlg, "dryRun")
    dlg.auto_sync, dlg._lbl_auto_sync = _replace_checkbox_with_toggle(dlg, "autoSync")
    dlg.auto_apply, dlg._lbl_auto_apply = _replace_checkbox_with_toggle(dlg, "autoApply")
    # Trash (ADR-0056): whether an applied deletion keeps its bytes, and for how
    # long. The switch owns "off", so the window never needs a magic 0 — the
    # client reads `--trash-retention 0` as "keep until the size budget evicts".
    dlg.trash_enabled, dlg._lbl_trash_enabled = _toggle_field(dlg, "trashEnabled")
    dlg.trash_retention = _spin_box(dlg, "trashRetention", 1, TRASH_RETENTION_DAYS_MAX)
    set_count_unit(dlg.trash_retention, "settings.trash_retention_days")
    dlg._lbl_trash_retention = QLabel(dlg)
    # A window (and a store budget) with the trash off would promise something
    # nothing backs: both spins follow the switch.
    dlg.trash_enabled.toggled.connect(dlg._set_trash_controls_enabled)
    # The store's budget (ADR-0056): 0 hands the cap back to the client, which
    # derives a share of the hosting filesystem.
    dlg.trash_max_size = _spin_box(
        dlg,
        "trashMaxSize",
        0,
        GUI_TRASH_MAX_SIZE_GB_MAX,
        suffix=" GB",
        special_text=tr("settings.auto"),
    )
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
    reorganize_sync_tab(dlg)


def build_connection_tab(dlg: ShareEditor) -> None:
    """Build the connection tab: the mode choice plus both modes' fields.

    The two ways of reaching the other devices are one decision, so they share
    one page: the radio pair says which one is in use and the matching half of
    the page is the only one shown (see ``ShareEditor._apply_connection_mode``).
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

    reorganize_connection_tab(dlg)


def _build_server_fields(dlg: ShareEditor) -> None:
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
    dlg.btn_browse_ca_cert = _browse_button(dlg, "btnBrowseCaCert")
    dlg.http_timeout = dlg.findChild(QSpinBox, "httpTimeout")

    # Server TLS trust policy combo (ADR-0036).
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


def _build_direct_fields(dlg: ShareEditor) -> None:
    """Create the direct-mode fields (placed by ``reorganize_connection_tab``)."""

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
    dlg.p2p_port = dlg.findChild(QSpinBox, "p2pPort")
    dlg.rendezvous_timeout = dlg.findChild(QSpinBox, "rendezvousTimeout")

    # Rendezvous (optional) – cross-network rendezvous through a rdv/1 node.
    dlg.p2p_rendezvous = QLineEdit(dlg)
    dlg.p2p_rendezvous.setObjectName("p2pRendezvous")
    dlg.p2p_rendezvous.setPlaceholderText("rdv.example.net")
    dlg._p2p_rendezvous_suggest = add_rendezvous_suggestions(
        dlg.p2p_rendezvous, known_rendezvous(parent=dlg)
    )
    dlg._lbl_p2p_rendezvous = QLabel(dlg)

    # Trust policy (ADR-0036): how the client authenticates the rendezvous.
    dlg.p2p_rendezvous_trust = QComboBox(dlg)
    dlg.p2p_rendezvous_trust.setObjectName("p2pRendezvousTrust")
    dlg._lbl_p2p_rendezvous_trust = QLabel(dlg)
    dlg._populate_rendezvous_trust()

    # Transport selector (RFC 8305): how the client reaches the discovery
    # server(s) — auto races QUIC/UDP (preferred) and TLS/TCP, quic/tcp use one
    # transport only.
    dlg.p2p_rendezvous_transport = QComboBox(dlg)
    dlg.p2p_rendezvous_transport.setObjectName("p2pRendezvousTransport")
    dlg._lbl_p2p_rendezvous_transport = QLabel(dlg)
    dlg._populate_rendezvous_transport()

    # Manage trusted keys (ADR-0036): opens the known-hosts / known-peers
    # dialog that edits the shared stores via the hsync CLI.
    dlg.btn_manage_trusted_keys = QPushButton(dlg)
    dlg.btn_manage_trusted_keys.setObjectName("btnManageTrustedKeys")
    dlg.btn_manage_trusted_keys.clicked.connect(dlg._open_trusted_keys)

    # Verify the configured rendezvous answers (probes its certificate via the
    # client; mirrors the server panel's Test Connection button).
    dlg.btn_test_rendezvous = QPushButton(dlg)
    dlg.btn_test_rendezvous.setObjectName("btnTestRendezvous")
    dlg.btn_test_rendezvous.clicked.connect(dlg._on_test_rendezvous)

    # UPnP toggle for the master TCP port (only effective with a rendezvous).
    dlg.p2p_upnp, dlg._lbl_p2p_upnp = _toggle_field(dlg, "p2pUpnp")

    # "Exclude the local network": disable mDNS discovery and rely on the
    # configured discovery server(s) only; enabled only while a discovery server
    # is configured (see ``ShareEditor._refresh_no_mdns_enabled``).
    dlg.no_mdns, dlg._lbl_no_mdns = _toggle_field(dlg, "noMdns")

    # NTP hosts (ADR-0023) – comma-separated SNTP servers passed to
    # hsync-client via the HSYNC_NTP_HOSTS environment variable.
    dlg.ntp_hosts = QLineEdit(dlg)
    dlg.ntp_hosts.setObjectName("ntpHosts")
    dlg.ntp_hosts.setPlaceholderText("pool.ntp.org, time.cloudflare.com, time.google.com")
    dlg._lbl_ntp_hosts = QLabel(dlg)

    dlg.prefer_master, dlg._lbl_prefer_master = _replace_checkbox_with_toggle(dlg, "preferMaster")
    # Mutually exclusive with Prefer Master.
    dlg.never_master, dlg._lbl_never_master = _toggle_field(dlg, "neverMaster")

    # New-primary trust policy: how a first-seen master certificate becomes
    # trusted (ADR-0040).
    dlg.p2p_trust = QComboBox(dlg)
    dlg.p2p_trust.setObjectName("p2pTrust")
    dlg._lbl_p2p_trust = QLabel(dlg)

    # Peer-mesh roles (p2p only): serve blocks to other devices, download
    # them from other devices, publish this device's file index. One switch
    # per capability, each with its own --no-* flag; the caps are env-only
    # (HSYNC_P2P_PEER_READ_CAP, HSYNC_P2P_PEER_SOURCES_MAX).
    dlg.serve_blocks, dlg._lbl_serve_blocks = _toggle_field(dlg, "serveBlocks")
    dlg.fetch_from_peers, dlg._lbl_fetch_from_peers = _toggle_field(dlg, "fetchFromPeers")
    dlg.publish_inventory, dlg._lbl_publish_inventory = _toggle_field(dlg, "publishInventory")
    dlg.peer_read_cap = _spin_box(dlg, "peerReadCap", 1, 32)
    dlg._lbl_peer_read_cap = QLabel(dlg)
    dlg.peer_sources_max = _spin_box(dlg, "peerSourcesMax", 1, 8)
    dlg._lbl_peer_sources_max = QLabel(dlg)


def build_advanced_tab(dlg: ShareEditor) -> None:
    """Build the Advanced-tab widgets and the deletion guard's controls.

    The guard's switch and thresholds are laid out on the Deleted files tab
    (``tab_layout.reorganize_deleted_files_tab``), built after every tab.
    """

    dlg.autotune, dlg._lbl_autotune = _replace_checkbox_with_toggle(dlg, "autotuneEnabled")
    dlg.delta_enabled, dlg._lbl_delta_enabled = _replace_checkbox_with_toggle(dlg, "deltaEnabled")
    dlg.early_transfer, dlg._lbl_early_transfer = _toggle_field(dlg, "earlyTransfer")
    dlg._lbl_early_transfer_note = muted_label()
    dlg.mass_delete_guard, dlg._lbl_mass_delete_guard = _replace_checkbox_with_toggle(
        dlg, "massDeleteGuard"
    )

    dlg.logfile = dlg.findChild(QLineEdit, "logfile")
    dlg.btn_browse_logfile = _browse_button(dlg, "btnBrowseLogfile")

    disabled = tr("settings.disabled")
    dlg.max_concurrent_transfers = _spin_box(
        dlg,
        "maxConcurrentTransfers",
        DEFAULT_MAX_CONCURRENT_TRANSFERS,
        MAX_CONCURRENT_TRANSFERS_MAX,
        special_text=tr("settings.auto"),
    )
    dlg.delta_min_file_size = _spin_box(dlg, "deltaMinFileSize", 0, 10_000_000, suffix=" KB")
    dlg.delta_min_file_size_p2p = _spin_box(dlg, "deltaMinFileSizeP2p", 0, 10_000_000, suffix=" KB")
    dlg.mass_delete_threshold = _spin_box(
        dlg, "massDeleteThreshold", 0, MASS_DELETE_THRESHOLD_MAX, special_text=disabled
    )
    dlg.mass_delete_percent = _spin_box(
        dlg, "massDeletePercent", 0, MASS_DELETE_PERCENT_MAX, suffix=" %", special_text=disabled
    )
    # Both thresholds mean nothing with the guard off: they follow its switch.
    dlg.mass_delete_guard.toggled.connect(dlg._set_guard_controls_enabled)
    dlg._lbl_reset_state = muted_label()

    reorganize_advanced_tab(dlg)


def align_toggles_trailing(dlg: QWidget) -> None:
    """Put every switch at the end of its row, where settings pages keep them."""
    for toggle in dlg.findChildren(ToggleSwitch):
        toggle.set_trailing(True)


def set_tab_icons(dlg: ShareEditor) -> None:
    """Set the tab icons programmatically (theme icons are not portable)."""

    # Set tab icons programmatically (theme icons don't work cross-platform)
    dlg._tabs.setTabIcon(_SYNC_TAB_INDEX, icon("emblem-synchronizing"))
    dlg._tabs.setTabIcon(_CONNECTION_TAB_INDEX, icon("network-cloud"))
    dlg._tabs.setTabIcon(_DELETED_FILES_TAB_INDEX, icon("edit-delete"))
    dlg._tabs.setTabIcon(_ADVANCED_TAB_INDEX, icon("preferences-other"))


_SCREEN_SIZE_FRACTION = 0.9


def _available_screen_size(dlg: QWidget) -> QSize | None:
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


def _chrome_width(host: QWidget, scroll: QScrollArea) -> int:
    """Width the window spends outside the page viewport (frame, bars, tabs, list).

    Style- and font-dependent, so take it from the live geometry: the constant
    above is only the pre-show estimate, and it under-sizes the window where the
    platform rounds its metrics up, leaving the widest row clipped.
    """

    viewport = scroll.viewport().width()
    if viewport <= 0:
        return _CONTENT_WIDTH_MARGIN
    return max(_CONTENT_WIDTH_MARGIN, host.width() - viewport)


def _content_width(dlg: QWidget) -> int:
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
    return widest + _CONTENT_WIDTH_MARGIN + _sidebar_width(dlg) if widest else 0


def _sidebar_width(dlg: QWidget) -> int:
    """Width of the page navigation beside the content column."""
    tabs = dlg._tabs
    return tabs.navigation_width() if isinstance(tabs, SidebarPages) else 0


def _horizontal_insets(widget: QWidget) -> int:
    """Horizontal margins between *widget* and the column that holds it.

    Sums the layout margins on the way up, plus the frame of every framed
    container (a group box border is spacing the layout margins do not report)
    and each widget's own contents margins: ``QGroupBox`` sets those from the
    style's frame, which the native windows11 style makes wider than Fusion.
    """
    insets = 0
    parent = widget.parentWidget()
    while parent is not None and not isinstance(parent, _CenteredColumn):
        own = parent.contentsMargins()
        insets += own.left() + own.right()
        layout = parent.layout()
        if layout is not None:
            margins = layout.contentsMargins()
            insets += margins.left() + margins.right()
        if isinstance(parent, QFrame):
            insets += 2 * parent.frameWidth()
        parent = parent.parentWidget()
    return insets


def _action_button_floor(dlg: QWidget) -> int:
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


def fit_column_width(dlg: QWidget) -> None:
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


def finalize_size(dlg: QWidget, *, allow_shrink: bool = True) -> None:
    """Fit *dlg* to its content, clamped to the screen so it stays usable.

    Each tab page scrolls (see ``tab_layout``), so a tall page never forces a
    tall, fixed window: the window is resizable and never larger than the
    screen. A widget embedded in a window (the share editor) only sets its
    minimum size; its window owns the geometry. Pass ``allow_shrink=False`` when
    re-fitting after a change (the advanced toggle) so a size the user chose is
    never reduced or de-maximized.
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
    if not dlg.isWindow():
        return
    # Never disturb a maximized window; when re-fitting, never shrink a size the
    # user chose (only grow a too-small dialog) and skip no-op resizes.
    if dlg.isMaximized():
        return
    if not allow_shrink and dlg.width() >= width and dlg.height() >= height:
        return
    if dlg.width() == width and dlg.height() == height:
        return
    dlg.resize(width, height)


def fit_current_tab(dlg: QWidget, *, grow_height: bool = True) -> None:
    """Grow the window for the current tab when its content fits on screen.

    The scroll area shows its vertical bar as soon as the client area is a few
    pixels shorter than the page (wrapped description, frame). Re-measure after
    the layout settles and grow the window holding *dlg* once, bounded by the
    same screen fraction as ``finalize_size``. Never shrink or disturb a
    maximized window. With ``grow_height=False`` only the width follows the
    content and a tall page scrolls (the Shares window keeps its height).
    """
    host = dlg.window()
    if not dlg.isVisible() or host.isMaximized():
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
    layout = host.layout()
    if layout is not None:
        layout.activate()
    available = _available_screen_size(dlg)
    limit_w = int(available.width() * _SCREEN_SIZE_FRACTION) if available is not None else None
    limit_h = int(available.height() * _SCREEN_SIZE_FRACTION) if available is not None else None

    # Width first: a wider viewport can change the wrapped height.
    chrome = _chrome_width(host, scroll)
    needed_w = max(column.sizeHint().width(), column.max_width) + chrome
    if limit_w is not None and host.width() <= limit_w:
        target_w = min(needed_w, limit_w)
    else:
        # The window already sits past the screen fraction: capping the growth
        # there would leave the column narrower than its measure and clip an
        # action button (which has no horizontal scroll to reveal it).
        target_w = needed_w
    if target_w > host.width():
        host.resize(target_w, host.height())
    # *dlg*'s own share of that width: what is left once the window's other
    # parts (the share list beside an editor) are taken out.
    outside = host.width() - dlg.width()
    dlg.setMinimumWidth(max(dlg.minimumWidth(), target_w - outside))
    if layout is not None:
        layout.activate()

    if not grow_height:
        return
    overflow = scroll.verticalScrollBar().maximum()
    if overflow <= 0:
        return
    frame = max(0, host.frameGeometry().height() - host.geometry().height())
    target_h = host.height() + overflow + frame + 4
    if limit_h is not None:
        target_h = min(target_h, limit_h)
    if target_h > host.height():
        host.resize(host.width(), target_h)
