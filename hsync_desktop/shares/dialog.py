# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""SharesDialog: the share list and the selected share's pages.

A modeless master-detail window: the list on the left (New, Duplicate, Rename,
Delete), and the selected share's Sync, Connection and Advanced pages on the
right, in a ``ShareEditor`` built for that share (``ShareTarget.for_share``).
Any share can be edited, active or not; the active one is switched from the
header menu only. Every mutation of the share book is delegated to the main
window (``SharesMixin``), which owns the store, the engine and the switch flow.
"""

from __future__ import annotations

import weakref
from typing import Any

from PySide6.QtCore import QSettings, QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.config import SETTINGS_APP, SETTINGS_ORG
from hsync_desktop.docs_links import SETTINGS_TAB_GUIDES, SHARES
from hsync_desktop.i18n import register_language_callback, tr
from hsync_desktop.icons import icon
from hsync_desktop.settings.share_editor import ShareEditor
from hsync_desktop.settings.tab_builders import _available_screen_size
from hsync_desktop.shares.keys import direct_mode
from hsync_desktop.shares.target import ShareTarget
from hsync_desktop.widgets.config_window import ConfigurationWindow
from hsync_desktop.widgets.dialogs import build_destructive_confirm_box
from hsync_desktop.widgets.links import help_link, set_help_link_text, set_help_link_url
from hsync_desktop.widgets.name_dialog import ask_name
from hsync_desktop.widgets.toggle_switch import ToggleSwitch

_SHARE_ID_ROLE = Qt.ItemDataRole.UserRole
# First-open size: room for the list, the editor column and, without scrolling,
# the Sync page without its advanced rows, the Deleted files page or the Advanced
# page; taller pages scroll. Capped to a share of a small screen.
_DEFAULT_SIZE = (900, 720)
_DEFAULT_SCREEN_FRACTION = 0.85
# Gap above the footer ("Show advanced options" and the help link), on top of
# the layout spacing.
_FOOTER_TOP_SPACING = 12

_OPEN_WINDOWS: weakref.WeakSet[SharesDialog] = weakref.WeakSet()


def _retranslate_open_windows() -> None:
    """Retranslate every open Shares window (a language-change callback)."""
    for window in list(_OPEN_WINDOWS):
        try:
            window._apply_translations()
        except RuntimeError:
            continue


class SharesDialog(ConfigurationWindow):
    """Every saved share, and the pages of the one selected."""

    #: A change stored on the *active* share, with its area: the main window
    #: re-applies what the active share drives. Consumer:
    #: ``SharesMixin._open_shares``.
    settings_applied = Signal(str)

    def __init__(self, host: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent, "shares")
        self._host = host
        self._editor: ShareEditor | None = None
        # The tab the next editor opens on (the last one shown, or a request).
        self._tab = 0
        # (button, label) of the action whose server check is running, if any.
        self._busy_source: tuple[QPushButton, str] | None = None
        # Set once the window has closed: a server check still running answers
        # into ``_after_creation`` after the widgets are gone.
        self._finished = False
        self._build()
        self._apply_translations()
        self.resize(self._default_size())
        self.restore_state()
        self._refresh()
        host._engine.running_changed.connect(self._refresh_header)
        _OPEN_WINDOWS.add(self)
        register_language_callback(_retranslate_open_windows)

    def _default_size(self) -> QSize:
        """The first-open size: a desktop-sized window, its tabs scrolling.

        The editor widens the window to its column but never grows its height,
        so this height is what a first open shows; the saved geometry wins on
        later opens.
        """
        width, height = _DEFAULT_SIZE
        available = _available_screen_size(self)
        if available is not None:
            width = min(width, int(available.width() * _DEFAULT_SCREEN_FRACTION))
            height = min(height, int(available.height() * _DEFAULT_SCREEN_FRACTION))
        return QSize(width, height)

    # ── build ───────────────────────────────────────────────────────────────
    def _build(self) -> None:
        layout = QVBoxLayout(self)
        body = QHBoxLayout()
        layout.addLayout(body, 1)

        left = QVBoxLayout()
        self._list = QListWidget(self)
        self._list.setObjectName("shareList")
        self._list.currentItemChanged.connect(self._on_current_changed)
        left.addWidget(self._list, 1)
        # New, Duplicate and Rename open a prompt, so their labels end in "…";
        # Delete asks only for a confirmation and carries none.
        self._btn_new = QPushButton(icon("list-add"), "", self)
        self._btn_duplicate = QPushButton(icon("edit-copy"), "", self)
        self._btn_rename = QPushButton(icon("edit-rename"), "", self)
        self._btn_delete = QPushButton(icon("edit-delete"), "", self)
        buttons = QGridLayout()
        buttons.addWidget(self._btn_new, 0, 0)
        buttons.addWidget(self._btn_duplicate, 0, 1)
        buttons.addWidget(self._btn_rename, 1, 0)
        buttons.addWidget(self._btn_delete, 1, 1)
        left.addLayout(buttons)
        body.addLayout(left, 0)

        self._detail = QVBoxLayout()
        self._header = QLabel(self)
        self._header.setObjectName("shareHeader")
        header_font = self._header.font()
        header_font.setBold(True)
        self._header.setFont(header_font)
        self._detail.addWidget(self._header)
        self._empty = self._build_empty_state()
        self._detail.addWidget(self._empty, 1)
        body.addLayout(self._detail, 1)

        # The footer holds window-wide controls, not a field of the tab above:
        # extra room sets it apart from the editor's last row.
        layout.addSpacing(_FOOTER_TOP_SPACING)
        footer = QHBoxLayout()
        self.show_advanced = ToggleSwitch(self)
        self.show_advanced.setObjectName("showAdvanced")
        self.show_advanced.setChecked(
            bool(QSettings(SETTINGS_ORG, SETTINGS_APP).value("ui/show_advanced", False, bool))
        )
        self.show_advanced.toggled.connect(self._on_show_advanced)
        self._lbl_show_advanced = QLabel(self)
        self._lbl_show_advanced.setBuddy(self.show_advanced)
        footer.addWidget(self.show_advanced)
        footer.addWidget(self._lbl_show_advanced)
        footer.addStretch(1)
        self._help_link = help_link("help.open_guide", SHARES, icon="help-about")
        footer.addWidget(self._help_link)
        layout.addLayout(footer)

        self._btn_new.clicked.connect(self._on_new)
        self._btn_duplicate.clicked.connect(self._on_duplicate)
        self._btn_rename.clicked.connect(self._on_rename)
        self._btn_delete.clicked.connect(self._on_delete)

    def _build_empty_state(self) -> QWidget:
        """What the detail shows with no share: the two ways to make one."""
        frame = QFrame(self)
        frame.setObjectName("sharesEmpty")
        box = QVBoxLayout(frame)
        box.addStretch(1)
        self._empty_text = QLabel(frame)
        self._empty_text.setWordWrap(True)
        self._empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self._empty_text)
        row = QHBoxLayout()
        row.addStretch(1)
        self._btn_wizard = QPushButton(icon("go-next"), "", frame)
        self._btn_empty_new = QPushButton(icon("list-add"), "", frame)
        row.addWidget(self._btn_wizard)
        row.addWidget(self._btn_empty_new)
        row.addStretch(1)
        box.addLayout(row)
        box.addStretch(2)
        self._btn_wizard.clicked.connect(self._on_run_wizard)
        self._btn_empty_new.clicked.connect(self._on_new)
        return frame

    def _apply_translations(self) -> None:
        self.setWindowTitle(tr("shares.manage.title"))
        self._btn_new.setText(tr("shares.action.new"))
        self._btn_duplicate.setText(tr("shares.action.duplicate"))
        self._btn_rename.setText(tr("shares.action.rename"))
        self._btn_delete.setText(tr("shares.manage.delete"))
        self._lbl_show_advanced.setText(tr("settings.show_advanced"))
        self._empty_text.setText(tr("shares.empty"))
        self._btn_wizard.setText(tr("shares.empty.wizard"))
        self._btn_empty_new.setText(tr("shares.menu.new"))
        set_help_link_text(self._help_link, "help.open_guide")
        self._refresh_rows()
        self._refresh_header()

    # ── list ────────────────────────────────────────────────────────────────
    def _refresh(self, select_id: str = "") -> None:
        """Rebuild the list and make *select_id* (default: the active share) current.

        ``setSelected`` alone leaves ``currentItem`` unset, and Qt then makes the
        first row current as soon as the list takes focus: the highlight says one
        share while every action reads another. ``setCurrentItem`` sets both.
        """
        store = self._host._share_store
        target = select_id or self._current_id() or store.active_id()
        blocked = self._list.blockSignals(True)
        self._list.clear()
        current: QListWidgetItem | None = None
        for share in store.shares_sorted():
            item = QListWidgetItem(self._list)
            item.setData(_SHARE_ID_ROLE, share.id)
            if share.id == target:
                current = item
        if current is None and self._list.count():
            current = self._list.item(0)
        if current is not None:
            self._list.setCurrentItem(current)
        self._list.blockSignals(blocked)
        self._refresh_rows()
        self._show_editor_for(self._current_id())

    def _refresh_rows(self) -> None:
        """Label, mode icon, active mark and tooltip of every row."""
        store = self._host._share_store
        active = store.active_id()
        for row in range(self._list.count()):
            item = self._list.item(row)
            share = store.get(str(item.data(_SHARE_ID_ROLE)))
            if share is None:
                continue
            name = share.name or tr("shares.untitled")
            item.setText(f"✓ {name}" if share.id == active else name)
            item.setIcon(icon("network-p2p" if direct_mode(share.values) else "network-cloud"))
            item.setToolTip(self._host._share_tooltip(share))

    def _current_item(self) -> QListWidgetItem | None:
        """The row the user sees selected, falling back to the current one."""
        selected = self._list.selectedItems()
        return selected[0] if selected else self._list.currentItem()

    def _current_id(self) -> str:
        item = self._current_item()
        return str(item.data(_SHARE_ID_ROLE)) if item is not None else ""

    def _current_name(self) -> str:
        share = self._host._share_store.get(self._current_id())
        return (share.name or tr("shares.untitled")) if share is not None else ""

    def _neighbour_id(self, share_id: str) -> str:
        """The row that takes *share_id*'s place once it is deleted."""
        ids = [str(self._list.item(row).data(_SHARE_ID_ROLE)) for row in range(self._list.count())]
        if share_id not in ids:
            return ""
        index = ids.index(share_id)
        if index + 1 < len(ids):
            return ids[index + 1]
        return ids[index - 1] if index > 0 else ""

    def _update_buttons(self) -> None:
        has_selection = self._current_item() is not None
        self._btn_duplicate.setEnabled(has_selection)
        self._btn_rename.setEnabled(has_selection)
        # The store refuses to delete the last share.
        self._btn_delete.setEnabled(has_selection and self._list.count() > 1)

    @Slot(object, object)
    def _on_current_changed(self, *_args: object) -> None:
        self._show_editor_for(self._current_id())

    def select_share(self, share_id: str) -> None:
        """Make *share_id* the selected row (its pages follow)."""
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item.data(_SHARE_ID_ROLE) == share_id:
                self._list.setCurrentItem(item)
                return

    # ── detail ──────────────────────────────────────────────────────────────
    @property
    def editor(self) -> ShareEditor | None:
        """The editor of the selected share, if any."""
        return self._editor

    def _show_editor_for(self, share_id: str) -> None:
        """Show *share_id*'s pages, building a fresh editor when it changed."""
        editor = self._editor
        store = self._host._share_store
        active = store.active_id()
        if (
            editor is not None
            and editor.target.share_id == share_id
            and editor.target.is_active == (share_id == active)
        ):
            self._refresh_header()
            self._update_buttons()
            return
        self._drop_editor()
        if share_id and store.get(share_id) is not None:
            self._editor = self._build_editor(ShareTarget.for_share(store, share_id))
            self._detail.addWidget(self._editor, 1)
            self._empty.hide()
        else:
            self._empty.setVisible(self._list.count() == 0)
        self._refresh_header()
        self._update_buttons()
        self._refresh_help_link()

    def _build_editor(self, target: ShareTarget) -> ShareEditor:
        host = self._host
        editor = ShareEditor(
            self,
            target=target,
            folder_in_use=host._folder_is_taken,
            p2p_bucket_in_use=host._p2p_bucket_is_taken,
            engine_running=lambda: host._engine.is_running,
            running_changed=host._engine.running_changed,
            applied_ntp_hosts=lambda: host._engine.ntp_hosts_applied,
        )
        editor.set_current_tab(self._tab)
        editor.settings_applied.connect(self._on_editor_applied)
        editor.share_changed.connect(self._on_share_changed)
        editor.reset_requested.connect(host._reset_sync_state)
        editor._tabs.currentChanged.connect(self._on_tab_changed)
        return editor

    def _drop_editor(self) -> None:
        editor = self._editor
        if editor is None:
            return
        # The close-time flush reports its areas while the editor is still the
        # current one, so a change on the active share reaches the main window.
        editor.close_editor()
        self._editor = None
        self._detail.removeWidget(editor)
        editor.hide()
        editor.deleteLater()

    def commit_editor(self) -> None:
        """Store the editor's pending values before the projection changes.

        The editor stops taking part (``ShareEditor.close_editor``):
        ``rebuild_editor`` replaces it once the change is done.
        """
        if self._editor is not None:
            self._editor.close_editor()

    def rebuild_editor(self) -> None:
        """Reload the list and the selected share's pages from the store."""
        self._drop_editor()
        self._refresh()

    @Slot(str)
    def _on_editor_applied(self, area: str) -> None:
        editor = self._editor
        if editor is not None and editor.target.is_active:
            self.settings_applied.emit(area)

    @Slot(str)
    def _on_share_changed(self, _share_id: str) -> None:
        self._refresh_rows()
        self._refresh_header()

    @Slot(int)
    def _on_tab_changed(self, index: int) -> None:
        self._tab = index
        self._refresh_help_link()

    def set_current_tab(self, index: int) -> None:
        """Bring the editor's tab *index* to the front."""
        self._tab = index
        if self._editor is not None:
            self._editor.set_current_tab(index)

    def _refresh_help_link(self) -> None:
        """Point the help link at the guide of the tab in front."""
        url = SHARES
        if self._editor is not None:
            index = self._editor._tabs.currentIndex()
            if 0 <= index < len(SETTINGS_TAB_GUIDES):
                url = SETTINGS_TAB_GUIDES[index]
        set_help_link_url(self._help_link, "help.open_guide", url)

    @Slot()
    @Slot(bool)
    def _refresh_header(self, *_args: object) -> None:
        """ "<label> · active" (", syncing" while its sync runs) above the pages."""
        share = self._host._share_store.get(self._current_id())
        if share is None:
            self._header.setText("")
            self._header.setVisible(False)
            return
        name = share.name or tr("shares.untitled")
        if share.id == self._host._share_store.active_id():
            state = tr(
                "shares.state.active_syncing"
                if self._host._engine.is_running
                else "shares.state.active"
            )
            name = f"{name} · {state}"
        self._header.setText(name)
        self._header.setVisible(True)

    @Slot(bool)
    def _on_show_advanced(self, checked: bool) -> None:
        s = QSettings(SETTINGS_ORG, SETTINGS_APP)
        s.setValue("ui/show_advanced", checked)
        s.sync()
        if self._editor is not None:
            self._editor.set_show_advanced(checked)

    # ── window state ────────────────────────────────────────────────────────
    def current_page(self) -> int:
        return self._tab

    def restore_page(self, page: int) -> None:
        self._tab = page

    def commit_pending(self) -> None:
        self._finished = True
        self._drop_editor()
        _OPEN_WINDOWS.discard(self)
        try:
            self._host._engine.running_changed.disconnect(self._refresh_header)
        except (RuntimeError, TypeError):
            pass

    # ── actions ─────────────────────────────────────────────────────────────
    def _on_run_wizard(self) -> None:
        self._host._open_setup_wizard()

    def _ask_name_and_folder(self, title_key: str, accept_key: str) -> tuple[str, str] | None:
        name = ask_name(
            self,
            title=tr(title_key),
            label=tr("shares.new.name"),
            accept_text_key=accept_key,
        )
        if not name:
            return None
        folder = QFileDialog.getExistingDirectory(self, tr("shares.new.folder"))
        if not folder:
            return None
        return name, folder

    def _on_new(self) -> None:
        answer = self._ask_name_and_folder("shares.new.title", "shares.manage.new")
        if not answer:
            return
        self._set_pending(True, source=self._btn_new)
        if not self._host._create_share(*answer, on_done=self._after_creation):
            self._set_pending(False)

    def _on_duplicate(self) -> None:
        share_id = self._current_id()
        if not share_id:
            return
        answer = self._ask_name_and_folder("shares.duplicate.title", "shares.manage.duplicate")
        if not answer:
            return
        self._set_pending(True, source=self._btn_duplicate)
        if not self._host._duplicate_share(share_id, *answer, on_done=self._after_creation):
            self._set_pending(False)

    def _set_pending(self, busy: bool, *, source: QPushButton | None = None) -> None:
        """Report a creation waiting for the server.

        A server-mode share is written only after the bucket check answers, so the
        actions are held (a second click would start a second check) and the button
        that started it reads ``common.checking`` until the outcome arrives.
        """
        for button in (
            self._btn_new,
            self._btn_duplicate,
            self._btn_rename,
            self._btn_delete,
            self._btn_empty_new,
        ):
            button.setEnabled(not busy)
        if busy:
            if source is not None:
                self._busy_source = (source, source.text())
                source.setText(tr("common.checking"))
            return
        if self._busy_source is not None:
            button, label = self._busy_source
            button.setText(label)
            self._busy_source = None
        self._update_buttons()

    def _after_creation(self, share_id: str) -> None:
        """Select the created share (the host may create it after a server check)."""
        if self._finished:
            return
        self._set_pending(False)
        if share_id:
            self._refresh(select_id=share_id)

    def _on_rename(self) -> None:
        share_id = self._current_id()
        if not share_id:
            return
        name = ask_name(
            self,
            title=tr("shares.rename.title"),
            label=tr("shares.new.name"),
            hint=tr("shares.rename.hint"),
            accept_text_key="shares.manage.rename",
            initial=self._current_name(),
        )
        if name and self._host._rename_share(share_id, name):
            self._refresh_rows()
            self._refresh_header()

    def _on_delete(self) -> None:
        share_id = self._current_id()
        if not share_id:
            return
        neighbour = self._neighbour_id(share_id)
        box, delete, clear = build_destructive_confirm_box(
            self,
            title=tr("shares.delete.title"),
            text=tr("shares.delete.message").format(name=self._current_name()),
            accept_text=tr("shares.manage.delete"),
            checkbox_text=tr("shares.delete.clear_state"),
        )
        box.exec()
        if box.clickedButton() is not delete:
            return
        # The deleted share's editor must not store anything once its record is
        # gone: it commits now and is replaced by the neighbour's.
        self._drop_editor()
        deleted = self._host._delete_share(share_id, bool(clear and clear.isChecked()), neighbour)
        self._refresh(select_id=neighbour if deleted else share_id)
