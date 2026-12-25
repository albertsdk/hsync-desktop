# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Apply a wizard draft to QSettings (plus the trust-store / autostart side effects).

Writes only the keys the wizard owns; every other setting is left untouched.
Trust pinning happens here because the pin lives in the client known-hosts store,
not in QSettings: ``apply_draft`` returns whether a requested pin succeeded so the
UI can block Finish and offer the "skip pinning" escape.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from hsync_common.constants import SERVER_DEFAULT_PORT
from hsync_common.endpoint import parse_host_port, url_host_port
from PySide6.QtCore import QSettings

from hsync_desktop import autostart
from hsync_desktop.app_settings import app_settings
from hsync_desktop.crypto import store_secret
from hsync_desktop.engine import (
    add_rendezvous_trust,
    add_server_trust,
    fetch_rendezvous_fingerprint,
    fetch_server_fingerprint,
    find_hsync_binary,
    normalize_rendezvous_server_endpoints,
    normalize_server_endpoint,
    rename_device,
)
from hsync_desktop.wizard.model import WizardDraft, profile_for

__all__ = ["ApplyResult", "apply_draft"]

# Trust port when the endpoint carries none: mirrors the client/GUI pre-flight
# (``TrustMixin._ensure_trust`` uses 443 for https, the shared server
# default otherwise; the rendezvous-server pre-flight uses 443).
_HTTPS_PORT = 443


@dataclass(frozen=True, slots=True)
class ApplyResult:
    """Outcome of :func:`apply_draft`.

    ``pin_error`` is ``""`` on success, ``"no_binary"`` when the client binary
    is missing, or ``"failed"`` when the trust-store write failed. When set, the
    caller must block Finish (or re-apply with ``pin=False`` after the explicit
    skip). ``device_name_failed`` reports a name the client did not save: the
    setup is complete all the same, so the caller only tells the user.
    """

    pin_error: str = ""
    device_name_failed: bool = False


def _server_host_port(url: str) -> tuple[str, int] | None:
    return url_host_port(url, https_default=_HTTPS_PORT, http_default=SERVER_DEFAULT_PORT)


def _rendezvous_server_host_port(rendezvous_server: str) -> tuple[str, int] | None:
    try:
        endpoint = parse_host_port(rendezvous_server)
    except ValueError:
        return None
    return endpoint.host, endpoint.port or _HTTPS_PORT


def _pin_endpoint(
    binary: str,
    target: tuple[str, int] | None,
    fingerprint: str,
    *,
    fetch: Callable[[str, str, int | None], str | None],
    add: Callable[[str, str, str, int | None], bool],
) -> str:
    """Pin one endpoint, reading its fingerprint first when none was supplied.

    Returns ``""`` on success and ``"failed"`` otherwise; the wizard maps that to
    its per-endpoint status label. Single implementation for the server and
    rendezvous-server pins, which differ only in how the endpoint is resolved and
    which ``hsync trust`` subcommand is used.
    """
    if target is None:
        return "failed"
    host, port = target
    fingerprint = fingerprint or fetch(binary, host, port) or ""
    if not fingerprint:
        return "failed"
    return "" if add(binary, host, fingerprint, port) else "failed"


def _pin_requested(draft: WizardDraft, *, server_mode: bool) -> list[Callable[[str], str]]:
    """Return one ``pin(binary) -> error`` callable per requested pin."""
    pins: list[Callable[[str], str]] = []
    server_url = draft.server_url.strip()
    if server_mode and draft.server_pin and server_url:
        pins.append(
            partial(
                _pin_endpoint,
                target=_server_host_port(server_url),
                fingerprint=draft.server_fingerprint,
                fetch=fetch_server_fingerprint,
                add=add_server_trust,
            )
        )
    rendezvous_server = draft.rendezvous_server.strip()
    if draft.rendezvous_server_pin and rendezvous_server:
        pins.append(
            partial(
                _pin_endpoint,
                target=_rendezvous_server_host_port(rendezvous_server),
                fingerprint=draft.rendezvous_server_fingerprint,
                fetch=fetch_rendezvous_fingerprint,
                add=add_rendezvous_trust,
            )
        )
    return pins


def apply_draft(
    settings: QSettings | None,
    draft: WizardDraft,
    *,
    pin: bool = True,
) -> ApplyResult:
    """Persist the draft; pin the confirmed certificates unless *pin* is False."""
    s = settings or app_settings()
    profile = profile_for(draft.mode) if draft.mode else None
    server_mode = profile is not None and not profile.p2p_enabled

    # ``shares.store`` imports ``wizard.defaults``, which loads this package.
    from hsync_desktop.shares.store import ShareStore

    # The secret goes to the active share's own account. On a fresh install the
    # share's id is taken first, so its first secret already has its owner;
    # the share itself is created from the flat keys once they are written.
    store = ShareStore(s)
    share_id = store.active_id() or store.new_share_id()
    secret_key, secret = (
        ("connection/api_key", draft.api_key) if server_mode else ("p2p/key", draft.p2p_key)
    )
    # The secret first: a credential store that refuses it raises before any
    # other setting is written, so a failed finish leaves no half-applied setup.
    store_secret(secret_key, secret, settings=s, account=store.secret_account(secret_key, share_id))

    s.setValue("path/local", draft.local_path.strip())
    s.setValue("sync/bucket", draft.bucket.strip())
    s.setValue("sync/direction", draft.direction)
    s.setValue("sync/deletion_policy", draft.deletion_policy)
    s.setValue("sync/continuous", draft.continuous)
    s.setValue("sync/auto_sync", draft.auto_sync)

    if server_mode:
        s.setValue("p2p/enabled", False)
        # Clear a stale discovery servers so it cannot leak HSYNC_RENDEZVOUS_SERVER_ENDPOINTS into a server run.
        s.setValue("p2p/rendezvous_server_endpoints", "")
        s.setValue("p2p/rendezvous_transport", "")
        s.setValue("connection/server_url", normalize_server_endpoint(draft.server_url) or "")
        if draft.accept_server_cert:
            s.setValue("connection/server_trust", "ask")
    else:
        s.setValue("p2p/enabled", True)
        s.setValue("p2p/group", draft.p2p_group.strip())
        s.setValue("p2p/rendezvous_server_trust", "ask")
        rendezvous_server = (
            normalize_rendezvous_server_endpoints(draft.rendezvous_server)
            if profile and profile.requires_rendezvous_server
            else ""
        )
        s.setValue("p2p/rendezvous_server_endpoints", rendezvous_server or "")
        s.setValue("p2p/rendezvous_transport", draft.rendezvous_transport or "auto")

    store.ensure_first_share(share_id)

    s.setValue("appearance/start_at_login", draft.start_at_login)
    if autostart.is_supported():
        # The preference is stored; the OS entry is reconciled by Settings.
        with contextlib.suppress(OSError):
            autostart.set_enabled(draft.start_at_login)

    pins = _pin_requested(draft, server_mode=server_mode) if pin else []
    if not pins and not draft.device_name_edited:
        return ApplyResult()
    binary = find_hsync_binary()
    name_failed = draft.device_name_edited and not (
        binary and rename_device(binary, draft.device_name)
    )
    pin_error = ""
    if pins and not binary:
        pin_error = "no_binary"
    elif binary:
        pin_error = next((error for add_pin in pins if (error := add_pin(binary))), "")
    return ApplyResult(pin_error=pin_error, device_name_failed=name_failed)
