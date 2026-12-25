# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the localized text of an engine warning: the cause and its remedy."""

from __future__ import annotations

import pytest

from hsync_desktop.i18n import set_language, tr
from hsync_desktop.warnings import remedy_text, warning_text


class TestWarningText:
    """``warning_text`` renders the condition from the published vocabulary."""

    def test_a_folder_warning_names_the_folder(self):
        text = warning_text(
            "path",
            "folder_missing",
            {"reason": "folder_missing", "path": "/srv/share"},
        )

        assert text == tr("notif.warn_folder_missing").replace("{folder}", "/srv/share")

    def test_the_measured_numbers_are_interpolated(self):
        """``needed``/``limit`` are numbers in the event, prose in the sentence."""
        text = warning_text(
            "watcher",
            "inotify_watches_exceeded",
            {"reason": "inotify_watches_exceeded", "needed": 12000, "limit": 8192},
        )

        expected = (
            tr("notif.warn_inotify_watches_exceeded")
            .replace("{needed}", "12000")
            .replace("{limit}", "8192")
        )
        assert text == expected
        assert "{" not in text

    def test_an_incomplete_payload_yields_no_text(self):
        """A sentence with an unfilled placeholder would read as a template."""
        assert warning_text("path", "folder_missing", {"reason": "folder_missing"}) == ""
        # A first-use identity needs both the endpoint and its code.
        assert warning_text("server", "tofu_first_use", {"url": "srv:443"}) == ""

    def test_an_unknown_cause_yields_no_text(self):
        assert warning_text("watcher", "a_cause_from_the_future", {}) == ""

    def test_a_value_that_contains_braces_is_not_a_placeholder(self):
        """A folder name with braces must not read as an unfilled placeholder."""
        text = warning_text("path", "folder_missing", {"path": "/srv/{backup}/share"})

        assert "/srv/{backup}/share" in text

    def test_a_first_use_identity_names_the_endpoint_and_its_code(self):
        text = warning_text(
            "server",
            "tofu_first_use",
            {"reason": "tofu_first_use", "url": "srv:443", "fingerprint": "AB:CD"},
        )

        assert "srv:443" in text and "AB:CD" in text

    def test_a_peer_identity_uses_the_device_id(self):
        text = warning_text(
            "peer",
            "tofu_first_use",
            {"reason": "tofu_first_use", "peer_cid": "peer-1", "fingerprint": "AB:CD"},
        )

        assert "peer-1" in text and "AB:CD" in text

    def test_a_known_peer_is_named_next_to_its_id(self):
        facts = {"peer_cid": "peer-1", "peer_name": "<b>{fingerprint}</b>", "fingerprint": "AB:CD"}
        text = warning_text("peer", "tofu_first_use", facts)

        assert "‹b›{fingerprint}‹/b› · peer-1" in text and "AB:CD" in text

    def test_a_refused_mapping_names_the_port(self):
        text = warning_text("upnp", "upnp_refused", {"reason": "upnp_refused", "port": 51820})

        assert "51820" in text

    def test_counts_are_interpolated(self):
        text = warning_text("names", "invalid_names", {"reason": "invalid_names", "count": 4})

        assert "4" in text

    def test_the_text_is_localized(self):
        set_language("it")
        try:
            text = warning_text("network", "network_offline", {"reason": "network_offline"})
            expected = tr("notif.warn_network_offline")
        finally:
            set_language("en")

        assert text == expected
        assert text != ""


class TestRemedyText:
    """``remedy_text`` maps a warning's cause to localized, concrete advice."""

    @pytest.mark.parametrize(
        ("reason", "key"),
        [
            ("inotify_watches_exceeded", "notif.remedy_inotify_watches"),
            ("inotify_watches_near", "notif.remedy_inotify_watches"),
            ("inotify_instances", "notif.remedy_inotify_instances"),
            ("fd_exhaustion", "notif.remedy_fd_exhaustion"),
        ],
    )
    def test_each_known_watcher_cause_has_a_remedy(self, reason, key):
        assert remedy_text("watcher", {"reason": reason}) == tr(key)

    def test_the_numbers_are_appended_when_measured(self):
        text = remedy_text(
            "watcher",
            {"reason": "inotify_watches_exceeded", "needed": 12000, "limit": 8192},
        )

        assert text == (
            f"{tr('notif.remedy_inotify_watches')} "
            f"{tr('notif.remedy_numbers').format(needed=12000, limit=8192)}"
        )

    def test_a_partial_measurement_is_never_quoted(self):
        """One number alone would read as a wrong figure: omit the sentence."""
        text = remedy_text("watcher", {"reason": "inotify_watches_exceeded", "needed": 12000})

        assert text == tr("notif.remedy_inotify_watches")

    def test_an_unclassified_fallback_has_no_remedy(self):
        assert remedy_text("watcher", {"reason": "polling_fallback"}) == ""

    def test_a_transient_condition_has_no_remedy(self):
        assert remedy_text("scan", {"reason": "scan_unreadable"}) == ""

    def test_the_token_required_rendezvous_refusal_has_a_remedy(self):
        """A protected bucket refusal is actionable: the same shared password on
        every device, and the derived group key in the server's bucket line."""
        assert remedy_text("rendezvous", {"reason": "rendezvous_token_required"}) == tr(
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
        assert remedy_text("upnp", {"reason": "upnp_refused"}) == tr(
            "notif.remedy_upnp_unavailable"
        )

    def test_the_offline_host_has_a_remedy(self):
        """No network at all is the one cause the user checks on the device."""
        assert remedy_text("network", {"reason": "network_offline"}) == tr(
            "notif.remedy_network_offline"
        )

    def test_an_unanchored_group_has_a_remedy(self):
        """A group without a clock anchor needs a time source on the serving node."""
        assert remedy_text("clock", {"reason": "clock_unanchored"}) == tr(
            "notif.remedy_clock_unanchored"
        )

    def test_a_clock_step_needs_no_remedy(self):
        """The run re-anchored itself: prescribing an SNTP server would be wrong."""
        assert remedy_text("clock", {"reason": "clock_skew"}) == ""

    def test_the_clock_remedy_names_only_the_action(self):
        """The toast prints the remedy under the condition, so it must not restate it."""
        remedy = remedy_text("clock", {"reason": "clock_unanchored"})

        assert "resolve by content" not in remedy
        assert "SNTP" in remedy

    def test_an_untrusted_search_server_has_a_remedy(self):
        """An identity refusal must point at the trust list, not at the network."""
        assert remedy_text("rendezvous", {"reason": "rendezvous_untrusted"}) == tr(
            "notif.remedy_rendezvous_untrusted"
        )

    def test_a_vanished_marker_points_at_remount_or_reset(self):
        assert remedy_text("path", {"reason": "folder_marker_missing"}) == tr(
            "notif.remedy_folder_marker_missing"
        )

    def test_another_rendezvous_reason_has_no_remedy(self):
        assert remedy_text("rendezvous", {"reason": "rendezvous_unreachable"}) == ""

    def test_another_relay_reason_has_no_remedy(self):
        assert remedy_text("relay", {"reason": "direct_unavailable"}) == ""

    def test_another_subsystem_has_no_remedy(self):
        assert remedy_text("rendezvous", {"reason": "inotify_watches_exceeded"}) == ""

    def test_missing_details_are_tolerated(self):
        assert remedy_text("watcher", None) == ""

    def test_another_language_is_honoured(self):
        set_language("it")
        try:
            text = remedy_text("watcher", {"reason": "inotify_watches_exceeded"})
            expected = tr("notif.remedy_inotify_watches")
        finally:
            set_language("en")

        assert text == expected
