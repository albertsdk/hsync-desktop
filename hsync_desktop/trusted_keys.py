# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Trusted-keys management dialog for HSYNC Desktop.

Lists and edits the three SSH-style trust stores through the hsync-client CLI
(no terminal required): the rendezvous and sync-server known-hosts stores and the
P2P known-peers store. Every action is a subprocess helper from
:mod:`hsync_desktop.engine`, so the GUI and the CLI share a single source of
truth per store.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar

from hsync_common.endpoint import format_authority, parse_host_port
from hsync_common.protocol.pairing import parse_fingerprint
from hsync_common.time_utils import parse_iso_dt
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.app_settings import app_settings, is_p2p_enabled
from hsync_desktop.date_format import format_mtime
from hsync_desktop.device_labels import clean_device_name, device_identity
from hsync_desktop.docs_links import TRUST_STORE
from hsync_desktop.engine import (
    AsyncProbe,
    ProbeOutcome,
    add_peer_pin,
    add_rendezvous_trust,
    add_server_trust,
    fetch_rendezvous_fingerprint,
    fetch_server_fingerprint,
    find_hsync_binary,
    list_peer_pins,
    list_rendezvous_trust,
    list_server_trust,
    remove_peer_pin,
    remove_rendezvous_trust,
    remove_server_trust,
    supports_peer_trust,
)
from hsync_desktop.i18n import tr
from hsync_desktop.icons import icon, style_ok_cancel_button_box
from hsync_desktop.widgets.links import insert_help_link_above

# A host trust helper: ``(binary, host, fingerprint, port) -> bool`` (add) or
# ``(binary, host, port) -> str | None`` (fingerprint probe).
_AddTrust = Callable[..., bool]

# Known-hosts ``source`` values (hsync-client ``known_hosts.py::TRUST_SOURCES``)
# mapped to a user-facing label. An unknown value passes through unchanged.
_SOURCE_KEYS = {
    "cli": "trusted_keys.source_cli",
    "tofu": "trusted_keys.source_tofu",
    "prompt": "trusted_keys.source_prompt",
    "flag": "trusted_keys.source_flag",
}


def _source_label(source: str) -> str:
    """Humanize a known-hosts ``source`` value; unknown values pass through."""
    key = _SOURCE_KEYS.get(source)
    return tr(key) if key else source


def _format_local_time(iso: str) -> str:
    """Render a stored UTC ISO-8601 timestamp in the user's local time.

    The trust stores persist UTC (``...Z``), so showing it verbatim would
    mislead the user. Convert to the local timezone and format it like the file
    panel's modification times (today / yesterday / absolute date). An empty or
    unparsable value is returned unchanged.
    """
    if not iso:
        return ""
    try:
        dt = parse_iso_dt(iso).astimezone()
    except ValueError:
        return iso
    return format_mtime(dt.timestamp())


# Octets per line of a fingerprint shown for comparison by eye.
FINGERPRINT_OCTETS_PER_LINE = 8


def readable_fingerprint(fingerprint: str) -> str:
    """Break a colon-separated fingerprint into short lines for reading aloud.

    The characters are unchanged (only line breaks are added), so the text
    still matches what the other device displays, while a 32-octet SHA-256 is
    compared four short lines at a time instead of one 95-character run.
    Consumers: ``fingerprint_rich_text`` (the trust prompts in
    ``main_window/trust.py``).
    """
    octets = fingerprint.split(":")
    if len(octets) <= FINGERPRINT_OCTETS_PER_LINE:
        return fingerprint
    step = FINGERPRINT_OCTETS_PER_LINE
    return "\n".join(":".join(octets[i : i + step]) for i in range(0, len(octets), step))


# A blank line before and after the fingerprint placeholder only spaced the
# plain-text block; the ``<pre>`` block below brings its own margins.
_FINGERPRINT_SLOT = re.compile(r"\n*\{fingerprint\}\n*")


