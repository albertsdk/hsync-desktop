# mypy: disable-error-code="attr-defined"
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Regroup the Sync/p2p/Server tabs into ``QGroupBox`` sections.

Each mode tab also opens with its one-line purpose label. Split out of
``SettingsDialog`` (the methods are pure UI construction on the dialog
instance); ``SettingsDialog`` keeps thin wrappers calling these.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.docs_links import (
    SETTINGS_ADVANCED_GUIDE,
    SETTINGS_CONNECTION_GUIDE,
    SETTINGS_GENERAL_GUIDE,
    SETTINGS_SYNC_GUIDE,
)
from hsync_desktop.i18n import tr
from hsync_desktop.settings.form_helpers import (
    _action_row,
    add_advanced_row,
)
from hsync_desktop.settings.tab_indices import (
    _ADVANCED_TAB_INDEX,
    _CONNECTION_TAB_INDEX,
    _GENERAL_TAB_INDEX,
    _SYNC_TAB_INDEX,
)
from hsync_desktop.widgets.forms import add_row
from hsync_desktop.widgets.labels import muted_label
from hsync_desktop.widgets.links import help_link
from hsync_desktop.widgets.text import escape_mnemonics, two_line_width

if TYPE_CHECKING:
    from hsync_desktop.settings.dialog import SettingsDialog

# Desktop settings pages never stretch a form across the whole window: the
# content keeps one bounded column, centred in the page, so controls stay a
# readable width whatever the window size. This is the measure every tab shares;
# ``tab_builders.fit_column_width`` raises it for the one thing that cannot
# reflow inside it — an action button, whose label neither wraps nor elides.
_CONTENT_MAX_WIDTH = 640
# ``tab_builders.finalize_size`` keeps the dialog at least 640 px wide; the mode
# option sentences must wrap inside that page instead of asking for more. The cap
# includes the label's own insets, so it is the text measure plus the 24/20 px
# indents ``_mode_line`` applies.
_TAB_DESCRIPTION_MAX_WIDTH = _CONTENT_MAX_WIDTH - 40

# QFormLayout has no column stretch: the caption column only widens when the
# labels ask for it, so short captions leave the field column to absorb almost
# the whole page and long descriptions wrap inside a narrow gutter. Giving every
# caption a shared minimum splits the reading column roughly in half — the
# descriptions get room to breathe and the value controls (combo/spin/check)
# keep more than they need. It is a minimum, not a fixed width, so a longer
# translation still wraps inside the same column instead of widening the page.
_LABEL_COLUMN_FRACTION = 0.45
_LABEL_COLUMN_MIN_WIDTH = int(_CONTENT_MAX_WIDTH * _LABEL_COLUMN_FRACTION)
# Caption inset of a row that depends on the switch above it.
_NESTED_ROW_INDENT = 16


