"""One phrasing for each refused share creation, shared by every dialog."""

import pytest

from hsync_desktop.engine.async_probe import ProbeOutcome
from hsync_desktop.i18n import tr
from hsync_desktop.probe_messages import creation_refusal_text


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (
            ProbeOutcome(False, 403, reason="create_quota", limit=3),
            tr("settings.bucket_probe.quota").replace("{max}", "3"),
        ),
        (
            ProbeOutcome(False, 409, reason="create_name_taken"),
            tr("settings.bucket_probe.name_taken"),
        ),
        (
            ProbeOutcome(False, 429, reason="create_try_later", retry_after_s=3600),
            tr("settings.bucket_probe.try_later_minutes").replace("{minutes}", "60"),
        ),
        (
            ProbeOutcome(False, 429, reason="create_try_later", retry_after_s=5),
            tr("settings.bucket_probe.try_later_minutes").replace("{minutes}", "1"),
        ),
        (
            ProbeOutcome(False, 429, reason="create_try_later"),
            tr("settings.bucket_probe.try_later"),
        ),
        (
            ProbeOutcome(False, 500, reason="create_failed"),
            tr("settings.bucket_probe.create_failed"),
        ),
    ],
)
def test_each_refusal_says_what_the_user_can_do(outcome, expected):
    assert creation_refusal_text(outcome) == expected


def test_other_outcomes_are_not_creation_refusals():
    assert creation_refusal_text(ProbeOutcome(False, 404, reason="share_missing")) is None
