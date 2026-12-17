# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The desktop's wording must cover the warning vocabulary the client publishes.

The client names every non-fatal condition with a ``WarningReason`` member (and a
``WarningSource``), because its own sentence is English and is never shown as UI
text. A cause this window has no wording for would fall back to that sentence, so
the two lists have to move together: this guard fails when a cause is added to
the contract without a localized sentence, or when a catalogue entry names a pair
the contract does not define.
"""

from __future__ import annotations

import re

import pytest
from hsync_common.protocol.events import WarningReason, WarningSource

from hsync_desktop.i18n import PLURAL_SEPARATOR
from hsync_desktop.locales import de, en, es, fr, it, ja, nl, pl, pt, ru, zh
from hsync_desktop.warnings import _WARNING_KEYS, _WATCHER_REMEDY_KEYS

ALL_LOCALES = (en, it, de, fr, es, pt, zh, ru, nl, pl, ja)

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _wordings(module, key: str) -> list[str]:
    """The plain message *key*, or each of its plural forms."""
    if key in module.translations:
        return [module.translations[key]]
    prefix = f"{key}{PLURAL_SEPARATOR}"
    return [text for name, text in module.translations.items() if name.startswith(prefix)]


# Keys the window asks for directly (an error toast, the engine's own failure
# literals), so they need the same all-locales guarantee as the catalogue.
_DIRECT_KEYS = (
    "notif.transfer_failed_msg",
    "notif.engine_binary_missing",
    "notif.engine_spawn_failed",
    "notif.engine_err_failed_to_start",
    "notif.engine_err_crashed",
    "notif.engine_err_timedout",
    "notif.engine_err_write",
    "notif.engine_err_read",
    "notif.engine_err_unknown",
)


def _covered_keys() -> set[str]:
    return set(_WARNING_KEYS.values()) | set(_WATCHER_REMEDY_KEYS.values()) | set(_DIRECT_KEYS)


def test_every_published_cause_has_localized_wording():
    """A new ``WarningReason`` needs a sentence here, not a fallback."""
    covered = {reason for _source, reason in _WARNING_KEYS}
    missing = sorted({member.value for member in WarningReason} - covered)
    assert not missing, f"no desktop wording for: {missing}"


def test_every_catalogue_entry_names_a_real_pair():
    """A typo would silently disable a sentence: the pair must exist in the contract."""
    sources = {member.value for member in WarningSource}
    reasons = {member.value for member in WarningReason}
    unknown = sorted(
        f"{source}/{reason}"
        for source, reason in _WARNING_KEYS
        if source not in sources or reason not in reasons
    )
    assert not unknown


@pytest.mark.parametrize("module", ALL_LOCALES, ids=lambda module: module.__name__)
def test_every_locale_carries_every_key(module):
    missing = sorted(key for key in _covered_keys() if not all(_wordings(module, key) or [""]))
    assert not missing, f"{module.__name__} is missing: {missing}"


@pytest.mark.parametrize("module", ALL_LOCALES, ids=lambda module: module.__name__)
def test_the_placeholders_match_english(module):
    """A sentence that drops ``{needed}`` would lose a fact the user needs."""
    wrong: list[str] = []
    for key in _covered_keys():
        expected = set(_PLACEHOLDER.findall(_wordings(en, key)[0]))
        for text in _wordings(module, key):
            actual = set(_PLACEHOLDER.findall(text))
            if expected != actual:
                wrong.append(f"{key}: {sorted(actual)} != {sorted(expected)}")
    assert not wrong, f"{module.__name__}: {wrong}"
