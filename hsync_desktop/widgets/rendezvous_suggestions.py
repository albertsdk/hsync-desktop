# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Discovery servers this device already knows, offered wherever one is chosen.

Two sources: the servers saved Direct-mode configurations use
(``ShareStore.rendezvous_endpoints``) and the servers whose identity is already
trusted (the client's rendezvous known-hosts store, read through
``hsync trust rendezvous-server list``). The trust store belongs to the client,
so it is only read through that subprocess, off the UI thread: the configured
servers are offered at once and the trusted ones join when the call returns.

Consumers: the temporary-share reach step, the Settings discovery-server field
and the setup wizard's connection page.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import partial

from hsync_common.constants import RDV_DEFAULT_PORT
from hsync_common.endpoint import format_authority, parse_endpoint_list
from PySide6.QtCore import QObject, QSettings, QStringListModel, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QCompleter, QLineEdit

from hsync_desktop.app_settings import app_settings
from hsync_desktop.engine.async_probe import AsyncCall
from hsync_desktop.engine.cli import find_hsync_binary, list_rendezvous_trust
from hsync_desktop.i18n import tr
from hsync_desktop.icons import icon

__all__ = [
    "RendezvousSuggestions",
    "add_rendezvous_suggestions",
    "known_rendezvous",
    "merge_rendezvous_endpoints",
    "refresh_suggestions_tooltip",
]


def _endpoint_key(endpoint: str) -> tuple[str, int] | None:
    """``(host, port)`` with the default port filled, so ``a`` and ``a:443`` match."""
    try:
        parsed = parse_endpoint_list(endpoint, strict=True, default_port=RDV_DEFAULT_PORT)
    except ValueError:
        return None
    if len(parsed) != 1 or parsed[0].port is None:
        return None
    return parsed[0].host.casefold(), parsed[0].port


def merge_rendezvous_endpoints(
    configured: Iterable[str], trusted: Iterable[Mapping[str, object]]
) -> tuple[str, ...]:
    """The configured servers as written, then the trusted ones not already listed.

    *trusted* holds the entries of ``hsync trust rendezvous-server list --json``;
    an entry without a usable host or port is skipped.
    """
    found: dict[tuple[str, int], str] = {}
    for endpoint in configured:
        key = _endpoint_key(endpoint)
        if key is not None:
            found.setdefault(key, endpoint)
    for entry in trusted:
        host = str(entry.get("host") or "").strip()
        port = entry.get("port", RDV_DEFAULT_PORT)
        if not host or not isinstance(port, int):
            continue
        endpoint = format_authority(host, port)
        key = _endpoint_key(endpoint)
        if key is not None:
            found.setdefault(key, endpoint)
    return tuple(found.values())


def _trusted_entries(binary: str) -> list[dict]:
    """The trust store's rendezvous entries; none when the client cannot list them."""
    return list_rendezvous_trust(binary) or []


class RendezvousSuggestions(QObject):
    """The known discovery servers: configured ones now, trusted ones when listed.

    ``changed`` carries the new tuple; it fires only when the list grows.
    """

    changed = Signal(tuple)

    def __init__(
        self,
        configured: tuple[str, ...],
        binary: str | None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._configured = configured
        self._endpoints = merge_rendezvous_endpoints(configured, ())
        self._call = AsyncCall(self)
        self._call.done.connect(self._on_trusted)
        if binary:
            self._call.start(lambda: _trusted_entries(binary))

    def endpoints(self) -> tuple[str, ...]:
        return self._endpoints

    def cancel(self) -> None:
        self._call.cancel()

    def _on_trusted(self, entries: object) -> None:
        if not isinstance(entries, list):
            return
        merged = merge_rendezvous_endpoints(self._configured, entries)
        if merged != self._endpoints:
            self._endpoints = merged
            self.changed.emit(merged)


def known_rendezvous(
    settings: QSettings | None = None, parent: QObject | None = None
) -> RendezvousSuggestions:
    """The servers the configurations in *settings* use plus the trusted ones."""
    # Deferred: ``shares.store`` imports the setup wizard package, whose
    # connection page imports this module.
    from hsync_desktop.shares.store import ShareStore

    return RendezvousSuggestions(
        ShareStore(settings if settings is not None else app_settings()).rendezvous_endpoints(),
        find_hsync_binary(),
        parent,
    )


def add_rendezvous_suggestions(line_edit: QLineEdit, suggestions: RendezvousSuggestions) -> QAction:
    """Offer *suggestions* in a discovery-server field.

    Typing filters them (any part of the address, case-insensitive); the inline
    action opens the whole list. The action is hidden while the list is empty.
    Returns the action so the caller can re-apply its tooltip.
    """
    model = QStringListModel(list(suggestions.endpoints()), line_edit)
    completer = QCompleter(model, line_edit)
    completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    completer.setFilterMode(Qt.MatchFlag.MatchContains)
    line_edit.setCompleter(completer)

    action = QAction(icon("network-cloud"), "", line_edit)
    action.setVisible(bool(suggestions.endpoints()))
    action.triggered.connect(lambda: _show_all(completer))
    line_edit.addAction(action, QLineEdit.ActionPosition.TrailingPosition)
    refresh_suggestions_tooltip(action)
    suggestions.changed.connect(partial(_apply_endpoints, model, action))
    return action


def refresh_suggestions_tooltip(action: QAction, *, tooltips_enabled: bool = True) -> None:
    """Re-apply the translated label, or clear it when tooltips are off.

    Mirrors ``secret_reveal.refresh_reveal_tooltip``: an action with no tooltip
    shows its text instead, so both are cleared together.
    """
    text = tr("rendezvous.suggestions.show") if tooltips_enabled else ""
    action.setText(text)
    action.setToolTip(text)


def _apply_endpoints(model: QStringListModel, action: QAction, endpoints: tuple[str, ...]) -> None:
    model.setStringList(list(endpoints))
    action.setVisible(bool(endpoints))


def _show_all(completer: QCompleter) -> None:
    completer.setCompletionPrefix("")
    completer.complete()
