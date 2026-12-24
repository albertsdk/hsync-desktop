# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Versioned temporary-share invite codec.

The invite is the only text a participant has to receive. It carries the
coordinates the engine event reported (creator CID + serving certificate
fingerprint), the generated session key, the creator's chosen direction, an
optional short safety code and an optional byte estimate of what the creator
offers, so a joining device can pre-check free space before starting. The receiving client never trusts the text: it
validates every field, and the serving side re-checks the direction at the data
plane, so a forged or edited invite can only fail closed.

Format: ``hsync-share:v1:`` followed by unpadded URL-safe base64 of compact,
key-sorted JSON. Decoding is strict (canonical base64, exact key set, bounded
lengths) so two spellings never decode to one invite. ``endpoints`` optionally
names the rendezvous servers a cross-network session uses; without it the share
is discovered over mDNS only.

Consumers: ``hsync_desktop.temporary_share.dialog`` (display/join) and
``hsync_desktop.main_window.temporary_share`` (join flow).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Callable
from typing import Any

from hsync_common.ids import is_valid_cid
from hsync_common.path_validation import is_valid_group_name
from hsync_common.protocol.pairing import parse_fingerprint
from hsync_common.protocol.rdv_tokens import (
    WeakGroupPassphrase,
    validate_group_passphrase,
)

from hsync_desktop.engine.endpoints import normalize_rendezvous_server_endpoints
from hsync_desktop.temporary_share.model import (
    MAX_ENDPOINT_CHARS,
    MAX_ENDPOINTS,
    SHARE_DIRECTIONS,
    TemporarySharePlan,
    TemporaryShareSession,
)

__all__ = [
    "INVITE_PREFIX",
    "InviteError",
    "decode_invite",
    "encode_invite",
    "qr_available",
    "qr_matrix",
]

INVITE_PREFIX = "hsync-share:v1:"
_MAX_INVITE_CHARS = 2048
_MAX_NAME_CHARS = 64
_CODE_RE = re.compile(r"^[0-9]{5}$")
_SHARE_NAME_RE = re.compile(r"^hsync_[0-9a-f]{32}$")
_KEYS_REQUIRED = frozenset({"name", "password", "direction", "creator_cid", "creator_fingerprint"})
_KEYS_OPTIONAL = frozenset({"code", "bytes", "endpoints"})
# Upper bound for the advisory byte estimate; anything larger is malformed.
_MAX_INVITE_BYTES = 1 << 50


class InviteError(ValueError):
    """A pasted invite is malformed, unsupported or internally invalid."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    padded = text + "=" * (-len(text) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        raise InviteError("invalid_base64") from exc


def encode_invite(session: TemporaryShareSession) -> str:
    """Serialize *session* into the versioned invite text.

    Only a creator session holds the coordinates and session key an invite needs;
    a participant's session is never re-encoded because it did not choose them.
    """
    if not session.is_host:
        raise InviteError("not_a_creator")
    payload: dict[str, object] = {
        "name": session.share_name,
        "password": session.plan.password,
        "direction": session.plan.direction,
        "creator_cid": session.creator_cid,
        "creator_fingerprint": session.creator_fingerprint,
    }
    if session.plan.code:
        payload["code"] = session.plan.code
    if session.plan.required_bytes is not None:
        payload["bytes"] = session.plan.required_bytes
    if session.plan.endpoints:
        payload["endpoints"] = list(session.plan.endpoints)
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return INVITE_PREFIX + _b64encode(raw)


def _read_payload(text: str) -> dict[str, Any]:
    """Unwrap an invite into its JSON object, checking only the envelope."""
    if not isinstance(text, str):
        raise InviteError("not_text")
    candidate = text.strip()
    if not candidate:
        raise InviteError("empty")
    if len(candidate) > _MAX_INVITE_CHARS:
        raise InviteError("too_long")
    if not candidate.startswith(INVITE_PREFIX):
        raise InviteError("unsupported_prefix")
    body = candidate[len(INVITE_PREFIX) :]
    if not body or any(ch.isspace() for ch in body):
        raise InviteError("invalid_base64")
    raw = _b64decode(body)
    # Reject any non-canonical spelling: the payload has exactly one encoding.
    if _b64encode(raw) != body:
        raise InviteError("non_canonical")
    try:
        decoded = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InviteError("invalid_json") from exc
    if not isinstance(decoded, dict):
        raise InviteError("invalid_payload")
    keys = set(decoded)
    if not _KEYS_REQUIRED.issubset(keys) or keys - (_KEYS_REQUIRED | _KEYS_OPTIONAL):
        raise InviteError("invalid_fields")
    # Every field but the advisory "bytes" and the endpoint list is a string;
    # validate per key so a non-string count or endpoint list is reported for
    # itself rather than as a generic field error.
    if not all(isinstance(decoded[key], str) for key in keys - {"bytes", "endpoints"}):
        raise InviteError("invalid_fields")
    return decoded


def decode_invite(text: str) -> TemporarySharePlan:
    """Parse and validate a pasted invite into a participant plan.

    Raises :class:`InviteError` with a stable reason code; the caller renders a
    localized message and never echoes the secret or the input.
    """
    decoded = _read_payload(text)
    for field, is_valid, reason in _REQUIRED_FIELD_CHECKS:
        if not is_valid(decoded[field]):
            raise InviteError(reason)
    code = decoded.get("code")
    if code is not None and not _CODE_RE.match(code):
        raise InviteError("invalid_code")
    required_bytes: int | None = None
    if "bytes" in decoded:
        if not _valid_bytes(decoded["bytes"]):
            raise InviteError("invalid_bytes")
        required_bytes = decoded["bytes"]
    endpoints = _valid_endpoints(decoded["endpoints"]) if "endpoints" in decoded else ()
    return TemporarySharePlan(
        role="joiner",
        direction=decoded["direction"],
        password=decoded["password"],
        code=code,
        share_name=decoded["name"],
        creator_cid=decoded["creator_cid"],
        creator_fingerprint=parse_fingerprint(decoded["creator_fingerprint"]),
        required_bytes=required_bytes,
        endpoints=endpoints,
    )


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate JSON keys instead of letting the last one win."""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise InviteError("duplicate_field")
        result[key] = value
    return result


