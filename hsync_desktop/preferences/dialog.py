# mypy: disable-error-code="attr-defined"
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""PreferencesDialog: the settings of the application as a whole.

Four pages chosen from a sidebar: **General** (this device's name, appearance,
window and startup, dismissed warnings), **Notifications**, **Network** (the
device's bandwidth caps) and **Advanced** (detailed logging). Nothing here belongs to a share, so
a share switch or a temporary share leaves every value as it is. Every change
is stored as it is made (``hsync_desktop/settings/instant_apply.py``).
"""

from __future__ import annotations

import sys
from functools import partial

from hsync_common.format import bps_to_mbps
from hsync_common.protocol.capabilities import supports_cli_option
from PySide6.QtCore import QSettings, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QKeySequence, QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop import autostart, updates
from hsync_desktop.app_settings import app_settings
from hsync_desktop.config import (
    BANDWIDTH_MAX_MBPS,
    DEFAULT_FONT_SCALE,
    DEFAULT_NOTIFICATIONS,
    DEFAULT_START_AT_LOGIN,
    DEFAULT_TOOLTIPS,
    DEFAULT_VERBOSE,
    FONT_SCALE_COMPACT,
    FONT_SCALE_STANDARD,
    NOTIFICATION_CATEGORIES,
)
from hsync_desktop.deletion_risk import forget_acknowledgement
from hsync_desktop.docs_links import PREFERENCES_GUIDES, open_docs_link
from hsync_desktop.engine import (
    find_hsync_binary,
    get_binary_capabilities_cached,
    rename_device,
)
from hsync_desktop.i18n import (
    AUTO_LANGUAGE,
    SUPPORTED_LANGUAGES,
    auto_entry_label,
    set_language,
    tr,
)
from hsync_desktop.icons import icon
from hsync_desktop.platform_ui import preferences_entry, system_theme_label_key
from hsync_desktop.settings.cli_args import (
    get_bandwidth_limits,
    is_log_panel_visible,
    save_bandwidth_limits,
    secure_config_file,
    set_log_panel_visible,
)
from hsync_desktop.settings.form_helpers import (
    _action_row,
    _double_spin_box,
    _maybe_tip,
    _set_field_tooltip,
    _toggle_field,
    apply_capability_gate,
    refresh_capability_tooltips,
)
from hsync_desktop.settings.instant_apply import EDITING, FieldSpec, SettingsApplier
from hsync_desktop.settings.tab_builders import (
    align_toggles_trailing,
    finalize_size,
    fit_current_tab,
)
from hsync_desktop.settings.tab_layout import (
    _NESTED_ROW_INDENT,
    _group_box,
    _scrollable_page,
    _spanning_row,
    _tab_help_row,
    apply_label_column,
)
from hsync_desktop.themes import THEME_DARK, THEME_LIGHT, THEME_SYSTEM
from hsync_desktop.widgets.config_window import ConfigurationWindow
from hsync_desktop.widgets.device_name import (
    DeviceNameEdit,
    is_acceptable_device_name,
)
from hsync_desktop.widgets.dialogs import confirm, show_warning
from hsync_desktop.widgets.forms import add_row
from hsync_desktop.widgets.labels import muted_label
from hsync_desktop.widgets.links import set_help_link_text
from hsync_desktop.widgets.sidebar_pages import SidebarPages
from hsync_desktop.widgets.text import escape_mnemonics
from hsync_desktop.widgets.toggle_switch import ToggleSwitch
from hsync_desktop.widgets.validation import InlineError
from hsync_desktop.widgets.wheel_guard import guard_wheel

GENERAL_PAGE = 0
NOTIFICATIONS_PAGE = 1
NETWORK_PAGE = 2
ADVANCED_PAGE = 3

# Page title keys and icons, in page order (``docs_links.PREFERENCES_GUIDES``
# follows the same order).
_PAGES = (
    ("settings.general", "preferences-system"),
    ("settings.group.notifications", "view-visible"),
    ("settings.group.network", "network-cloud"),
    ("settings.advanced", "preferences-other"),
)


class PreferencesDialog(ConfigurationWindow):
    """The application preferences, applied as they are edited."""

    #: Emitted after a change was stored, with its area (``appearance``,
    #: ``notifications``, ``network``, ``output`` or ``device``), so the main window
    #: re-applies what it owns. Consumer: ``StartMixin._open_preferences``.
    preferences_applied = Signal(str)
    #: Emitted after the client saved a new device name.
    device_renamed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, "preferences")
        self._entry = preferences_entry()
        # The OS entry the window opened with: an unchanged switch writes nothing.
        self._start_at_login_loaded = False
        # Set while a refused autostart write is being rolled back, so the
        # restore's own ``toggled`` does not re-run the commit.
        self._restoring_start_at_login = False
        self._language_loaded = AUTO_LANGUAGE
        self._unsupported_widgets: set[QWidget] = set()
        if sys.platform == "darwin":
            # macOS settings windows dim minimize and zoom.
            self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, False)
            self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, False)
        self._build()
        # Scrolling a page must never change the combo or spin box it passes over.
        guard_wheel(self)
        self._load()
        self._apply_capabilities()
        self._applier = SettingsApplier(self._build_apply_table(), self)
        self._applier.applied.connect(self._on_applied)
        # Prompts bound to a signal are connected after the load, so restoring
        # the saved state never asks anything.
        self.verbose.toggled.connect(self._on_verbose_toggled)
        self._applier.mark_applied()
        self.device_name.loaded.connect(self._on_device_name_loaded)
        self.device_name.request_current()
        self._apply_translations()
        finalize_size(self)
        self.restore_state()
        self.open_windows.add(self)

    # ── build ───────────────────────────────────────────────────────────────
    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._tabs = SidebarPages(self)
        layout.addWidget(self._tabs)
        self._help_links: list[QLabel] = []
        pages = [QWidget() for _ in _PAGES]
        for page, (_key, icon_name) in zip(pages, _PAGES, strict=True):
            self._tabs.add_page(page, icon=icon(icon_name))
        self._build_general(pages[GENERAL_PAGE])
        self._build_notifications(pages[NOTIFICATIONS_PAGE])
        self._build_network(pages[NETWORK_PAGE])
        self._build_advanced(pages[ADVANCED_PAGE])
        align_toggles_trailing(self)
        apply_label_column(self)
        self._tabs.currentChanged.connect(self._on_page_changed)
        help_action = QAction(self)
        help_action.setShortcut(QKeySequence.StandardKey.HelpContents)
        help_action.triggered.connect(self._open_page_guide)
        self.addAction(help_action)

    def _page(self, page: QWidget, index: int) -> QVBoxLayout:
        _outer, vbox = _scrollable_page(page)
        link = _tab_help_row(vbox, "help.preferences", PREFERENCES_GUIDES[index])
        self._help_links.append(link)
        return vbox

    def _build_general(self, page: QWidget) -> None:
        vbox = self._page(page, GENERAL_PAGE)

        self.device_name = DeviceNameEdit(self)
        self.device_name.setObjectName("deviceName")
        # Editable once the client told which name is in use.
        self.device_name.setEnabled(False)
        self._device_name_unavailable = False
        self._lbl_device_name = QLabel(self)
        self._err_device_name = InlineError(self)
        self._grp_device = _group_box("settings.group.device")
        f0 = QFormLayout(self._grp_device)
        add_row(f0, self._lbl_device_name, self.device_name)
        _spanning_row(f0, self._err_device_name)
        vbox.addWidget(self._grp_device)

        self.lang_combo = QComboBox(self)
        self.lang_combo.setObjectName("langCombo")
        self.lang_combo.addItem(auto_entry_label(), AUTO_LANGUAGE)
        # The other entries are the language endonyms, never translated.
        for code, name in SUPPORTED_LANGUAGES.items():
            self.lang_combo.addItem(name, code)
        self._lbl_language = QLabel(self)
        self.theme_combo = QComboBox(self)
        self.theme_combo.setObjectName("themeCombo")
        for value in (THEME_LIGHT, THEME_DARK, THEME_SYSTEM):
            self.theme_combo.addItem("", value)
        self._lbl_theme = QLabel(self)
        self.font_scale_combo = QComboBox(self)
        self.font_scale_combo.setObjectName("fontScaleCombo")
        self.font_scale_combo.addItem("", FONT_SCALE_STANDARD)
        self.font_scale_combo.addItem("", FONT_SCALE_COMPACT)
        self._lbl_font_scale = QLabel(self)
        self._grp_appearance = _group_box("settings.group.appearance")
        f1 = QFormLayout(self._grp_appearance)
        add_row(f1, self._lbl_language, self.lang_combo)
        add_row(f1, self._lbl_theme, self.theme_combo)
        add_row(f1, self._lbl_font_scale, self.font_scale_combo)
        vbox.addWidget(self._grp_appearance)

        self.tooltips_enabled, self._lbl_tooltips = _toggle_field(self, "tooltipsEnabled")
        self.show_log_panel, self._lbl_show_log_panel = _toggle_field(self, "showLogPanel")
        self.start_at_login, self._lbl_start_at_login = _toggle_field(self, "startAtLogin")
        # "Check for updates at startup" (ADR-0048): the same preference the
        # Help dialog exposes; its state lives in ``updates``.
        self.update_check, self._lbl_update_check = _toggle_field(self, "updateCheck")
        self._grp_window = _group_box("settings.group.window")
        f2 = QFormLayout(self._grp_window)
        add_row(f2, self._lbl_tooltips, self.tooltips_enabled)
        add_row(f2, self._lbl_show_log_panel, self.show_log_panel)
        add_row(f2, self._lbl_start_at_login, self.start_at_login)
        add_row(f2, self._lbl_update_check, self.update_check)
        vbox.addWidget(self._grp_window)

        # "Don't show again" choices are app-wide: the deletion-risk notice keeps
        # one folder's digest, so its reset lives here, not with a share.
        self._lbl_reset_warnings = muted_label()
        self.btn_reset_warnings = QPushButton(self)
        self.btn_reset_warnings.setObjectName("btnResetWarnings")
        self.btn_reset_warnings.clicked.connect(self._on_reset_warnings)
        self._grp_warnings = _group_box("settings.group.warnings")
        f3 = QFormLayout(self._grp_warnings)
        _spanning_row(f3, self._lbl_reset_warnings)
        f3.addRow(_action_row(self.btn_reset_warnings))
        vbox.addWidget(self._grp_warnings)
        vbox.addStretch()

    def _build_notifications(self, page: QWidget) -> None:
        vbox = self._page(page, NOTIFICATIONS_PAGE)
        self.notifications_enabled, self._lbl_notifications = _toggle_field(
            self, "notificationsEnabled"
        )
        self._lbl_notifications_categories = muted_label()
        self.notification_toggles: dict[str, tuple[ToggleSwitch, QLabel]] = {}
        for category in NOTIFICATION_CATEGORIES:
            toggle = ToggleSwitch(self)
            toggle.setObjectName(
                f"notification{category.replace('_', ' ').title().replace(' ', '')}"
            )
            self.notification_toggles[category] = (toggle, QLabel(self))
        self.notifications_enabled.toggled.connect(self._set_notification_categories_enabled)
        self._grp_notifications = _group_box("settings.group.notifications")
        form = QFormLayout(self._grp_notifications)
        add_row(form, self._lbl_notifications, self.notifications_enabled)
        form.addRow(self._lbl_notifications_categories)
        for toggle, label in self.notification_toggles.values():
            # Indented under the master switch, which gates them.
            label.setContentsMargins(_NESTED_ROW_INDENT, 0, 0, 0)
            add_row(form, label, toggle)
        vbox.addWidget(self._grp_notifications)
        vbox.addStretch()

    def _build_network(self, page: QWidget) -> None:
        vbox = self._page(page, NETWORK_PAGE)
        unlimited = tr("settings.unlimited")
        self.bandwidth_upload = _double_spin_box(
            self,
            "bandwidthUpload",
            BANDWIDTH_MAX_MBPS,
            decimals=2,
            suffix=" MB/s",
            special_text=unlimited,
        )
        self.bandwidth_download = _double_spin_box(
            self,
            "bandwidthDownload",
            BANDWIDTH_MAX_MBPS,
            decimals=2,
            suffix=" MB/s",
            special_text=unlimited,
        )
        self._lbl_bandwidth_upload = QLabel(self)
        self._lbl_bandwidth_download = QLabel(self)
        self._grp_bandwidth = _group_box("settings.group.bandwidth")
        form = QFormLayout(self._grp_bandwidth)
        add_row(form, self._lbl_bandwidth_upload, self.bandwidth_upload)
        add_row(form, self._lbl_bandwidth_download, self.bandwidth_download)
        vbox.addWidget(self._grp_bandwidth)
        vbox.addStretch()

    def _build_advanced(self, page: QWidget) -> None:
        vbox = self._page(page, ADVANCED_PAGE)
        self.verbose, self._lbl_verbose = _toggle_field(self, "verbose")
        self._grp_logging = _group_box("settings.group.logging")
        form = QFormLayout(self._grp_logging)
        add_row(form, self._lbl_verbose, self.verbose)
        vbox.addWidget(self._grp_logging)
        vbox.addStretch()

    # ── translations, tooltips ──────────────────────────────────────────────
    def _page_title(self, index: int) -> str:
        return tr(_PAGES[index][0])

    def _refresh_window_title(self) -> None:
        """The platform's name for the window; on macOS the visible page's."""
        key = self._entry.title_key
        self.setWindowTitle(tr(key) if key else self._page_title(self._tabs.currentIndex()))

    def _apply_translations(self) -> None:
        self._refresh_window_title()
        for index in range(len(_PAGES)):
            self._tabs.setTabText(index, escape_mnemonics(self._page_title(index)))
        self._lbl_device_name.setText(tr("settings.device_name"))
        self._lbl_language.setText(tr("settings.language"))
        self._lbl_theme.setText(tr("settings.theme"))
        for index, key in enumerate(
            ("settings.theme_light", "settings.theme_dark", system_theme_label_key())
        ):
            self.theme_combo.setItemText(index, tr(key))
        self._lbl_font_scale.setText(tr("settings.font_size"))
        self.font_scale_combo.setItemText(0, tr("settings.font_size_standard"))
        self.font_scale_combo.setItemText(1, tr("settings.font_size_compact"))
        self.lang_combo.setItemText(0, auto_entry_label())
        for group, key in (
            (self._grp_device, "settings.group.device"),
            (self._grp_appearance, "settings.group.appearance"),
            (self._grp_window, "settings.group.window"),
            (self._grp_warnings, "settings.group.warnings"),
            (self._grp_notifications, "settings.group.notifications"),
            (self._grp_bandwidth, "settings.group.bandwidth"),
            (self._grp_logging, "settings.group.logging"),
        ):
            group.setTitle(escape_mnemonics(tr(key)))
        self._lbl_tooltips.setText(tr("settings.tooltips"))
        self._lbl_show_log_panel.setText(tr("settings.show_log_panel"))
        self._lbl_start_at_login.setText(tr("settings.start_at_login"))
        self._lbl_update_check.setText(tr("updates.check_at_startup"))
        self._lbl_reset_warnings.setText(tr("settings.reset_warnings_hint"))
        self.btn_reset_warnings.setText(escape_mnemonics(tr("settings.reset_warnings")))
        self._lbl_notifications.setText(tr("settings.notifications"))
        self._lbl_notifications_categories.setText(tr("settings.notifications_categories"))
        for category, (_toggle, label) in self.notification_toggles.items():
            label.setText(tr(f"settings.notifications_{category}"))
        self._lbl_bandwidth_upload.setText(tr("settings.bandwidth_upload"))
        self._lbl_bandwidth_download.setText(tr("settings.bandwidth_download"))
        self.bandwidth_upload.setSpecialValueText(tr("settings.unlimited"))
        self.bandwidth_download.setSpecialValueText(tr("settings.unlimited"))
        self._lbl_verbose.setText(tr("settings.verbose"))
        for link in self._help_links:
            set_help_link_text(link, "help.preferences")
        self._apply_tooltips()
        QTimer.singleShot(0, self._fit_current_page)

    def _tips_enabled(self) -> bool:
        return self.tooltips_enabled.isChecked()

    def _apply_tooltips(self) -> None:
        tips = self._tips_enabled()
        rows: tuple[tuple[QWidget, str], ...] = (
            (self.device_name, "tip.device_name"),
            (self.lang_combo, "tip.language"),
            (self.theme_combo, "tip.theme"),
            (self.font_scale_combo, "tip.font_size"),
            (self.tooltips_enabled, "tip.tooltips"),
            (self.show_log_panel, "tip.show_log_panel"),
            (self.start_at_login, "tip.start_at_login"),
            (self.update_check, "tip.check_updates"),
            (self.btn_reset_warnings, "tip.reset_warnings"),
            (self.notifications_enabled, "tip.notifications"),
            (self._lbl_notifications_categories, "tip.notifications_categories"),
            (self.bandwidth_upload, "tip.bandwidth_upload"),
            (self.bandwidth_download, "tip.bandwidth_download"),
            (self.verbose, "tip.verbose"),
        )
        for widget, key in rows:
            _maybe_tip(widget, key, tips)
        if not autostart.is_supported():
            _set_field_tooltip(self.start_at_login, tr("tip.start_at_login_unsupported"))
        if self._device_name_unavailable:
            _set_field_tooltip(self.device_name, tr("trusted_keys.failed"))
        refresh_capability_tooltips(self._unsupported_widgets)

    # ── navigation ──────────────────────────────────────────────────────────
    def current_page(self) -> int:
        return self._tabs.currentIndex()

    def restore_page(self, page: int) -> None:
        if 0 <= page < self._tabs.count():
            self._tabs.setCurrentIndex(page)

    def set_current_page(self, page: int) -> None:
        """Bring *page* to the front."""
        self.restore_page(page)

    @Slot(int)
    def _on_page_changed(self, _index: int) -> None:
        self._refresh_window_title()
        self._fit_current_page()

    def _fit_current_page(self) -> None:
        fit_current_tab(self)

    def _open_page_guide(self) -> None:
        index = self._tabs.currentIndex()
        if 0 <= index < len(PREFERENCES_GUIDES):
            open_docs_link(PREFERENCES_GUIDES[index])

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_current_page)

    # ── load ────────────────────────────────────────────────────────────────
    def _load(self) -> None:
        s = app_settings()
        theme_index = self.theme_combo.findData(str(s.value("appearance/theme", THEME_SYSTEM, str)))
        self.theme_combo.setCurrentIndex(max(theme_index, 0))
        font_index = self.font_scale_combo.findData(
            str(s.value("appearance/font_scale", DEFAULT_FONT_SCALE, str))
        )
        self.font_scale_combo.setCurrentIndex(max(font_index, 0))
        self._language_loaded = str(s.value("appearance/language", AUTO_LANGUAGE, str))
        self.lang_combo.setCurrentIndex(max(self.lang_combo.findData(self._language_loaded), 0))
        self.tooltips_enabled.setChecked(
            bool(s.value("appearance/tooltips", DEFAULT_TOOLTIPS, bool))
        )
        self.show_log_panel.setChecked(is_log_panel_visible())
        # On a supported platform the autostart entry is the source of truth
        # (the setting only mirrors it); elsewhere the switch is disabled.
        if autostart.is_supported():
            self.start_at_login.setChecked(autostart.is_enabled())
        else:
            self.start_at_login.setChecked(
                bool(s.value("appearance/start_at_login", DEFAULT_START_AT_LOGIN, bool))
            )
            self.start_at_login.setEnabled(False)
            self._lbl_start_at_login.setEnabled(False)
        self._start_at_login_loaded = self.start_at_login.isChecked()
        self.update_check.setChecked(updates.is_enabled())

        self.notifications_enabled.setChecked(
            bool(s.value("appearance/notifications", DEFAULT_NOTIFICATIONS, bool))
        )
        for category, (toggle, _label) in self.notification_toggles.items():
            toggle.setChecked(bool(s.value(f"appearance/notifications/{category}", True, bool)))
        self._set_notification_categories_enabled(self.notifications_enabled.isChecked())

        upload_bps, download_bps = get_bandwidth_limits()
        self.bandwidth_upload.setValue(bps_to_mbps(upload_bps))
        self.bandwidth_download.setValue(bps_to_mbps(download_bps))

        self.verbose.setChecked(bool(s.value("output/verbose", DEFAULT_VERBOSE, bool)))

    def _apply_capabilities(self) -> None:
        """Disable a cap the binary cannot honour (union of the subcommands)."""
        doc = get_binary_capabilities_cached()
        if doc is None:
            return
        for flag, widget, label in (
            ("--limit-upload", self.bandwidth_upload, self._lbl_bandwidth_upload),
            ("--limit-download", self.bandwidth_download, self._lbl_bandwidth_download),
        ):
            if supports_cli_option(doc, flag, subcommand=None):
                continue
            apply_capability_gate(widget, label, self._unsupported_widgets)

    # ── gating, prompts, actions ────────────────────────────────────────────
    def _set_notification_categories_enabled(self, enabled: bool) -> None:
        """Gate the per-event rows on the master switch."""
        self._lbl_notifications_categories.setEnabled(enabled)
        for toggle, label in self.notification_toggles.values():
            label.setEnabled(enabled)
            toggle.setEnabled(enabled)

    def _on_verbose_toggled(self, checked: bool) -> None:
        """Offer to show the log panel when detailed output would go nowhere.

        Detailed output has nowhere to go while the log panel is hidden and the
        active share writes no log file. File-only logging is legitimate, so the
        option is never blocked; the panel is only offered.
        """
        if not checked or self.show_log_panel.isChecked():
            return
        logfile = str(app_settings().value("output/logfile", "", str))
        if logfile.strip():
            return
        if confirm(
            self,
            title=tr("warn.verbose_no_log_title"),
            text=tr("warn.verbose_no_log_msg"),
            icon_name=QMessageBox.Icon.Question,
            default_yes=True,
        ):
            self.show_log_panel.setChecked(True)

    def _on_reset_warnings(self) -> None:
        """Bring back the warnings silenced with "don't show again".

        Showing a warning again cannot destroy anything, so nothing is
        confirmed first.
        """
        settings = app_settings()
        forget_acknowledgement(settings)
        settings.sync()
        QMessageBox.information(
            self, tr("settings.reset_warnings"), tr("notif.reset_warnings_done")
        )

    # ── device name ─────────────────────────────────────────────────────────
    @Slot(bool)
    def _on_device_name_loaded(self, ok: bool) -> None:
        """Open the field for editing, or say why the name cannot be changed."""
        self.device_name.setEnabled(ok)
        self._device_name_unavailable = not ok
        self._applier.mark_applied()
        self._apply_tooltips()

    def _validate_device_name(self) -> str | None:
        text = self.device_name.text()
        # An emptied field goes back to the name in use.
        if not text.strip() or is_acceptable_device_name(text):
            return None
        return tr("wizard.error.device_name_invalid")

    def _commit_device_name(self) -> None:
        """Save the name through the client, which owns it."""
        name = self.device_name.edited_name()
        # Restored first: a warning box takes the focus, and the field would
        # commit the refused name again.
        self.device_name.set_edited_name(None)
        if name is None or name == self.device_name.current_name:
            return
        binary = find_hsync_binary()
        if not binary or not rename_device(binary, name):
            show_warning(self, title=self.windowTitle(), text=tr("warn.device_name_failed"))
            return
        self.device_name.set_current_name(name)
        self.device_renamed.emit()

    # ── persistence ─────────────────────────────────────────────────────────
    def _persist(self, area: str) -> None:
        """Write one area's keys to the application settings."""
        s = app_settings()
        {
            "appearance": self._persist_appearance,
            "notifications": self._persist_notifications,
            "network": self._persist_network,
            "output": self._persist_output,
        }[area](s)
        s.sync()
        secure_config_file()

    def _persist_appearance(self, s: QSettings) -> None:
        s.setValue("appearance/theme", self.theme_combo.currentData() or THEME_SYSTEM)
        s.setValue("appearance/font_scale", self.font_scale_combo.currentData())
        lang_code = self.lang_combo.currentData()
        # ``set_language`` is the only writer of ``appearance/language``; only a
        # language change calls it, so another commit never re-detects the
        # system locale (and retranslates every window) for nothing.
        if lang_code and lang_code != self._language_loaded:
            set_language(lang_code)
            self._language_loaded = str(lang_code)
        s.setValue("appearance/tooltips", self.tooltips_enabled.isChecked())
        s.setValue("appearance/start_at_login", self.start_at_login.isChecked())

    def _persist_notifications(self, s: QSettings) -> None:
        s.setValue("appearance/notifications", self.notifications_enabled.isChecked())
        for category, (toggle, _label) in self.notification_toggles.items():
            s.setValue(f"appearance/notifications/{category}", toggle.isChecked())

    def _persist_network(self, _s: QSettings) -> None:
        save_bandwidth_limits(
            self.bandwidth_upload.value() or None,
            self.bandwidth_download.value() or None,
        )

    def _persist_output(self, s: QSettings) -> None:
        s.setValue("output/verbose", self.verbose.isChecked())

    def _commit_start_at_login(self) -> None:
        """Register/unregister the OS login item to match the switch.

        The OS is the source of truth: a refused write puts the switch back to
        the real state and nothing is stored. Restoring the switch emits
        ``toggled`` again (``ToggleSwitch`` paints from that signal, so it
        cannot be swallowed), and the re-entrant commit is ignored.
        """
        if self._restoring_start_at_login:
            return
        if autostart.is_supported() and (
            self.start_at_login.isChecked() != self._start_at_login_loaded
        ):
            try:
                autostart.set_enabled(self.start_at_login.isChecked())
                self._start_at_login_loaded = self.start_at_login.isChecked()
            except OSError as exc:
                show_warning(
                    self,
                    title=self.windowTitle(),
                    text=tr("warn.start_at_login_failed").format(error=exc),
                )
                self._restoring_start_at_login = True
                try:
                    self.start_at_login.setChecked(autostart.is_enabled())
                finally:
                    self._restoring_start_at_login = False
                return
        self._persist("appearance")

    def _build_apply_table(self) -> list[FieldSpec]:
        # Plain switches and combos commit on their own signal, so one spec
        # per area carries every control that persists through the same writer.
        return [
            FieldSpec(
                (self.device_name,),
                "device",
                self._commit_device_name,
                validate=self._validate_device_name,
                error_label=self._err_device_name,
                mode=EDITING,
                current=self.device_name.text,
            ),
            FieldSpec(
                (
                    self.lang_combo,
                    self.theme_combo,
                    self.font_scale_combo,
                    self.tooltips_enabled,
                ),
                "appearance",
                partial(self._persist, "appearance"),
            ),
            # The main window writes these two as well while this window is open
            # (closing the log panel, the update dialog), so each is stored only
            # by its own switch: another commit must not put back an old value.
            FieldSpec(
                (self.show_log_panel,),
                "appearance",
                lambda: set_log_panel_visible(self.show_log_panel.isChecked()),
            ),
            FieldSpec(
                (self.update_check,),
                "appearance",
                lambda: updates.set_enabled(self.update_check.isChecked()),
            ),
            # The OS login item is written first, so a refused write never
            # reaches the preferences.
            FieldSpec((self.start_at_login,), "appearance", self._commit_start_at_login),
            FieldSpec(
                (
                    self.notifications_enabled,
                    *(toggle for toggle, _label in self.notification_toggles.values()),
                ),
                "notifications",
                partial(self._persist, "notifications"),
            ),
            FieldSpec(
                (self.bandwidth_upload, self.bandwidth_download),
                "network",
                partial(self._persist, "network"),
            ),
            FieldSpec((self.verbose,), "output", partial(self._persist, "output")),
        ]

    @Slot(str)
    def _on_applied(self, area: str) -> None:
        if area == "appearance":
            self._apply_tooltips()
            # Theme, language and font size can resize the text.
            QTimer.singleShot(0, self._fit_current_page)
        self.preferences_applied.emit(area)

    def reload_bandwidth(self) -> None:
        """Show the caps stored by another writer (the status-bar dialog)."""
        self._applier.flush()
        upload_bps, download_bps = get_bandwidth_limits()
        for spin, value in (
            (self.bandwidth_upload, upload_bps),
            (self.bandwidth_download, download_bps),
        ):
            blocked = spin.blockSignals(True)
            spin.setValue(bps_to_mbps(value))
            spin.blockSignals(blocked)
        self._applier.mark_applied()

    def reload_window_options(self) -> None:
        """Show the log-panel and update-check choices the main window stored."""
        self.show_log_panel.setChecked(is_log_panel_visible())
        self.update_check.setChecked(updates.is_enabled())

    def commit_pending(self) -> None:
        self._applier.flush()
