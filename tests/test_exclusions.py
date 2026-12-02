# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the exclusion report (``hsync_desktop.file_panel.exclusions``).

The report must agree with the engine: same matcher, same verdicts, and the rule
that decided each one named.
"""

from hsync_common.ignore import ExclusionReason, IgnoreMatcher

from hsync_desktop.file_panel.exclusions import (
    rule_label,
    rule_label_parts,
    scan_exclusions,
)


def _matcher(folder, rules: str = "", *, extras: list[str] | None = None) -> IgnoreMatcher:
    if rules:
        (folder / ".hsyncignore").write_text(rules, encoding="utf-8")
    return IgnoreMatcher(str(folder), extras)


def _paths(report, *, kind: str | None = None) -> list[str]:
    """Every reported path, or only the ones one rule kind excluded."""
    return [
        entry.path
        for group in report.groups
        if kind is None or group.reason.kind == kind
        for entry in group.entries
    ]


class TestScanExclusions:
    def test_synced_entries_are_absent(self, tmp_path):
        (tmp_path / "keep.txt").write_text("keep")
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "nested.txt").write_text("nested")

        report = scan_exclusions(str(tmp_path), _matcher(tmp_path))

        assert report.is_empty
        assert report.entry_count == 0

    def test_names_the_rule_and_its_line(self, tmp_path):
        (tmp_path / "debug.log").write_text("log")
        (tmp_path / "notes.txt").write_text("notes")

        report = scan_exclusions(str(tmp_path), _matcher(tmp_path, "# logs\n*.log\n"))

        group = report.groups[0]
        assert (group.reason.kind, group.reason.pattern, group.reason.line) == (
            "hsyncignore",
            "*.log",
            2,
        )
        assert group.entries[0].path == "debug.log"

    def test_an_excluded_folder_is_not_walked(self, tmp_path):
        build = tmp_path / "build"
        build.mkdir()
        (build / "artifact.bin").write_text("x" * 5)

        report = scan_exclusions(str(tmp_path), _matcher(tmp_path, "build/\n"))

        # One row for the folder, none for its content: the subtree is excluded
        # with it, and walking it would report every file it holds.
        assert _paths(report, kind="hsyncignore") == ["build/"]
        group = next(g for g in report.groups if g.reason.kind == "hsyncignore")
        assert group.entries[0].is_dir
        assert group.file_bytes == 0

    def test_defaults_extras_and_internal_names_are_separate_groups(self, tmp_path):
        (tmp_path / "notes.private").write_text("x")
        (tmp_path / ".hsyncignore").write_text("")

        matcher = IgnoreMatcher(str(tmp_path), ["*.private"])
        report = scan_exclusions(str(tmp_path), matcher)

        kinds = {group.reason.kind: group.reason.pattern for group in report.groups}
        # `.hsyncignore` itself is engine-owned, and only the extra pattern
        # produced `notes.private`.
        assert kinds == {"internal": ".hsyncignore", "extra": "*.private"}

    def test_user_rules_lead_the_report(self, tmp_path):
        (tmp_path / "Thumbs.db").write_text("x")
        (tmp_path / "notes.txt").write_text("x")
        (tmp_path / "debug.log").write_text("x")

        report = scan_exclusions(str(tmp_path), _matcher(tmp_path, "*.log\n"))

        kinds = [group.reason.kind for group in report.groups if group.reason.kind != "internal"]
        assert kinds == ["hsyncignore", "default"]

    def test_entries_are_sorted_by_path(self, tmp_path):
        for name in ("b.log", "a.log", "c.log"):
            (tmp_path / name).write_text("x")

        report = scan_exclusions(str(tmp_path), _matcher(tmp_path, "*.log\n"))

        assert _paths(report, kind="hsyncignore") == ["a.log", "b.log", "c.log"]

    def test_totals_count_files_and_their_bytes(self, tmp_path):
        (tmp_path / "a.log").write_text("12345")
        (tmp_path / "b.log").write_text("123")

        report = scan_exclusions(str(tmp_path), _matcher(tmp_path, "*.log\n"))

        group = next(g for g in report.groups if g.reason.kind == "hsyncignore")
        assert group.count == 2
        assert group.file_bytes == 8
        # The totals also carry the engine's own files: the report answers
        # "what is not synchronised", not only "what my rules excluded". Its size
        # is the on-disk file (newlines may be more than one byte off POSIX).
        assert report.entry_count == 3
        assert report.file_bytes == 8 + (tmp_path / ".hsyncignore").stat().st_size

    def test_hsynckeep_is_not_reported(self, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        (empty / ".hsynckeep").write_text("")

        report = scan_exclusions(str(tmp_path), _matcher(tmp_path))

        # The engine synchronises the sentinel; only the file list hides it.
        assert report.is_empty

    def test_nested_paths_are_posix_and_relative(self, tmp_path):
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "debug.log").write_text("x")

        report = scan_exclusions(str(tmp_path), _matcher(tmp_path, "*.log\n"))

        assert _paths(report, kind="hsyncignore") == ["sub/debug.log"]

    def test_cancel_stops_the_walk(self, tmp_path):
        for index in range(3):
            folder = tmp_path / f"dir{index}"
            folder.mkdir()
            (folder / "debug.log").write_text("x")

        report = scan_exclusions(
            str(tmp_path), _matcher(tmp_path, "*.log\n"), should_cancel=lambda: True
        )

        assert report.cancelled
        assert report.is_empty

    def test_a_missing_folder_reports_nothing(self, tmp_path):
        report = scan_exclusions(str(tmp_path / "gone"), _matcher(tmp_path))

        assert report.is_empty
        assert not report.cancelled


class TestRuleLabelParts:
    """Only the pattern/name is the token the report bolds; the rest is plain."""

    def test_hsyncignore_token_is_the_pattern_and_prefix_has_the_line(self):
        reason = ExclusionReason("hsyncignore", "*.log", 4)

        prefix, token, suffix = rule_label_parts(reason)

        assert token == "*.log"
        assert "4" in prefix
        assert prefix + token + suffix == rule_label(reason)

    def test_every_kind_recomposes_to_the_plain_label(self):
        for reason in (
            ExclusionReason("hsyncignore", "*.log", 2),
            ExclusionReason("extra", "*.private"),
            ExclusionReason("default", "Thumbs.db"),
            ExclusionReason("internal", ".hsyncignore"),
        ):
            prefix, token, suffix = rule_label_parts(reason)
            assert token == reason.pattern
            assert prefix + token + suffix == rule_label(reason)