def _valid_share_name(name: object) -> bool:
    return (
        isinstance(name, str)
        and 0 < len(name) <= _MAX_NAME_CHARS
        and bool(_SHARE_NAME_RE.fullmatch(name))
        and is_valid_group_name(name)
    )


def _valid_bytes(value: object) -> bool:
    """A non-negative, bounded integer (``bool`` is rejected explicitly)."""
    return (
        isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= _MAX_INVITE_BYTES
    )


def _valid_endpoints(value: object) -> tuple[str, ...]:
    """Validate the optional rendezvous-server list into canonical endpoints.

    Each entry must be a bounded ``host``/``host:port`` string the shared
    endpoint grammar accepts, and the list is re-joined through the same SSOT so
    a hand-edited invite cannot carry a spelling the client would reject.
    """
    if not isinstance(value, list) or not value or len(value) > MAX_ENDPOINTS:
        raise InviteError("invalid_endpoints")
    if not all(isinstance(entry, str) and 0 < len(entry) <= MAX_ENDPOINT_CHARS for entry in value):
        raise InviteError("invalid_endpoints")
    try:
        normalized = normalize_rendezvous_server_endpoints(",".join(value))
    except ValueError as exc:
        raise InviteError("invalid_endpoints") from exc
    if not normalized:
        raise InviteError("invalid_endpoints")
    return tuple(normalized.split(","))


def _valid_password(password: object) -> bool:
    if not isinstance(password, str):
        return False
    size = len(password.encode("utf-8"))
    if size == 0 or size > 256:
        return False
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in password):
        return False
    try:
        validate_group_passphrase(password)
    except WeakGroupPassphrase:
        return False
    return True


# Checked in this order: tests and the dialog rely on the first failing field.
_REQUIRED_FIELD_CHECKS: tuple[tuple[str, Callable[[Any], bool], str], ...] = (
    ("name", _valid_share_name, "invalid_name"),
    ("direction", lambda value: value in SHARE_DIRECTIONS, "invalid_direction"),
    ("creator_cid", is_valid_cid, "invalid_creator_cid"),
    (
        "creator_fingerprint",
        lambda value: parse_fingerprint(value) is not None,
        "invalid_fingerprint",
    ),
    ("password", _valid_password, "invalid_password"),
)


def qr_available() -> bool:
    """Whether an optional QR encoder (``segno``) is installed."""
    try:
        import segno  # noqa: F401
    except Exception:  # pragma: no cover - optional dependency
        return False
    return True


def qr_matrix(text: str) -> list[list[bool]] | None:
    """Return a QR module matrix for *text*, or ``None`` without a QR backend.

    The adapter keeps PySide6 free of a new hard dependency: without ``segno``
    the dialog shows the copyable invite, which is the only required path.
    """
    try:
        import segno
    except Exception:  # pragma: no cover - optional dependency
        return None
    qr = segno.make(text, error="m")
    return [[bool(cell) for cell in row] for row in qr.matrix]
