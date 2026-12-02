# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the remediation text attached to actionable engine warnings."""

from __future__ import annotations

import pytest

from hsync_desktop.i18n import set_language, tr
from hsync_desktop.warnings import notice_text, remedy_text


class TestRemedyText:
    """``remedy_text`` maps a warning's cause to localized, concrete advice."""

    @pytest.mark.parametrize(
        ("reason", "key"),
        [
            ("inotify_watches", "notif.remedy_inotify_watches"),
            ("inotify_instances", "notif.remedy_inotify_instances"),
            ("fd_exhaustion", "notif.remedy_fd_exhaustion"),
        ],
    )
    def test_each_known_watcher_cause_has_a_remedy(self, reason, key):
        assert remedy_text("watcher", {"reason": reason}) == tr(key)

    def test_the_numbers_are_appended_when_measured(self):
        text = remedy_text(
            "watcher",
            {"reason": "inotify_watches", "needed": 12000, "limit": 8192},
        )

        assert text == (
            f"{tr('notif.remedy_inotify_watches')} "
            f"{tr('notif.remedy_numbers').format(needed=12000, limit=8192)}"
        )

    def test_a_partial_measurement_is_never_quoted(self):
        """One number alone would read as a wrong figure: omit the sentence."""
        text = remedy_text("watcher", {"reason": "inotify_watches", "needed": 12000})

        assert text == tr("notif.remedy_inotify_watches")

    def test_an_unclassified_fallback_has_no_remedy(self):
        assert remedy_text("watcher", {"reason": "polling_fallback"}) == ""

    def test_a_transient_condition_has_no_remedy(self):
        assert remedy_text("watcher", {"reason": "transient"}) == ""

    def test_the_token_required_rendezvous_refusal_has_a_remedy(self):
        """A protected bucket refusal is actionable: the same shared password on
        every device, and the derived group key in the server's bucket line."""
        assert remedy_text("rendezvous", {"reason": "token_required"}) == tr(
            "notif.remedy_rdv_token_required"
        )

    def test_the_first_use_acceptance_has_a_remedy(self):
        """A TOFU acceptance points at the audit list; a later change is refused."""
        for source in ("server", "rendezvous", "peer"):
            assert remedy_text(source, {"reason": "tofu_first_use"}) == tr("notif.remedy_tofu")

    def test_the_relay_unavailable_warning_has_a_remedy(self):
        """Two NATed peers that cannot pair the data relay need a concrete fix."""
        assert remedy_text("relay", {"reason": "relay_unavailable"}) == tr(
            "notif.remedy_relay_unavailable"
        )

    def test_the_refused_upnp_mapping_has_a_remedy(self):
        """A router that refused the port mapping needs a manual-forward fix."""
        assert remedy_text("upnp", {"reason": "refused"}) == tr("notif.remedy_upnp_unavailable")

    def test_the_offline_host_has_a_remedy(self):
        """No network at all is the one cause the user checks on the device."""
        assert remedy_text("network", {"reason": "offline"}) == tr("notif.remedy_network_offline")

    def test_an_unanchored_group_has_a_remedy(self):
        """A group without a clock anchor needs a time source on the serving node."""
        assert remedy_text("clock", {"reason": "untrusted"}) == tr("notif.remedy_clock_unanchored")

    def test_an_untrusted_search_server_has_a_remedy(self):
        """An identity refusal must point at the trust list, not at the network."""
        assert remedy_text("rendezvous", {"reason": "untrusted"}) == tr(
            "notif.remedy_rendezvous_untrusted"
        )

    def test_another_rendezvous_reason_has_no_remedy(self):
        assert remedy_text("rendezvous", {"reason": "unreachable"}) == ""

    def test_another_relay_reason_has_no_remedy(self):
        assert remedy_text("relay", {"reason": "transient"}) == ""

    def test_another_subsystem_has_no_remedy(self):
        assert remedy_text("rendezvous", {"reason": "inotify_watches"}) == ""

    def test_missing_details_are_tolerated(self):
        assert remedy_text("watcher", None) == ""

    def test_another_language_is_honoured(self):
        set_language("it")
        try:
            assert remedy_text("watcher", {"reason": "inotify_watches"}) == tr(
                "notif.remedy_inotify_watches"
            )
        finally:
            set_language("en")


class TestNoticeText:
    """``notice_text`` renders a path fact, not a problem the user must clear."""

    def test_the_relayed_session_is_a_quiet_notice(self):
        assert notice_text("p2p_quic", {"reason": "direct_unavailable"}) == tr(
            "notif.direct_unavailable_msg"
        )

    def test_a_network_without_a_upnp_gateway_is_a_quiet_notice(self):
        """A hotspot has no router to forward on: not a problem to clear."""
        assert notice_text("upnp", {"reason": "no_gateway"}) == tr("notif.upnp_no_gateway_msg")

    def test_an_unknown_condition_has_no_notice(self):
        assert notice_text("p2p_quic", {"reason": "something_else"}) == ""
        assert notice_text("relay", {"reason": "direct_unavailable"}) == ""
        # A refused mapping is actionable, so it stays a warning with its remedy.
        assert notice_text("upnp", {"reason": "refused"}) == ""

    def test_missing_details_are_tolerated(self):
        assert notice_text("p2p_quic", None) == ""
