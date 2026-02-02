# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for the ignore-rule writer (``hsync_desktop.settings.ignore_rules``).

The writer edits a file the user owns and the engine watches, so the
expectations here are about *not* damaging it: preserve everything else, toggle
instead of append, write once, and never rewrite what it cannot decode.
"""

import os
import stat

import pytest
from hsync_common.constants import HSYNCIGNORE_FILENAME
from hsync_common.ignore import IgnoreMatcher, literal_pattern

from hsync_desktop.settings.ignore_rules import RuleEdit, update_rules


def _ignore_file(folder):
    return folder / HSYNCIGNORE_FILENAME


class TestUpdateRules:
    def test_creates_the_file_with_the_rule(self, tmp_path):
        pattern = literal_pattern("debug.log")

        written = update_rules(tmp_path, [RuleEdit(pattern)])

        assert written == [pattern]
        assert _ignore_file(tmp_path).read_text(encoding="utf-8") == pattern + "\n"

    def test_keeps_the_existing_file_untouched(self, tmp_path):
        _ignore_file(tmp_path).write_text("# mine\n/build/\n*.log\n", encoding="utf-8")
        pattern = literal_pattern("notes.tmp")

        update_rules(tmp_path, [RuleEdit(pattern, negate=True)])

        text = _ignore_file(tmp_path).read_text(encoding="utf-8")
        assert text == f"# mine\n/build/\n*.log\n!{pattern}\n"

    def test_a_toggle_replaces_instead_of_stacking(self, tmp_path):
        pattern = literal_pattern("debug.log")
        update_rules(tmp_path, [RuleEdit(pattern)])
        update_rules(tmp_path, [RuleEdit(pattern, negate=True)])

        text = _ignore_file(tmp_path).read_text(encoding="utf-8")

        assert text == f"!{pattern}\n"
        assert text.splitlines() == [f"!{pattern}"]

    def test_an_agreed_edit_writes_nothing(self, tmp_path):
        pattern = literal_pattern("debug.log")
        update_rules(tmp_path, [RuleEdit(pattern)])
        before = _ignore_file(tmp_path).read_bytes()

        written = update_rules(tmp_path, [RuleEdit(pattern)])

        assert written == []
        assert _ignore_file(tmp_path).read_bytes() == before

    def test_a_batch_is_one_write_with_every_line(self, tmp_path):
        first = literal_pattern("a.log")
        second = literal_pattern("cache", is_dir=True)

        written = update_rules(tmp_path, [RuleEdit(first), RuleEdit(second)])

        assert written == [first, second]
        assert _ignore_file(tmp_path).read_text(encoding="utf-8") == f"{first}\n{second}\n"

    def test_duplicate_lines_land_once(self, tmp_path):
        pattern = literal_pattern("a.log")

        written = update_rules(tmp_path, [RuleEdit(pattern), RuleEdit(pattern)])

        assert written == [pattern]

    @pytest.mark.skipif(
        os.name != "posix", reason="POSIX file modes; Windows chmod only toggles read-only"
    )
    def test_the_file_mode_is_preserved(self, tmp_path):
        target = _ignore_file(tmp_path)
        target.write_text("*.log\n", encoding="utf-8")
        os.chmod(target, 0o640)

        update_rules(tmp_path, [RuleEdit(literal_pattern("notes.tmp"))])

        assert stat.S_IMODE(target.stat().st_mode) == 0o640

    def test_an_undecodable_file_is_refused_and_left_alone(self, tmp_path):
        target = _ignore_file(tmp_path)
        raw = b"*.log\n\xff\xfe not utf-8\n"
        target.write_bytes(raw)

        with pytest.raises(UnicodeDecodeError):
            update_rules(tmp_path, [RuleEdit(literal_pattern("notes.tmp"))])

        assert target.read_bytes() == raw

    def test_no_edits_do_not_create_the_file(self, tmp_path):
        assert update_rules(tmp_path, []) == []
        assert not _ignore_file(tmp_path).exists()

    def test_the_result_matches_what_the_engine_reads(self, tmp_path):
        target = "debug.log"
        pattern = literal_pattern(target)

        update_rules(tmp_path, [RuleEdit(pattern)])
        assert IgnoreMatcher(str(tmp_path)).matches(str(tmp_path / target)) is True

        update_rules(tmp_path, [RuleEdit(pattern, negate=True)])
        assert IgnoreMatcher(str(tmp_path)).matches(str(tmp_path / target)) is False
