# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Display text for a device: its name next to the ID that identifies it.

A device name is chosen by its owner, so it is untrusted text, it is not unique
and it never identifies a device: every lookup and every pin uses the device ID.

Consumers: the roster, notifications and trust prompts of the main window
(``main_window/events.py``, ``main_window/trust.py``), the warning sentences
(``warnings.py``) and the trusted-devices table (``trusted_keys.py``).
"""

from __future__ import annotations

from hsync_common.device_name import DEVICE_NAME_MAX_LENGTH, device_display_name

__all__ = ["clean_device_name", "device_identity", "device_label"]

# Qt reads a text holding a tag as rich text; look-alikes keep the name readable.
_MARKUP = str.maketrans({"<": "‹", ">": "›"})


def clean_device_name(raw: object) -> str:
    """Reduce a received name to bounded plain text that cannot carry markup."""
    text = "".join(ch for ch in str(raw or "") if ch.isprintable())
    return text.translate(_MARKUP).strip()[:DEVICE_NAME_MAX_LENGTH]


def device_label(cid: str, name: object, *, ambiguous: bool = False) -> str:
    """The short text for a device: its name, or the start of its ID.

    *ambiguous* appends the start of the ID to a name two visible devices share.
    """
    return device_display_name(cid, clean_device_name(name), ambiguous=ambiguous)


def device_identity(cid: str, name: object) -> str:
    """The name followed by the whole device ID, where the user must recognise it.

    A name alone proves nothing, so trust decisions always show the full ID.
    """
    cleaned = clean_device_name(name)
    return f"{cleaned} · {cid}" if cleaned else cid