def fingerprint_rich_text(template: str, fingerprint: str, **fields: str) -> str:
    """A trust prompt's *template* as rich text, the fingerprint a monospace block.

    The fingerprint is what the user compares with the other device, character by
    character: a fixed-width font keeps the octets in columns, and the block can
    be selected and copied. Every other value is escaped, so a host or device
    name cannot inject markup.
    """
    family = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
    family = family.replace("'", "").replace('"', "")
    block = (
        f"<pre style=\"font-family: '{family}', monospace;\">"
        f"{html.escape(readable_fingerprint(fingerprint))}</pre>"
    )
    body = html.escape(_FINGERPRINT_SLOT.sub("{fingerprint}", template), quote=False)
    escaped = {name: html.escape(value) for name, value in fields.items()}
    return body.replace("\n", "<br>").format(fingerprint=block, **escaped)


class _HostAddDialog(QDialog):
    """Collect a ``host:port`` + fingerprint (optionally read from the node).

    Shared by the rendezvous and sync-server tabs: both stores have the same shape
    and the same probe/add helper signature, so only the placeholder differs.
    """

    def __init__(
        self,
        *,
        fetch_fingerprint: Callable[..., str | None],
        add_trust: _AddTrust,
        placeholder: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("trusted_keys.add"))
        self._binary = find_hsync_binary()
        self._fetch_fingerprint = fetch_fingerprint
        self._add_trust = add_trust

        self.host_edit = QLineEdit(self)
        self.host_edit.setPlaceholderText(placeholder)
        self.fingerprint_edit = QLineEdit(self)
        self.fingerprint_edit.setPlaceholderText("sha256:...")

        form = QFormLayout()
        form.addRow(tr("trusted_keys.host"), self.host_edit)
        form.addRow(tr("trusted_keys.fingerprint"), self.fingerprint_edit)

        self.fetch_btn = QPushButton(tr("trusted_keys.read_from_node"), self)
        self.fetch_btn.clicked.connect(self._read_from_node)

        # The fingerprint probe is a blocking CLI call: run it off the UI thread
        # so the dialog stays responsive and shows that it is working.
        self._probe = AsyncProbe(self)
        self._probe.done.connect(self._on_fingerprint_read)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        style_ok_cancel_button_box(buttons)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.fetch_btn)
        layout.addWidget(buttons)

    def _read_from_node(self) -> None:
        host = self.host_edit.text().strip()
        endpoint = parse_host_port(host) if host else None
        if endpoint is None or not self._binary:
            QMessageBox.warning(self, tr("trusted_keys.add"), tr("trusted_keys.failed"))
            return
        binary = self._binary
        fetch = self._fetch_fingerprint
        self.fetch_btn.setEnabled(False)
        self.fetch_btn.setText(tr("common.checking"))
        self._probe.start(
            lambda: ProbeOutcome(
                bool(fingerprint := fetch(binary, endpoint.host, endpoint.port)),
                fingerprint=fingerprint or "",
            )
        )

    @Slot(object)
    def _on_fingerprint_read(self, outcome: object) -> None:
        """Fill the field with the fingerprint read from the host, or warn."""
        self.fetch_btn.setEnabled(True)
        self.fetch_btn.setText(tr("trusted_keys.read_from_node"))
        fingerprint = outcome.fingerprint if isinstance(outcome, ProbeOutcome) else ""
        if fingerprint:
            self.fingerprint_edit.setText(fingerprint)
            return
        QMessageBox.warning(self, tr("trusted_keys.add"), tr("trusted_keys.failed"))

    def done(self, result: int) -> None:
        """Drop a pending fingerprint read when the dialog closes."""
        self._probe.cancel()
        super().done(result)

    def _on_accept(self) -> None:
        host = self.host_edit.text().strip()
        endpoint = parse_host_port(host) if host else None
        fingerprint = parse_fingerprint(self.fingerprint_edit.text())
        if endpoint is None or fingerprint is None or not self._binary:
            QMessageBox.warning(self, tr("trusted_keys.add"), tr("trusted_keys.failed"))
            return
        if self._add_trust(self._binary, endpoint.host, fingerprint, endpoint.port):
            self.accept()
        else:
            QMessageBox.warning(self, tr("trusted_keys.add"), tr("trusted_keys.failed"))


