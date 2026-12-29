# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Alberto Basso

"""No file operation started from the list may destroy data it did not replace."""

from __future__ import annotations

import os
import shutil

import pytest

from hsync_desktop.file_panel import transfer_table as tt
from hsync_desktop.file_panel.import_ops import ImportItem, validate_sources
from hsync_desktop.file_panel.models import FileTransfer, TransferStatus
from hsync_desktop.file_panel.panel import FilePanel
from hsync_desktop.file_panel.workers import ImportWorker
from hsync_desktop.i18n import tr


def _table(qtbot, base, *names):
    table = tt.FileTransferTable()
    qtbot.addWidget(table)
    table.set_base_directory(str(base))
    for name in names:
        table.add_transfer(
            FileTransfer(filepath=name, direction="↓", size=1, status=TransferStatus.SYNCED)
        )
    return table


@pytest.fixture
def dialogs(monkeypatch):
    """Answer yes to every confirmation and record the warnings."""
    warnings: list[str] = []
    monkeypatch.setattr(tt, "_confirm_dialog", lambda *_a, **_k: True)
    monkeypatch.setattr(tt.QMessageBox, "warning", lambda *a, **_k: warnings.append(a[2]))
    monkeypatch.setattr(tt.QMessageBox, "information", lambda *_a, **_k: None)
    return warnings


@pytest.mark.parametrize(
    ("name", "dest"),
    [("report.txt", "."), ("docs/", "."), ("docs/", "docs"), ("x/x/", ".")],
)
def test_copy_onto_or_around_itself_is_refused(qtbot, tmp_path, monkeypatch, dialogs, name, dest):
    (tmp_path / "report.txt").write_text("precious")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.txt").write_text("precious")
    (tmp_path / "x" / "x").mkdir(parents=True)
    (tmp_path / "x" / "x" / "a.txt").write_text("precious")
    table = _table(qtbot, tmp_path, name)
    monkeypatch.setattr(
        tt.QFileDialog, "getExistingDirectory", lambda *_a, **_k: str(tmp_path / dest)
    )

    table._copy_to_many([table._transfers[name]])

    source = tmp_path / name
    assert (source if source.is_file() else source / "a.txt").read_text() == "precious"
    assert dialogs


@pytest.mark.parametrize("move", [False, True])
def test_replace_keeps_the_old_data_until_the_new_is_complete(qtbot, tmp_path, monkeypatch, move):
    share = tmp_path / "share"
    (share / "data").mkdir(parents=True)
    (share / "data" / "old.txt").write_text("old")
    source = tmp_path / "in" / "data"
    source.mkdir(parents=True)
    (source / "new.txt").write_text("new")
    panel = FilePanel()
    qtbot.addWidget(panel)
    panel._current_directory = str(share)
    monkeypatch.setattr(panel, "_ask_conflict", lambda *_a: ("replace", False))

    items = panel._resolve_conflicts([str(source)], "", move)

    assert (share / "data" / "old.txt").read_text() == "old"
    worker = ImportWorker(items)
    worker.run()
    assert sorted(os.listdir(share)) == ["data"]
    assert os.listdir(share / "data") == ["new.txt"]
    assert source.exists() is not move


@pytest.mark.parametrize("how", ["failure", "cancel"])
def test_an_interrupted_replace_leaves_the_destination(tmp_path, monkeypatch, how):
    source = tmp_path / "src.bin"
    source.write_bytes(b"n" * (3 * 1024 * 1024))
    dest = tmp_path / "share" / "dst.bin"
    dest.parent.mkdir()
    dest.write_bytes(b"original")
    worker = ImportWorker([ImportItem(str(source), str(dest), move=False, replace=True)])

    def interrupt(*_a, **_k):
        raise OSError("disk full")

    if how == "failure":
        monkeypatch.setattr(shutil, "copystat", interrupt)
    else:
        # Cancelled while the file is being written, before it is published.
        monkeypatch.setattr(worker, "_set_phase", lambda _phase: worker.cancel())
    worker.run()

    assert dest.read_bytes() == b"original"
    assert os.listdir(dest.parent) == ["dst.bin"]


def test_an_item_never_overwrites_a_destination_it_was_not_told_to_replace(tmp_path):
    source = tmp_path / "a.txt"
    source.write_text("new")
    dest = tmp_path / "b.txt"
    dest.write_text("old")

    ImportWorker([ImportItem(str(source), str(dest), move=False)]).run()

    assert dest.read_text() == "old"


def test_a_drop_onto_an_ancestor_of_the_source_is_rejected(tmp_path):
    (tmp_path / "photos" / "photos").mkdir(parents=True)

    accepted, rejected = validate_sources(str(tmp_path), "", [str(tmp_path / "photos" / "photos")])

    assert accepted == []
    assert rejected


@pytest.mark.parametrize("target", ["b.txt", "full", "empty"])
def test_rename_never_replaces_an_existing_entry(qtbot, tmp_path, dialogs, target):
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.txt").write_text("b")
    (tmp_path / "empty").mkdir()
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "f").write_text("f")
    table = _table(qtbot, tmp_path, "a.txt")

    table._apply_rename(table._transfers["a.txt"], target)

    assert (tmp_path / "a.txt").read_text() == "a"
    assert (tmp_path / "b.txt").read_text() == "b"
    assert (tmp_path / "empty").is_dir()
    assert dialogs


def test_a_case_only_rename_is_allowed(qtbot, tmp_path, dialogs):
    (tmp_path / "a.txt").write_text("a")
    table = _table(qtbot, tmp_path, "a.txt")

    table._apply_rename(table._transfers["a.txt"], "A.txt")

    assert os.listdir(tmp_path) == ["A.txt"]
    assert not dialogs


def test_the_rename_refusal_is_translated(qtbot, tmp_path, dialogs):
    from hsync_desktop.i18n import tr

    table = _table(qtbot, tmp_path, "a.txt")

    table._apply_rename(table._transfers["a.txt"], "../x")

    assert dialogs == [tr("ctx.rename_invalid")]


def test_copy_to_runs_on_the_import_worker_and_reports_the_result(qtbot, tmp_path, monkeypatch):
    import hsync_desktop.file_panel.panel as panel_module

    shown: list[str] = []
    monkeypatch.setattr(
        panel_module.QMessageBox, "information", lambda _p, _t, text: shown.append(text)
    )
    sources = [tmp_path / name for name in ("a.bin", "b.bin")]
    for source in sources:
        source.write_bytes(b"data")
    dest = tmp_path / "dest"
    dest.mkdir()
    panel = FilePanel()
    qtbot.addWidget(panel)

    panel._table.copy_requested.emit(
        [ImportItem(str(source), str(dest / source.name), False) for source in sources]
    )

    qtbot.waitUntil(lambda: not panel._importing)
    assert sorted(os.listdir(dest)) == ["a.bin", "b.bin"]
    assert shown == [tr("ctx.copy_many_done", 2)]
