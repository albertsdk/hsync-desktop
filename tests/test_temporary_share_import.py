# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Temporary imports stage privately and publish only after a full copy."""

from __future__ import annotations

from pathlib import Path

import pytest

from hsync_desktop.file_panel.import_ops import ImportItem
from hsync_desktop.file_panel.workers import ImportWorker


def _worker(staging: Path) -> ImportWorker:
    worker = ImportWorker([], staging_dir=str(staging))
    worker._interrupted = False
    return worker


class TestStagedImport:
    def test_a_file_is_invisible_until_it_is_complete(self, tmp_path):
        src = tmp_path / "src.txt"
        src.write_bytes(b"payload")
        dest = tmp_path / "share" / "dst.txt"
        staging = tmp_path / "state" / "imports"
        worker = _worker(staging)
        worker._perform(ImportItem(str(src), str(dest), move=False))
        assert dest.read_bytes() == b"payload"
        assert list(staging.iterdir()) == []

    def test_a_directory_is_published_after_the_tree_is_copied(self, tmp_path):
        src = tmp_path / "tree"
        (src / "nested").mkdir(parents=True)
        (src / "nested" / "file.txt").write_bytes(b"tree")
        dest = tmp_path / "share" / "tree"
        staging = tmp_path / "state" / "imports"
        worker = _worker(staging)
        worker._perform(ImportItem(str(src), str(dest), move=False))
        assert (dest / "nested" / "file.txt").read_bytes() == b"tree"
        assert list(staging.iterdir()) == []

    def test_replacing_a_directory_keeps_it_until_the_new_tree_is_ready(self, tmp_path):
        src = tmp_path / "new"
        src.mkdir()
        (src / "new.txt").write_bytes(b"new")
        dest = tmp_path / "share" / "target"
        dest.mkdir(parents=True)
        (dest / "old.txt").write_bytes(b"old")
        staging = tmp_path / "state" / "imports"
        worker = _worker(staging)
        worker._perform(ImportItem(str(src), str(dest), move=False, replace=True))
        assert (dest / "new.txt").read_bytes() == b"new"
        assert not (dest / "old.txt").exists()

    def test_a_failed_copy_leaves_the_destination_untouched(self, tmp_path, monkeypatch):
        src = tmp_path / "src.txt"
        src.write_bytes(b"payload")
        dest = tmp_path / "share" / "dst.txt"
        dest.parent.mkdir()
        dest.write_bytes(b"original")
        staging = tmp_path / "state" / "imports"
        worker = _worker(staging)

        def boom(_item):
            raise OSError("disk full")

        monkeypatch.setattr(worker, "_copy_file", boom)
        with pytest.raises(OSError):
            worker._perform(ImportItem(str(src), str(dest), move=False, replace=True))
        assert dest.read_bytes() == b"original"
        assert list(staging.iterdir()) == []

    def test_a_cancelled_tree_leaves_no_partial_destination(self, tmp_path):
        src = tmp_path / "tree"
        src.mkdir()
        (src / "file.txt").write_bytes(b"data")
        dest = tmp_path / "share" / "tree"
        staging = tmp_path / "state" / "imports"
        worker = _worker(staging)
        worker._cancelled = True

        def cancelled_copy(_item):
            worker._interrupted = True

        worker._copy_directory = cancelled_copy  # type: ignore[method-assign]
        worker._perform(ImportItem(str(src), str(dest), move=False))
        assert not dest.exists()
        assert list(staging.iterdir()) == []