class _CenteredColumn(QWidget):
    """Keep one child centred in one reading column, full height.

    A plain box layout either stretches the column across the whole window or
    leaves it at its size hint beside the spacer items (Qt gives the extra space
    to the spacers). This wrapper gives the child exactly
    ``min(width, max_width)``, so the settings page keeps one bounded reading
    column, centred when the window grows.

    ``max_width`` is a hard cap: every tab keeps the same measure whatever its
    content asks for, and the rows adapt instead (captions wrap, action rows
    stack — see ``widgets/forms.py::add_row`` and ``_ActionRow``). A cap that
    yields to a child's size hint makes the column, and the window behind it,
    follow the widest label of the widest tab — which at a large system font or
    in a long translation is not the same tab on every desktop.

    The width always belongs to the host: a parent layout stretches the wrapper,
    a scroll area sizes it to its viewport. ``reapply_size_on_layout_request``
    exists for the scroll-area host only (see ``event``).
    """

    def __init__(
        self,
        child: QWidget,
        max_width: int,
        *,
        reapply_size_on_layout_request: bool = False,
    ) -> None:
        super().__init__()
        self._child = child
        self._max_width = max_width
        self._reapply_size_on_layout_request = reapply_size_on_layout_request
        child.setParent(self)

    def _max_child_width(self) -> int:
        """The column cap, whatever the content asks for."""
        return self._max_width

    @property
    def max_width(self) -> int:
        """The measure this column was given (``tab_builders.fit_column_width``)."""
        return self._max_width

    def set_max_width(self, width: int) -> None:
        """Change the measure (``tab_builders.fit_column_width`` owns the value)."""
        if width == self._max_width:
            return
        self._max_width = width
        self._apply_child_geometry()
        self.updateGeometry()

    def _apply_child_geometry(self) -> None:
        width = min(self.width(), self._max_child_width())
        self._child.setGeometry((self.width() - width) // 2, 0, width, self.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_child_geometry()

    def _child_height(self) -> int:
        """The height the child needs at the width it is (or will be) given.

        A column of wrapped captions and stacking action rows is taller at its
        real width than its size hint says (the hint is measured at the hint's
        own width), so the box layout inside would squeeze every row to fit.
        """
        hint = self._child.sizeHint()
        height = hint.height()
        if self._child.hasHeightForWidth():
            width = min(self.width(), self._max_child_width()) or hint.width()
            height = max(height, self._child.heightForWidth(width))
        return height

    def sizeHint(self) -> QSize:
        hint = self._child.sizeHint()
        # A child's preferred height can be smaller than what it requires (a
        # label with a reserved minimum height): never advertise less than the
        # child's minimum, or the wrapper clips it.
        height = max(self._child_height(), self._child.minimumSizeHint().height())
        return QSize(min(hint.width(), self._max_child_width()), height)

    def minimumSizeHint(self) -> QSize:
        # The scroll area sizes this wrapper to its minimum height when the
        # viewport is shorter, and the form layout then squeezes every row to
        # fit — clipping wrapped labels and action buttons. Demand the height
        # the content actually needs so the page scrolls instead of squashing;
        # the width stays 0 so the column can still shrink horizontally.
        return QSize(0, self._child_height())

    def event(self, event) -> bool:
        # A child layout change (a revealed row, a re-wrapped label) raises this
        # wrapper's minimum height, but the scroll area only re-sizes its widget
        # on a Resize event. Re-apply our own size so that event fires; otherwise
        # the page keeps the stale height and the form squeezes the new rows.
        # Only the scroll-area host may do this: resizing a plain page item to
        # its size hint shrinks it below the width its parent layout gave it, so
        # the tab description stopped matching the column of the groups below.
        if self._reapply_size_on_layout_request and event.type() == QEvent.Type.LayoutRequest:
            self.adjustSize()
        return super().event(event)


def apply_label_column(dlg: SettingsDialog) -> None:
    """Give every settings form a wider caption column and a narrower field one.

    Called once after the tabs are built: QFormLayout sizes the caption column
    from the labels' own hints, so short captions leave the value column with
    almost all the width and descriptions wrap in a narrow gutter. A shared
    minimum on each caption widens the description column consistently across
    tabs; the value column takes the remainder. Spanning rows (action buttons,
    helper text) have no label role and are left untouched.
    """
    for index in range(dlg._tabs.count()):
        page = dlg._tabs.widget(index)
        if page is None:
            continue
        for form in page.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                widget = item.widget() if item is not None else None
                if isinstance(widget, QLabel):
                    widget.setMinimumWidth(_LABEL_COLUMN_MIN_WIDTH)


def _detach_layout(widget: QWidget) -> None:
    """Detach *widget*'s current layout so a fresh one can be installed.

    Qt has no "remove layout": clearing the emptied layout and re-parenting it
    to a transient ``QWidget`` releases the original widget.
    """
    old = widget.layout()
    if old is not None:
        while old.count():
            old.takeAt(0)
        _tmp = QWidget()
        _tmp.setLayout(old)


def _group_box(title_key: str) -> QGroupBox:
    """A titled group box whose title shows its ``&`` literally."""

    return QGroupBox(escape_mnemonics(tr(title_key)))


def _spanning_row(form: QFormLayout, widget: QWidget) -> None:
    """Add *widget* across both columns (see ``form_helpers._action_row``)."""

    form.addRow(widget)


def _add_path_row(form: QFormLayout, label: QLabel, field: QWidget, browse: QWidget) -> None:
    """A labelled path field with its browse button beside it.

    Every path a user may type can also be picked: a typed path is where typos
    hide, and the picker is the only way to find a file one does not know the
    location of.
    """
    row = QHBoxLayout()
    row.addWidget(field)
    row.addWidget(browse)
    label.setWordWrap(True)
    label.setBuddy(field)
    form.addRow(label, row)


def _tab_help_row(vbox: QVBoxLayout, text_key: str, url: str) -> QLabel:
    """Add a tab's single documentation link above its first group.

    One entry point per tab, not one per group: the page it opens mirrors the tab
    group by group, so a per-group link would repeat one destination and add a
    row to every group. It sits first because the page scrolls — a link at the
    bottom is invisible until the user scrolls to it.
    """

    link = help_link(text_key, url, icon="help-about")
    vbox.addWidget(link)
    return link


def _scroll_area(widget: QWidget) -> QScrollArea:
    """A frame-less, resizable scroll area hosting ``widget`` (no horizontal scroll)."""

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(widget)
    return scroll


def _page_outer(tab: QWidget) -> QVBoxLayout:
    """The zero-margin outer layout a scrollable page hosts its scroll area in."""

    outer = QVBoxLayout(tab)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    return outer


def _scrollable_page(tab: QWidget) -> tuple[QVBoxLayout, QVBoxLayout]:
    """Host a page's content in a scroll area and return ``(outer, inner)``.

    ``outer`` is the page's top-level layout (the scroll area itself); ``inner``
    is the scroll content where the groups go, so a tall page scrolls instead of
    forcing the dialog to grow (see ``tab_builders.finalize_size``). The top
    inset keeps the first group box off the tab bar: the pages carry no purpose
    line, so the breathing room comes from these margins.
    """

    outer = _page_outer(tab)
    content = QWidget()
    inner = QVBoxLayout(content)
    inner.setContentsMargins(12, 16, 12, 12)
    inner.setSpacing(16)
    outer.addWidget(
        _scroll_area(
            _CenteredColumn(content, _CONTENT_MAX_WIDTH, reapply_size_on_layout_request=True)
        ),
        1,
    )
    return outer, inner


def reorganize_general_tab(dlg: SettingsDialog) -> None:
    """Reorganize the General tab into grouped sections using QGroupBox.

    Three sections, the grouping every HIG recommends (2–4 groups, none with a
    single row): appearance first (what a first run needs), then notifications,
    then the window/startup behaviour. The advanced disclosure is not on this
    page: it changes what every page shows, so it sits under the page list
    (``install_advanced_footer``).
    """
    general_tab = dlg._tabs.widget(_GENERAL_TAB_INDEX)
    if not general_tab:
        return

    lbl_language: QLabel = dlg.findChild(QLabel, "lblLanguage")  # type: ignore[assignment]
    lbl_theme: QLabel = dlg.findChild(QLabel, "lblTheme")  # type: ignore[assignment]

    # Detach the original form layout.
    _detach_layout(general_tab)

    _outer, vbox = _scrollable_page(general_tab)

    dlg._lbl_help_general = _tab_help_row(vbox, "help.settings_general", SETTINGS_GENERAL_GUIDE)

    # Group 1: appearance and language (what a first launch needs).
    dlg._grp_general_appearance = _group_box("settings.group.appearance")
    f1 = QFormLayout(dlg._grp_general_appearance)
    add_row(f1, lbl_language, dlg.lang_combo)
    add_row(f1, lbl_theme, dlg.theme_combo)
    add_row(f1, dlg._lbl_font_scale, dlg.font_scale_combo)
    vbox.addWidget(dlg._grp_general_appearance)

    # Group 2: the master switch and the per-event rows it gates. The category
    # rows are flattened into this same form, so their captions and switches
    # share the page's two columns instead of a nested, differently-indented
    # block.
    dlg._grp_general_notifications = _group_box("settings.group.notifications")
    f2 = QFormLayout(dlg._grp_general_notifications)
    add_row(f2, dlg._lbl_notifications, dlg.notifications_enabled)
    f2.addRow(dlg._lbl_notifications_categories)
    for toggle, label in dlg.notification_toggles.values():
        # Indented under "Notify me about": the master switch above gates them.
        label.setContentsMargins(_NESTED_ROW_INDENT, 0, 0, 0)
        add_row(f2, label, toggle)
    vbox.addWidget(dlg._grp_general_notifications)

    # Group 3: window behaviour and startup.
    dlg._grp_general_window = _group_box("settings.group.window")
    f3 = QFormLayout(dlg._grp_general_window)
    add_row(f3, dlg._lbl_tooltips, dlg.tooltips_enabled)
    add_row(f3, dlg._lbl_show_log_panel, dlg.show_log_panel)
    add_row(f3, dlg._lbl_start_at_login, dlg.start_at_login)
    add_row(f3, dlg._lbl_update_check, dlg.update_check)
    vbox.addWidget(dlg._grp_general_window)

    vbox.addStretch()


def install_advanced_footer(dlg: SettingsDialog) -> None:
    """Put the advanced disclosure under the page list.

    It adds a page to that list and rows to the others, so it belongs beside the
    navigation, reachable from every page: on the General page it was a switch
    the user had to find before knowing the Advanced page existed.
    """
    footer = QWidget()
    footer.setObjectName("settingsSidebarFooter")
    row = QHBoxLayout(footer)
    row.setContentsMargins(16, 8, 8, 12)
    dlg._lbl_show_advanced.setWordWrap(True)
    dlg._lbl_show_advanced.setBuddy(dlg.show_advanced)
    row.addWidget(dlg._lbl_show_advanced, 1)
    row.addWidget(dlg.show_advanced, 0, Qt.AlignmentFlag.AlignVCenter)
    fit_advanced_caption(dlg)
    _RefitCaptionOnFontChange(dlg)
    dlg._tabs.set_footer(footer)


def fit_advanced_caption(dlg: SettingsDialog) -> None:
    """Let the advanced caption wrap to two lines at most.

    Squeezed to the page list's width it broke into a column of single words;
    its minimum width widens the navigation pane just enough
    (``SidebarPages._fit_sidebar``). Call again after the text changes.
    """
    label = dlg._lbl_show_advanced
    label.setMinimumWidth(two_line_width(label.fontMetrics(), label.text()))


class _RefitCaptionOnFontChange(QObject):
    """Refit the advanced caption when its font changes (the app font scale is live)."""

    def __init__(self, dlg: SettingsDialog) -> None:
        super().__init__(dlg._lbl_show_advanced)
        self._dlg = dlg
        dlg._lbl_show_advanced.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FontChange:
            fit_advanced_caption(self._dlg)
        return False


def reorganize_sync_tab(dlg: SettingsDialog) -> None:
    """Reorganize the Sync tab into grouped sections using QGroupBox."""
    sync_tab = dlg._tabs.widget(_SYNC_TAB_INDEX)
    if not sync_tab:
        return

    # ── Collect label references from .ui ──────────────────
    lbl_shared: QLabel = dlg.findChild(QLabel, "lblSharedPath")  # type: ignore[assignment]
    lbl_bucket: QLabel = dlg.findChild(QLabel, "lblBucket")  # type: ignore[assignment]
    lbl_resync: QLabel = dlg.findChild(QLabel, "lblResync")  # type: ignore[assignment]
    lbl_retry: QLabel = dlg.findChild(QLabel, "lblRetryDelay")  # type: ignore[assignment]
    lbl_stability: QLabel = dlg.findChild(QLabel, "lblStabilityDelay")  # type: ignore[assignment]
    lbl_max_wait: QLabel = dlg.findChild(QLabel, "lblMaxWait")  # type: ignore[assignment]
    lbl_filter: QLabel = dlg.findChild(QLabel, "lblFilterPath")  # type: ignore[assignment]

    # ── Detach old layout ──────────────────────────────────
    _detach_layout(sync_tab)

    # ── Build new grouped layout inside a scroll area ──────
    _, vbox = _scrollable_page(sync_tab)

    dlg._lbl_help_sync = _tab_help_row(vbox, "help.settings_sync", SETTINGS_SYNC_GUIDE)

    # Group 1: Path & Bucket
    dlg._grp_path = _group_box("settings.group.path_bucket")
    f1 = QFormLayout(dlg._grp_path)
    add_row(f1, lbl_bucket, dlg.bucket)
    _add_path_row(f1, lbl_shared, dlg.shared_path, dlg.btn_browse_shared)
    vbox.addWidget(dlg._grp_path)

    # Group 2: Sync Mode. "Apply changes that delete nothing" and "Simulation
    # Mode" are advanced: revealed in place under this group when the advanced
    # options are on (they change the run, engine-level behaviour).
    dlg._grp_sync = _group_box("settings.group.sync_mode")
    f2 = QFormLayout(dlg._grp_sync)
    add_row(f2, dlg._lbl_sync_direction, dlg.sync_direction_combo)
    add_row(f2, dlg._lbl_deletion_policy, dlg.deletion_policy)
    add_row(f2, dlg._lbl_continuous, dlg.continuous)
    add_row(f2, dlg._lbl_auto_sync, dlg.auto_sync)
    add_advanced_row(dlg, f2, dlg._lbl_auto_apply, dlg.auto_apply)
    add_advanced_row(dlg, f2, dlg._lbl_dry_run, dlg.dry_run)
    vbox.addWidget(dlg._grp_sync)

    # Group 3: what is synchronized (scope). Choosing the subfolder and the
    # ignored patterns is part of "what to sync", not an engine knob.
    dlg._grp_scope = _group_box("settings.group.what_to_sync")
    f3 = QFormLayout(dlg._grp_scope)
    add_row(f3, lbl_filter, dlg.filter_path)
    add_row(f3, dlg._lbl_ignore_patterns, dlg.ignore_patterns)
    f3.addRow(_action_row(dlg.btn_edit_hsyncignore))
    vbox.addWidget(dlg._grp_scope)

    # Group 4: the local trash a deletion keeps its bytes in.
    dlg._grp_trash = _group_box("settings.group.trash")
    f4 = QFormLayout(dlg._grp_trash)
    add_row(f4, dlg._lbl_trash_enabled, dlg.trash_enabled)
    add_row(f4, dlg._lbl_trash_retention, dlg.trash_retention)
    add_row(f4, dlg._lbl_trash_max_size, dlg.trash_max_size)
    vbox.addWidget(dlg._grp_trash)

    # Group 5 (advanced): Timing & Intervals.
    dlg._grp_timing = _group_box("settings.group.timing")
    f5 = QFormLayout(dlg._grp_timing)
    add_row(f5, lbl_resync, dlg.resync)
    add_row(f5, lbl_retry, dlg.retry_delay)
    add_row(f5, lbl_stability, dlg.stability_delay)
    add_row(f5, lbl_max_wait, dlg.max_wait)
    dlg._advanced_groups.append(dlg._grp_timing)
    vbox.addWidget(dlg._grp_timing)

    # Group 6 (advanced): transfer constraints.
    dlg._grp_transfer = _group_box("settings.group.transfer")
    f6 = QFormLayout(dlg._grp_transfer)
    add_row(f6, dlg._lbl_compression_enabled, dlg.compression_enabled)
    dlg._lbl_min_free_disk_space = QLabel(tr("settings.min_free_disk_space"))
    add_row(f6, dlg._lbl_min_free_disk_space, dlg.min_free_disk_space)
    dlg._lbl_max_inbound_size = QLabel(tr("settings.max_inbound_size"))
    add_row(f6, dlg._lbl_max_inbound_size, dlg.max_inbound_size)
    dlg._advanced_groups.append(dlg._grp_transfer)
    vbox.addWidget(dlg._grp_transfer)

    vbox.addStretch()


def _mode_line(key: str) -> QLabel:
    """The muted sentence under one connection-mode option, capped to the column."""

    label = muted_label(tr(key))
    # Indented under the option's own text, so the two sentences read as the
    # options' subtitles rather than as page paragraphs.
    label.setContentsMargins(24, 0, 20, 8)
    label.setMaximumWidth(_TAB_DESCRIPTION_MAX_WIDTH)
    return label


def reorganize_connection_tab(dlg: SettingsDialog) -> None:
    """Reorganize the connection tab: the mode choice, then its options.

    Both modes keep their own group boxes and the page shows one of them, so it
    is never as tall as the two together (see
    ``SettingsDialog._apply_connection_mode``): the mode not in use is a single
    muted line naming what it holds.
    """

    page = dlg._tabs.widget(_CONNECTION_TAB_INDEX)
    if not page:
        return

    lbl_group: QLabel = dlg.findChild(QLabel, "lblP2pGroup")  # type: ignore[assignment]
    lbl_key: QLabel = dlg.findChild(QLabel, "lblP2pKey")  # type: ignore[assignment]
    lbl_port: QLabel = dlg.findChild(QLabel, "lblP2pPort")  # type: ignore[assignment]
    lbl_rendezvous: QLabel = dlg.findChild(QLabel, "lblRendezvousTimeout")  # type: ignore[assignment]
    lbl_server_url: QLabel = dlg.findChild(QLabel, "lblServerUrl")  # type: ignore[assignment]
    lbl_api_key: QLabel = dlg.findChild(QLabel, "lblApiKey")  # type: ignore[assignment]
    lbl_ca_cert: QLabel = dlg.findChild(QLabel, "lblCaCert")  # type: ignore[assignment]
    lbl_timeout: QLabel = dlg.findChild(QLabel, "lblHttpTimeout")  # type: ignore[assignment]

    # The builders create the buttons only: each action pair is one aligned row.
    manage_direct = _action_row(dlg.btn_manage_trusted_keys, dlg.btn_test_rendezvous)
    manage_server = _action_row(dlg.btn_manage_trusted_keys_server, dlg.btn_test_connection)

    _detach_layout(page)

    _, vbox = _scrollable_page(page)

    dlg._lbl_help_connection = _tab_help_row(
        vbox, "help.settings_connection", SETTINGS_CONNECTION_GUIDE
    )

    # Group 1: the choice itself, with the sentence that explains each option.
    dlg._grp_mode = _group_box("settings.group.connection_mode")
    mode_box = QVBoxLayout(dlg._grp_mode)
    dlg._lbl_mode_direct_desc = _mode_line("settings.p2p.description")
    dlg._lbl_mode_server_desc = _mode_line("settings.server_mode.description")
    mode_box.addWidget(dlg.mode_direct)
    mode_box.addWidget(dlg._lbl_mode_direct_desc)
    mode_box.addWidget(dlg.mode_server)
    mode_box.addWidget(dlg._lbl_mode_server_desc)
    vbox.addWidget(dlg._grp_mode)

    # Direct mode: group identity, device finding, role, sharing.
    dlg._direct_section = QWidget()
    direct = QVBoxLayout(dlg._direct_section)
    direct.setContentsMargins(0, 0, 0, 0)
    direct.setSpacing(8)

    dlg._grp_p2p_group = _group_box("settings.group.p2p_group")
    g1 = QFormLayout(dlg._grp_p2p_group)
    add_row(g1, lbl_group, dlg.p2p_group)
    add_row(g1, lbl_key, dlg.p2p_key)
    # Spanning warning: changing the shared password invalidates the key a
    # discovery server derives from it. Hidden until that condition holds.
    g1.addRow(dlg._lbl_p2p_key_rdv_warning)
    dlg._lbl_p2p_key_rdv_warning.setVisible(False)
    # The group key is derived from the shared password, so its action sits
    # right under that field; it only matters to a protected search server and
    # is hidden until one is configured (``SettingsDialog._refresh_group_key_button``).
    g1.addRow(_action_row(dlg.btn_show_group_key))
    # The listening port is a protocol detail: advanced, in place under Group.
    add_advanced_row(dlg, g1, lbl_port, dlg.p2p_port)
    direct.addWidget(dlg._grp_p2p_group)

    # Clock (ADR-0023): the OS time service is the primary source; this row is an
    # explicit override. It is shown without the advanced switch exactly when no
    # search server is configured — the only case where SNTP is the anchor — and
    # joins the advanced rows when one is (SettingsDialog._refresh_clock_group).
    dlg._grp_p2p_clock = _group_box("settings.group.p2p_clock")
    gc = QFormLayout(dlg._grp_p2p_clock)
    add_row(gc, dlg._lbl_ntp_hosts, dlg.ntp_hosts)
    dlg._lbl_ntp_restart = QLabel(dlg._grp_p2p_clock)
    dlg._lbl_ntp_restart.setObjectName("lblNtpRestart")
    dlg._lbl_ntp_restart.setWordWrap(True)
    dlg._lbl_ntp_restart.setVisible(False)
    _spanning_row(gc, dlg._lbl_ntp_restart)
    direct.addWidget(dlg._grp_p2p_clock)

    dlg._grp_p2p_rendezvous = _group_box("settings.group.p2p_rendezvous")
    g2 = QFormLayout(dlg._grp_p2p_rendezvous)
    add_row(g2, dlg._lbl_p2p_rendezvous, dlg.p2p_rendezvous)
    add_row(g2, dlg._lbl_p2p_rendezvous_trust, dlg.p2p_rendezvous_trust)
    # Spanning row: the pair needs more width than the field column leaves, and
    # ``_ActionRow`` trailing-aligns it to the content edge (stacking when even
    # the full width cannot hold both labels).
    g2.addRow(manage_direct)
    # Advanced, in place: protocol/timing knobs and the transport choice.
    add_advanced_row(dlg, g2, lbl_rendezvous, dlg.rendezvous_timeout)
    add_advanced_row(dlg, g2, dlg._lbl_p2p_rendezvous_transport, dlg.p2p_rendezvous_transport)
    add_advanced_row(dlg, g2, dlg._lbl_p2p_upnp, dlg.p2p_upnp)
    add_advanced_row(dlg, g2, dlg._lbl_no_mdns, dlg.no_mdns)
    direct.addWidget(dlg._grp_p2p_rendezvous)

    # Advanced-only: device role and new-primary trust policy.
    dlg._grp_p2p_role = _group_box("settings.group.p2p_role")
    g3 = QFormLayout(dlg._grp_p2p_role)
    add_row(g3, dlg._lbl_prefer_master, dlg.prefer_master)
    add_row(g3, dlg._lbl_never_master, dlg.never_master)
    add_row(g3, dlg._lbl_p2p_trust, dlg.p2p_trust)
    dlg._advanced_groups.append(dlg._grp_p2p_role)
    direct.addWidget(dlg._grp_p2p_role)

    # Advanced-only: peer-to-peer sharing toggles and their caps.
    dlg._grp_p2p_sharing = _group_box("settings.group.sharing")
    g4 = QFormLayout(dlg._grp_p2p_sharing)
    add_row(g4, dlg._lbl_serve_blocks, dlg.serve_blocks)
    add_row(g4, dlg._lbl_fetch_from_peers, dlg.fetch_from_peers)
    add_row(g4, dlg._lbl_publish_inventory, dlg.publish_inventory)
    add_row(g4, dlg._lbl_peer_read_cap, dlg.peer_read_cap)
    add_row(g4, dlg._lbl_peer_sources_max, dlg.peer_sources_max)
    dlg._advanced_groups.append(dlg._grp_p2p_sharing)
    direct.addWidget(dlg._grp_p2p_sharing)
    vbox.addWidget(dlg._direct_section)

    # Server mode: endpoint and identity, certificates, tuning.
    dlg._server_section = QWidget()
    server_box = QVBoxLayout(dlg._server_section)
    server_box.setContentsMargins(0, 0, 0, 0)
    server_box.setSpacing(8)

    dlg._grp_server = _group_box("settings.group.server")
    s1 = QFormLayout(dlg._grp_server)
    add_row(s1, lbl_server_url, dlg.server_url)
    add_row(s1, lbl_api_key, dlg.api_key)
    add_row(s1, dlg._lbl_server_trust, dlg.server_trust)
    # Spanning row, trailing-aligned to the same content edge as the inputs.
    s1.addRow(manage_server)
    # Request timeout is a tuning knob: advanced, in place under Server.
    add_advanced_row(dlg, s1, lbl_timeout, dlg.http_timeout)
    server_box.addWidget(dlg._grp_server)

    dlg._grp_server_certificates = _group_box("settings.group.server_certificates")
    s2 = QFormLayout(dlg._grp_server_certificates)
    add_row(s2, dlg._lbl_insecure, dlg.insecure)
    _add_path_row(s2, lbl_ca_cert, dlg.ca_cert, dlg.btn_browse_ca_cert)
    dlg._advanced_groups.append(dlg._grp_server_certificates)
    server_box.addWidget(dlg._grp_server_certificates)
    vbox.addWidget(dlg._server_section)

    vbox.addStretch()


def reorganize_advanced_tab(dlg: SettingsDialog) -> None:
    """Reorganize the Advanced tab into grouped sections using QGroupBox."""
    advanced_tab = dlg._tabs.widget(_ADVANCED_TAB_INDEX)
    if not advanced_tab:
        return

    lbl_logfile: QLabel = dlg.findChild(QLabel, "lblLogfile")  # type: ignore[assignment]

    _detach_layout(advanced_tab)

    _, vbox = _scrollable_page(advanced_tab)

    dlg._lbl_help_advanced = _tab_help_row(vbox, "help.settings_advanced", SETTINGS_ADVANCED_GUIDE)

    # Group 1: performance
    dlg._grp_advanced_perf = _group_box("settings.group.performance")
    f1 = QFormLayout(dlg._grp_advanced_perf)
    add_row(f1, dlg._lbl_autotune, dlg.autotune)
    dlg._lbl_max_concurrent = QLabel(tr("settings.max_concurrent_transfers"))
    add_row(f1, dlg._lbl_max_concurrent, dlg.max_concurrent_transfers)
    vbox.addWidget(dlg._grp_advanced_perf)

    # Group 2: delta transfer
    dlg._grp_advanced_delta = _group_box("settings.group.delta")
    f2 = QFormLayout(dlg._grp_advanced_delta)
    add_row(f2, dlg._lbl_delta_enabled, dlg.delta_enabled)
    dlg._lbl_delta_min = QLabel(tr("settings.delta_min_file_size"))
    add_row(f2, dlg._lbl_delta_min, dlg.delta_min_file_size)
    # One threshold per connection mode, one label: only the selected mode's row
    # is shown (``SettingsDialog._apply_connection_mode``).
    dlg._lbl_delta_min_p2p = QLabel(tr("settings.delta_min_file_size"))
    add_row(f2, dlg._lbl_delta_min_p2p, dlg.delta_min_file_size_p2p)
    vbox.addWidget(dlg._grp_advanced_delta)

    # Group 3: deletion protection
    dlg._grp_advanced_guard = _group_box("settings.group.deletion_protection")
    f3 = QFormLayout(dlg._grp_advanced_guard)
    add_row(f3, dlg._lbl_mass_delete_guard, dlg.mass_delete_guard)
    dlg._lbl_guard_threshold = QLabel(tr("settings.mass_delete_threshold"))
    add_row(f3, dlg._lbl_guard_threshold, dlg.mass_delete_threshold)
    dlg._lbl_guard_percent = QLabel(tr("settings.mass_delete_percent"))
    add_row(f3, dlg._lbl_guard_percent, dlg.mass_delete_percent)
    vbox.addWidget(dlg._grp_advanced_guard)

    # Group 4: network
    dlg._grp_advanced_network = _group_box("settings.group.network")
    f4 = QFormLayout(dlg._grp_advanced_network)
    dlg._lbl_bandwidth_upload = QLabel(tr("settings.bandwidth_upload"))
    add_row(f4, dlg._lbl_bandwidth_upload, dlg.bandwidth_upload)
    dlg._lbl_bandwidth_download = QLabel(tr("settings.bandwidth_download"))
    add_row(f4, dlg._lbl_bandwidth_download, dlg.bandwidth_download)
    vbox.addWidget(dlg._grp_advanced_network)

    # Group 5: logging
    dlg._grp_advanced_logging = _group_box("settings.group.logging")
    f5 = QFormLayout(dlg._grp_advanced_logging)
    add_row(f5, dlg._lbl_verbose, dlg.verbose)
    _add_path_row(f5, lbl_logfile, dlg.logfile, dlg.btn_browse_logfile)
    vbox.addWidget(dlg._grp_advanced_logging)

    # Group 6: maintenance. The reset actions (bring back the deletion-risk
    # notice, forget the folder's sync history) live together: neither is a
    # tuning knob, both are rare "undo/forget" operations. Each one is its own
    # sentence followed by its button, so no button is left unexplained.
    dlg._grp_advanced_maintenance = _group_box("settings.group.maintenance")
    f6 = QFormLayout(dlg._grp_advanced_maintenance)
    _spanning_row(f6, dlg._lbl_deletion_risk_reset)
    f6.addRow(_action_row(dlg.btn_deletion_risk_reset))
    _spanning_row(f6, dlg._lbl_reset_state)
    f6.addRow(_action_row(dlg.btn_reset_state))
    vbox.addWidget(dlg._grp_advanced_maintenance)

    vbox.addStretch()