class _PeerAddDialog(QDialog):
    """Collect a peer device ID + fingerprint (bucket prefilled from settings)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("trusted_keys.add"))
        self._binary = find_hsync_binary()

        self.cid_edit = QLineEdit(self)
        self.cid_edit.setPlaceholderText("ABCDEFGH-…")
        self.fingerprint_edit = QLineEdit(self)
        self.fingerprint_edit.setPlaceholderText("sha256:...")
        self.bucket_edit = QLineEdit(self)
        self.bucket_edit.setText(str(app_settings().value("sync/bucket", "", str)))

        form = QFormLayout()
        form.addRow(tr("trusted_keys.device_id"), self.cid_edit)
        form.addRow(tr("trusted_keys.bucket"), self.bucket_edit)
        form.addRow(tr("trusted_keys.fingerprint"), self.fingerprint_edit)

        warning = QLabel(tr("trusted_keys.manual_warning"), self)
        warning.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        style_ok_cancel_button_box(buttons)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(warning)
        layout.addWidget(buttons)

    def _on_accept(self) -> None:
        cid = self.cid_edit.text().strip()
        bucket = self.bucket_edit.text().strip()
        fingerprint = parse_fingerprint(self.fingerprint_edit.text())
        if not cid or not bucket or fingerprint is None or not self._binary:
            QMessageBox.warning(self, tr("trusted_keys.add"), tr("trusted_keys.failed"))
            return
        if add_peer_pin(self._binary, cid, bucket, fingerprint):
            self.accept()
        else:
            QMessageBox.warning(self, tr("trusted_keys.add"), tr("trusted_keys.failed"))


@dataclass(frozen=True)
class _HostStore:
    """One ``host:port`` trust store tab: its table and the helpers behind it."""

    table: QTableWidget
    tab_title: str
    placeholder: str
    list_entries: Callable[[str], list[dict[str, Any]] | None]
    fetch_fingerprint: Callable[..., str | None]
    add_trust: Callable[..., bool]
    remove_trust: Callable[..., bool]


class TrustedKeysDialog(QDialog):
    """Manage the rendezvous/server known-hosts stores and the P2P known-peers store."""

    # ``initial_tab`` values → index in ``self._tabs``.
    _TAB_INDEX: ClassVar[dict[str, int]] = {"rendezvouss": 0, "servers": 1, "peers": 2}

    def __init__(self, parent: QWidget | None = None, *, initial_tab: str = "rendezvouss") -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("trusted_keys.title"))
        self.resize(820, 380)
        self._binary = find_hsync_binary()

        self._tabs = QTabWidget(self)
        self._peer_table = QTableWidget(0, 5, self)
        self._rendezvous = _HostStore(
            QTableWidget(0, 4, self),
            tr("trusted_keys.tabs_rendezvouss"),
            "rdv.example.net",
            list_rendezvous_trust,
            fetch_rendezvous_fingerprint,
            add_rendezvous_trust,
            remove_rendezvous_trust,
        )
        self._server = _HostStore(
            QTableWidget(0, 4, self),
            tr("trusted_keys.tabs_servers"),
            "server.example.com:9753",
            list_server_trust,
            fetch_server_fingerprint,
            add_server_trust,
            remove_server_trust,
        )
        self._hosts = (self._rendezvous, self._server)
        for store in self._hosts:
            self._tabs.addTab(self._build_host_tab(store), store.tab_title)
        self._tabs.addTab(self._build_peer_tab(), tr("trusted_keys.tabs_peers"))
        self._apply_mode_tab_visibility(initial_tab)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_btn = buttons.button(QDialogButtonBox.StandardButton.Close)
        if close_btn:
            close_btn.setText(tr("action.close"))
            close_btn.setIcon(icon("window-close"))
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self._tabs)
        layout.addWidget(buttons)
        insert_help_link_above(buttons, "help.open_guide", TRUST_STORE)

        self._refresh()

    # ── Construction ───────────────────────────────────────────────────────

    def _apply_mode_tab_visibility(self, initial_tab: str) -> None:
        """Show only the trust stores the active sync mode can use.

        The rendezvous-server and device stores belong to p2p mode; the sync-server
        store belongs to Server Mode. Hiding the irrelevant ones keeps the
        dialog focused (each mode's settings panel opens its own tab).
        """
        p2p_enabled = is_p2p_enabled()
        visible = {"rendezvouss": p2p_enabled, "servers": not p2p_enabled, "peers": p2p_enabled}
        for name, index in self._TAB_INDEX.items():
            self._tabs.setTabVisible(index, visible[name])
        # Never select a hidden page: fall back to the first visible one.
        index = self._TAB_INDEX.get(initial_tab, 0)
        if not visible.get(initial_tab, True):
            index = next(self._TAB_INDEX[name] for name, shown in visible.items() if shown)
        self._tabs.setCurrentIndex(index)

    def _build_table_tab(
        self, table: QTableWidget, headers: list[str], on_add, on_remove
    ) -> QWidget:
        """Build a table tab with its Add/Remove/Refresh row."""
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setStretchLastSection(True)

        add_btn = QPushButton(tr("trusted_keys.add"), self)
        add_btn.clicked.connect(on_add)
        remove_btn = QPushButton(tr("trusted_keys.remove"), self)
        remove_btn.clicked.connect(on_remove)
        refresh_btn = QPushButton(tr("trusted_keys.refresh"), self)
        refresh_btn.clicked.connect(self._refresh)

        row = QHBoxLayout()
        row.addWidget(add_btn)
        row.addWidget(remove_btn)
        row.addWidget(refresh_btn)
        row.addStretch()

        widget = QWidget(self)
        layout = QVBoxLayout(widget)
        layout.addWidget(table)
        layout.addLayout(row)
        return widget

    def _build_host_tab(self, store: _HostStore) -> QWidget:
        """Build a rendezvous/server-style tab: a ``host:port`` table + buttons."""
        return self._build_table_tab(
            store.table,
            [
                tr("trusted_keys.host"),
                tr("trusted_keys.fingerprint"),
                tr("trusted_keys.source"),
                tr("trusted_keys.first_seen"),
            ],
            lambda: self._add_host(store),
            lambda: self._remove_host(store),
        )

    def _build_peer_tab(self) -> QWidget:
        return self._build_table_tab(
            self._peer_table,
            [
                tr("trusted_keys.peer"),
                tr("trusted_keys.device_id"),
                tr("trusted_keys.bucket"),
                tr("trusted_keys.fingerprint"),
                tr("trusted_keys.first_seen"),
            ],
            self._add_peer,
            self._remove_peer,
        )

    # ── Population ─────────────────────────────────────────────────────────

    def _refresh(self) -> None:
        for store in self._hosts:
            self._reload_hosts(store)
        self._load_peers()

    def _reload_hosts(self, store: _HostStore) -> None:
        """Reload a rendezvous or server table from its store."""
        if self._binary is None:
            return
        self._load_hosts(store.table, store.list_entries(self._binary))

    def _load_hosts(self, table: QTableWidget, entries: list[dict[str, Any]] | None) -> None:
        table.setRowCount(0)
        if entries is None:
            self._set_empty(table, tr("trusted_keys.failed"))
            return
        for entry in entries:
            host = str(entry.get("host", ""))
            port = int(entry.get("port", 443))
            self._append_row(
                table,
                [
                    format_authority(host, port),
                    str(entry.get("fingerprint", "")),
                    _source_label(str(entry.get("source", ""))),
                    _format_local_time(str(entry.get("first_seen", ""))),
                ],
            )
            # Keep the structured (host, port) pair for a lossless remove, so an
            # IPv6 composite ("[::1]:443") is never re-parsed from its text.
            item = table.item(table.rowCount() - 1, 0)
            if item is not None:
                item.setData(Qt.ItemDataRole.UserRole, (host, port))

    def _load_peers(self) -> None:
        table = self._peer_table
        table.setRowCount(0)
        if not self._binary:
            self._set_empty(table, tr("trusted_keys.empty"))
            return
        if not supports_peer_trust(self._binary):
            self._set_empty(table, tr("trusted_keys.capability_missing"))
            return
        entries = list_peer_pins(self._binary)
        if entries is None:
            self._set_empty(table, tr("trusted_keys.failed"))
            return
        for entry in entries:
            cid, bucket = str(entry.get("cid", "")), str(entry.get("bucket", ""))
            self._append_row(
                table,
                [
                    clean_device_name(entry.get("name")) or "—",
                    cid,
                    bucket,
                    str(entry.get("fingerprint", "")),
                    _format_local_time(str(entry.get("first_seen", ""))),
                ],
            )
            # The pin is keyed by device ID and share, never by the shown name.
            item = table.item(table.rowCount() - 1, 0)
            if item is not None:
                item.setData(Qt.ItemDataRole.UserRole, (cid, bucket, entry.get("name")))

    @staticmethod
    def _set_empty(table: QTableWidget, message: str) -> None:
        table.setRowCount(1)
        table.setItem(0, 0, QTableWidgetItem(message))

    @staticmethod
    def _append_row(table: QTableWidget, values: list[str]) -> None:
        row = table.rowCount()
        table.insertRow(row)
        for col, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(row, col, item)

    # ── Actions ────────────────────────────────────────────────────────────

    def _add_host(self, store: _HostStore) -> None:
        dialog = _HostAddDialog(
            fetch_fingerprint=store.fetch_fingerprint,
            add_trust=store.add_trust,
            placeholder=store.placeholder,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._reload_hosts(store)

    def _add_peer(self) -> None:
        if not self._binary or not supports_peer_trust(self._binary):
            QMessageBox.warning(
                self, tr("trusted_keys.title"), tr("trusted_keys.capability_missing")
            )
            return
        if _PeerAddDialog(self).exec() == QDialog.DialogCode.Accepted:
            self._load_peers()

    def _remove_host(self, store: _HostStore) -> None:
        row = store.table.currentRow()
        if row < 0 or self._binary is None:
            return
        item = store.table.item(row, 0)
        # Rows carry their structured (host, port); the empty/failed placeholder
        # row does not, and there is nothing to remove from it.
        stored = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(stored, tuple):
            return
        host, port = stored
        if not self._confirm_remove(format_authority(host, port)):
            return
        if store.remove_trust(self._binary, host, port):
            self._reload_hosts(store)
        else:
            QMessageBox.warning(self, tr("trusted_keys.title"), tr("trusted_keys.failed"))

    def _remove_peer(self) -> None:
        row = self._peer_table.currentRow()
        if row < 0 or self._binary is None:
            return
        item = self._peer_table.item(row, 0)
        stored = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(stored, tuple):
            return
        cid, bucket, name = stored
        if not self._confirm_remove(f"{device_identity(cid, name)} ({bucket})"):
            return
        if remove_peer_pin(self._binary, cid, bucket):
            self._load_peers()
        else:
            QMessageBox.warning(self, tr("trusted_keys.title"), tr("trusted_keys.failed"))

    def _confirm_remove(self, peer: str) -> bool:
        answer = QMessageBox.question(
            self,
            tr("trusted_keys.remove"),
            tr("trusted_keys.remove_confirm").format(peer=peer),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes
