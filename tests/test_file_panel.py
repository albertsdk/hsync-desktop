# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.file_panel module."""

import os
from time import time

import pytest
from hsync_common.format import format_bytes as _format_size
from hsync_common.format import format_duration
from hsync_common.ignore import IgnoreMatcher
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from hsync_desktop.file_panel import FileTransfer, TransferStatus, models
from hsync_desktop.file_panel.models import _NO_PROGRESS_STATUSES, STATUS_COLORS, STATUS_COLORS_DARK
from hsync_desktop.file_panel.transfer_table import FileTransferTable
from hsync_desktop.file_panel.utils import _FILE_TYPE_MAP, _classify_file
from hsync_desktop.i18n import tr
from tests._helpers import _contrast_ratio


def _cell(table, row, col, role=Qt.ItemDataRole.DisplayRole):
    """Read a rendered cell value from the table's model (model/view table)."""
    model = table.model()
    return model.data(model.index(row, col), role)


def _cell_text(table, row, col):
    return _cell(table, row, col, Qt.ItemDataRole.DisplayRole)


def _header_texts(table):
    """Localized horizontal header texts, as the view renders them."""
    model = table.model()
    return [model.headerData(i, Qt.Orientation.Horizontal) for i in range(model.columnCount())]


def _format_eta(seconds):
    """Adapter: file panel ETA uses the compact duration style."""
    return format_duration(seconds, style="compact")


class TestTransferStatus:
    """Test TransferStatus enum."""

    def test_all_status_values_exist(self):
        """All expected status values should exist."""
        assert TransferStatus.LOCAL.value == "local"
        assert TransferStatus.SYNCED.value == "synced"
        assert TransferStatus.TO_DOWNLOAD.value == "to_download"
        assert TransferStatus.TO_UPLOAD.value == "to_upload"
        assert TransferStatus.TO_DELETE.value == "to_delete"
        assert TransferStatus.DOWNLOADING.value == "downloading"
        assert TransferStatus.UPLOADING.value == "uploading"
        assert TransferStatus.TO_RENAME.value == "to_rename"
        assert TransferStatus.DELETED.value == "deleted"
        assert TransferStatus.QUEUED.value == "queued"
        assert TransferStatus.TRANSFERRING.value == "transferring"
        assert TransferStatus.COMPLETED.value == "completed"
        assert TransferStatus.ERROR.value == "error"


class TestFileTransfer:
    """Test FileTransfer dataclass."""

    def test_create_transfer(self):
        """Test creating a FileTransfer."""
        transfer = FileTransfer(
            filepath="test.txt",
            direction="↓",
            size=1024,
            bytes_transferred=512,
        )
        assert transfer.filepath == "test.txt"
        assert transfer.direction == "↓"
        assert transfer.size == 1024
        assert transfer.bytes_transferred == 512
        assert transfer.status == TransferStatus.QUEUED  # default

    def test_filename_property(self):
        """Test filename property."""
        transfer = FileTransfer(filepath="path/to/file.txt", direction="↓")
        assert transfer.filename == "file.txt"

    def test_filename_property_no_extension(self):
        """Test filename property with no extension."""
        transfer = FileTransfer(filepath="path/to/README", direction="↓")
        assert transfer.filename == "README"

    def test_path_property(self):
        """Test path property (parent directory)."""
        transfer = FileTransfer(filepath="path/to/file.txt", direction="↓")
        assert transfer.path == "path/to"

    def test_path_property_root_file(self):
        """Test path property for file at root."""
        transfer = FileTransfer(filepath="file.txt", direction="↓")
        assert transfer.path == ""

    def test_directory_trailing_separator_keeps_the_name_and_parent(self):
        """Directory rows end with "/": the name is the folder, not ""."""
        top = FileTransfer(filepath="sub/", direction="↓")
        assert top.filename == "sub"
        assert top.path == ""

        nested = FileTransfer(filepath="sub/dir/", direction="↓")
        assert nested.filename == "dir"
        assert nested.path == "sub"

    def test_remaining_property(self):
        """Test remaining bytes calculation."""
        transfer = FileTransfer(
            filepath="test.txt",
            direction="↓",
            size=1000,
            bytes_transferred=300,
        )
        assert transfer.remaining == 700

    def test_remaining_property_complete(self):
        """Test remaining when complete."""
        transfer = FileTransfer(
            filepath="test.txt",
            direction="↓",
            size=1000,
            bytes_transferred=1000,
        )
        assert transfer.remaining == 0

    def test_eta_seconds_active_download(self):
        """ETA follows the sampled rate while a download is in progress."""
        transfer = FileTransfer(filepath="test.txt", direction="↓", size=1000)
        transfer.start_transfer("↓", now=100.0)
        transfer.note_progress(0, now=100.0)
        transfer.note_progress(50, now=100.5)  # 50 B over 0.5 s → 100 B/s

        eta = transfer.eta_seconds
        assert eta is not None
        assert 8 <= eta <= 12  # 950 B left at 100 B/s

    def test_eta_seconds_none_when_inactive_or_no_progress(self):
        """ETA is None for a non-active status or before any progress."""
        queued = FileTransfer(
            filepath="test.txt",
            direction="↓",
            size=1000,
            bytes_transferred=500,
            status=TransferStatus.QUEUED,
        )
        assert queued.eta_seconds is None
        uploading = FileTransfer(
            filepath="test.txt",
            direction="↑",
            size=1000,
            status=TransferStatus.UPLOADING,
        )
        assert uploading.eta_seconds is None


class TestFormatSize:
    """Test _format_size function."""

    def test_bytes(self):
        """Test bytes formatting."""
        assert _format_size(0) == "0 B"
        assert _format_size(100) == "100 B"
        assert _format_size(512) == "512 B"

    def test_kilobytes(self):
        """Test kilobytes formatting."""
        assert _format_size(1024) == "1.0 KB"
        assert _format_size(1536) == "1.5 KB"
        assert _format_size(10240) == "10.0 KB"

    def test_megabytes(self):
        """Test megabytes formatting."""
        assert _format_size(1048576) == "1.0 MB"
        assert _format_size(1572864) == "1.5 MB"

    def test_gigabytes(self):
        """Test gigabytes formatting."""
        assert _format_size(1073741824) == "1.0 GB"

    def test_terabytes(self):
        """Test terabytes formatting."""
        assert _format_size(1099511627776) == "1.0 TB"


class TestFormatEta:
    """Test _format_eta function."""

    def test_none_input(self):
        """Test None input returns empty string."""
        assert _format_eta(None) == ""

    def test_seconds_only(self):
        """Test seconds only."""
        assert _format_eta(30) == "30s"
        assert _format_eta(59) == "59s"

    def test_minutes_and_seconds(self):
        """Test minutes and seconds."""
        assert _format_eta(60) == "1m 0s"
        assert _format_eta(90) == "1m 30s"
        assert _format_eta(125) == "2m 5s"

    def test_hours_and_minutes(self):
        """Test hours and minutes."""
        assert _format_eta(3600) == "1h 0m"
        assert _format_eta(3660) == "1h 1m"
        assert _format_eta(7200) == "2h 0m"


class TestClassifyFile:
    """Test _classify_file function."""

    def test_image_files(self):
        """Test image file classification."""
        icon, key = _classify_file("photo.jpg")
        assert icon == "image-x-generic"
        assert key == "ftype.image"

        icon, key = _classify_file("photo.png")
        assert icon == "image-x-generic"

        icon, key = _classify_file("photo.jpeg")
        assert icon == "image-x-generic"

    def test_audio_files(self):
        """Test audio file classification."""
        icon, key = _classify_file("song.mp3")
        assert icon == "audio-x-generic"
        assert key == "ftype.audio"

    def test_video_files(self):
        """Test video file classification."""
        icon, key = _classify_file("video.mp4")
        assert icon == "video-x-generic"
        assert key == "ftype.video"

    def test_document_files(self):
        """Test document file classification."""
        icon, key = _classify_file("doc.pdf")
        assert icon == "x-office-document"
        assert key == "ftype.document"

    def test_spreadsheet_files(self):
        """Test spreadsheet file classification."""
        icon, key = _classify_file("data.xlsx")
        assert icon == "x-office-spreadsheet"
        assert key == "ftype.spreadsheet"

    def test_presentation_files(self):
        """Test presentation file classification."""
        icon, key = _classify_file("presentation.pptx")
        assert icon == "x-office-presentation"
        assert key == "ftype.presentation"

    def test_archive_files(self):
        """Test archive file classification."""
        icon, key = _classify_file("archive.zip")
        assert icon == "package-x-generic"
        assert key == "ftype.archive"

    def test_code_files(self):
        """Test code file classification."""
        icon, key = _classify_file("script.py")
        assert icon == "text-x-script"
        assert key == "ftype.code"

        icon, key = _classify_file("app.js")
        assert icon == "text-x-script"

    def test_executable_files(self):
        """Test executable file classification."""
        icon, key = _classify_file("program.exe")
        assert icon == "application-x-executable"
        assert key == "ftype.executable"

    def test_certificate_files(self):
        """Test certificate/key file classification."""
        icon, key = _classify_file("key.pem")
        assert icon == "application-certificate"
        assert key == "ftype.key"

    def test_font_files(self):
        """Test font file classification."""
        icon, key = _classify_file("font.ttf")
        assert icon == "font-x-generic"
        assert key == "ftype.font"

    def test_directory(self):
        """Test directory classification."""
        icon, key = _classify_file("folder/")
        assert icon == "folder"
        assert key == "ftype.folder"

    def test_unknown_extension(self):
        """Test unknown extension defaults to generic."""
        icon, key = _classify_file("file.xyz123")
        assert icon == "text-x-generic"
        assert key == "ftype.other"

    def test_no_extension(self):
        """Test file without extension."""
        icon, key = _classify_file("Makefile")
        assert icon == "text-x-generic"


class TestStatusColors:
    """Test STATUS_COLORS dictionary."""

    def test_all_statuses_have_colors(self):
        """All transfer statuses should have colors defined."""
        for status in TransferStatus:
            assert status in STATUS_COLORS, f"Missing color for {status}"

    def test_colors_are_qcolor(self):
        """All status colors should be QColor objects."""
        from PySide6.QtGui import QColor

        for _status, color in STATUS_COLORS.items():
            assert isinstance(color, QColor)

    def test_dark_palette_covers_the_same_statuses(self):
        """The dark-theme palette defines exactly the light-theme statuses."""
        from hsync_desktop.file_panel.models import STATUS_COLORS_DARK

        assert set(STATUS_COLORS_DARK) == set(STATUS_COLORS)

    @pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
    def test_status_text_is_readable_on_every_row_background(self, dark):
        """Each coloured status reaches WCAG AA (4.5:1) on plain and alternate rows.

        Every desktop look is checked: the rows take its view colours. Excluded
        and direction-blocked rows are greyed on purpose, like inactive
        controls, and are not held to the text threshold.
        """
        from hsync_desktop.file_panel.models import STATUS_COLORS_DARK
        from tests._helpers import _every_desktop_surfaces

        colours = STATUS_COLORS_DARK if dark else STATUS_COLORS
        backgrounds = [
            QColor(colour)
            for surfaces in _every_desktop_surfaces(dark).values()
            for colour in (surfaces.view, surfaces.view_alt)
        ]
        muted = {
            TransferStatus.EXCLUDED,
            TransferStatus.TO_DOWNLOAD_BLOCKED,
            TransferStatus.TO_UPLOAD_BLOCKED,
        }
        for status, colour in colours.items():
            if status in muted:
                continue
            for background in backgrounds:
                ratio = _contrast_ratio(colour, background)
                assert ratio >= 4.5, (
                    f"{status.name} {colour.name()} on {background.name()}: {ratio:.2f}"
                )


class TestNoProgressStatuses:
    """Test _NO_PROGRESS_STATUSES set."""

    def test_is_set(self):
        """Should be a set."""
        assert isinstance(_NO_PROGRESS_STATUSES, set)

    def test_contains_expected_statuses(self):
        """Should contain statuses that don't show progress."""
        assert TransferStatus.LOCAL in _NO_PROGRESS_STATUSES
        assert TransferStatus.SYNCED in _NO_PROGRESS_STATUSES
        assert TransferStatus.COMPLETED in _NO_PROGRESS_STATUSES
        assert TransferStatus.TO_DELETE in _NO_PROGRESS_STATUSES
        assert TransferStatus.TO_RENAME in _NO_PROGRESS_STATUSES
        assert TransferStatus.DELETED in _NO_PROGRESS_STATUSES
        assert TransferStatus.ERROR in _NO_PROGRESS_STATUSES


class TestFileTypeMap:
    """Test _FILE_TYPE_MAP dictionary."""

    def test_map_not_empty(self):
        """Map should contain entries."""
        assert len(_FILE_TYPE_MAP) > 0

    def test_extensions_lowercase(self):
        """All extensions in map should be lowercase."""
        for ext in _FILE_TYPE_MAP:
            assert ext == ext.lower(), f"Extension {ext} is not lowercase"

    def test_values_are_tuples(self):
        """All values should be tuples of (icon_name, translation_key)."""
        for ext, value in _FILE_TYPE_MAP.items():
            assert isinstance(value, tuple), f"Value for {ext} is not a tuple"
            assert len(value) == 2, f"Value for {ext} is not a pair"
            assert isinstance(value[0], str), f"Icon name for {ext} is not a string"
            assert isinstance(value[1], str), f"Translation key for {ext} is not a string"


class TestFileContextMenu:
    """Right-click actions: ``Open`` navigates into folders (instead of launching
    the OS file manager); a containing-folder entry reveals the entry."""

    @staticmethod
    def _entry(filepath: str) -> FileTransfer:
        return FileTransfer(filepath=filepath, direction="—", size=0, status=TransferStatus.LOCAL)

    @staticmethod
    def _table(qtbot, monkeypatch, opened):
        class _FakeQDS:
            @staticmethod
            def openUrl(url):
                opened.append(url.toLocalFile())
                return True

        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.widgets import open_path

        monkeypatch.setattr(open_path, "QDesktopServices", _FakeQDS)
        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        return table

    def test_open_folder_navigates_into_it(self, qtbot, monkeypatch):
        opened: list[str] = []
        table = self._table(qtbot, monkeypatch, opened)
        navigated: list[str] = []
        monkeypatch.setattr(table, "navigate_to", lambda path: navigated.append(path))

        table._ctx_open(self._entry("sub/"))

        assert navigated == ["sub/"]
        assert opened == []

    def test_open_file_warns_when_the_desktop_refuses(self, qtbot, monkeypatch):
        from hsync_desktop.widgets import open_path

        table = self._table(qtbot, monkeypatch, [])
        monkeypatch.setattr(open_path.QDesktopServices, "openUrl", staticmethod(lambda url: False))
        warnings: list[str] = []
        monkeypatch.setattr(
            open_path.QMessageBox, "warning", lambda *args: warnings.append(args[2])
        )

        table._ctx_open(self._entry("sub/f.txt"))
        table._ctx_open_containing(self._entry("sub/f.txt"))

        # The message shows the path in the host's own notation.
        assert [w.rsplit(": ", 1)[-1] for w in warnings] == [
            os.path.normpath("/base/sub/f.txt"),
            os.path.normpath("/base/sub"),
        ]

    def test_open_file_uses_the_default_app(self, qtbot, monkeypatch):
        opened: list[str] = []
        table = self._table(qtbot, monkeypatch, opened)

        table._ctx_open(self._entry("sub/f.txt"))

        assert opened == ["/base/sub/f.txt"]

    def test_open_containing_reveals_the_parent_directory(self, qtbot, monkeypatch):
        opened: list[str] = []
        table = self._table(qtbot, monkeypatch, opened)

        table._ctx_open_containing(self._entry("sub/"))
        table._ctx_open_containing(self._entry("sub/f.txt"))

        assert opened == ["/base", "/base/sub"]


class TestColumnHeaderRetranslation:
    """Column headers follow the language: they are re-applied on change."""

    def test_retranslate_reapplies_localized_headers(self, qtbot, monkeypatch):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        monkeypatch.setattr(tt, "tr", lambda key: f"IT:{key}")

        table.retranslate()

        expected = [f"IT:{key}" if key else "" for key in tt._COLUMN_KEYS]
        actual = _header_texts(table)
        assert actual == expected


class TestHeaderWidthsFitTheirLabels:
    """A centred header clips on both sides unless its section fits the label.

    Interactive columns start at the style default, and a persisted layout or a
    translation can leave a section narrower than its own header text.
    """

    @staticmethod
    def _assert_readable(table):
        from hsync_desktop.file_panel import transfer_table as tt

        header = table.horizontalHeader()
        for col in range(table.model().columnCount()):
            if col == tt.COL_NAME or header.isSectionHidden(col):
                continue
            assert header.sectionSize(col) >= header.sectionSizeHint(col), (
                f"column {col} is narrower than its own header label"
            )

    def test_a_new_table_fits_every_header(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.show()
        qtbot.waitExposed(table)

        self._assert_readable(table)

    def test_a_saved_narrow_layout_is_widened(self, qtbot, monkeypatch, tmp_path):
        """A layout persisted before the label grew must not clip the header."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        first = tt.FileTransferTable()
        qtbot.addWidget(first)
        first.horizontalHeader().resizeSection(tt.COL_ETA, 60)
        first._save_header_state()

        second = tt.FileTransferTable()
        qtbot.addWidget(second)
        second.show()
        qtbot.waitExposed(second)

        self._assert_readable(second)

    def test_showing_a_hidden_column_keeps_its_header_readable(self, qtbot, monkeypatch, tmp_path):
        """A hidden section keeps its old width; showing it must not clip the label."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        first = tt.FileTransferTable()
        qtbot.addWidget(first)
        first._toggle_column(tt.COL_SPEED, True)
        first.horizontalHeader().resizeSection(tt.COL_SPEED, 60)
        first._toggle_column(tt.COL_SPEED, False)
        first._save_header_state()

        second = tt.FileTransferTable()
        qtbot.addWidget(second)
        second.show()
        qtbot.waitExposed(second)
        second._toggle_column(tt.COL_SPEED, True)
        qtbot.wait(10)

        header = second.horizontalHeader()
        assert (
            header.sectionSize(tt.COL_SPEED) >= header.sectionSizeFromContents(tt.COL_SPEED).width()
        )
        self._assert_readable(second)

    def test_a_language_change_keeps_the_headers_readable(self, qtbot, monkeypatch):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.show()
        qtbot.waitExposed(table)
        # A longer label than any shipped translation: the sections must grow.
        monkeypatch.setattr(tt, "tr", lambda key: f"Testo molto più lungo per {key}")

        table.retranslate()

        self._assert_readable(table)


class TestRenameKeepsTheMtime:
    """Renaming a row must not drop its modification date."""

    @staticmethod
    def _table_with(qtbot, filepath: str, mtime: float):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.add_transfer(
            FileTransfer(
                filepath=filepath,
                direction="⇄",
                size=10,
                status=TransferStatus.SYNCED,
                mtime=mtime,
            )
        )
        return table

    def test_keeps_the_previous_mtime_when_the_read_is_empty(self, qtbot):
        table = self._table_with(qtbot, "old.txt", 1234.0)

        table.rename_file("old.txt", "new.txt", mtime=0.0)

        assert "old.txt" not in table._transfers
        assert table._transfers["new.txt"].mtime == 1234.0

    def test_uses_the_provided_mtime_when_given(self, qtbot):
        table = self._table_with(qtbot, "old.txt", 1.0)

        table.rename_file("old.txt", "new.txt", mtime=999.0)

        assert table._transfers["new.txt"].mtime == 999.0

    def test_the_renamed_row_is_synced(self, qtbot):
        """A rename is a synced path, not a fresh local file."""
        table = self._table_with(qtbot, "old.txt", 1.0)

        table.rename_file("old.txt", "new.txt", mtime=1.0)

        assert table._transfers["new.txt"].status is TransferStatus.SYNCED


class TestContentColumnWidths:
    """Status and Modified values arriving after the widths were fitted are not elided."""

    @staticmethod
    def _local_table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.add_transfer(
            FileTransfer(filepath="a.txt", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.refresh_view()
        table._size_columns_to_contents()
        return table

    def test_a_later_classification_fits_the_fitted_column(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        # Fitted while every row still read "Local".
        table = self._local_table(qtbot)

        table.update_file_status("a.txt", "to_download", 1, 0.0)
        table.refresh_view()

        text = _cell_text(table, 0, tt.COL_STATUS)
        assert text == tr("detail.to_download")
        width = table.horizontalHeader().sectionSize(tt.COL_STATUS)
        assert width >= table.fontMetrics().horizontalAdvance(text) + 8

    def test_a_synced_row_while_not_connected_fits(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        # The table starts disconnected, as at every launch.
        table = self._local_table(qtbot)

        table.update_file_status("a.txt", "synced", 1, 0.0)
        table.refresh_view()

        text = _cell_text(table, 0, tt.COL_STATUS)
        assert text == tr("detail.synced_stale")
        width = table.horizontalHeader().sectionSize(tt.COL_STATUS)
        assert width >= table.fontMetrics().horizontalAdvance(text) + 8

    def test_each_header_is_aligned_like_its_values(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._local_table(qtbot)
        model = table.model()
        horizontal = Qt.AlignmentFlag.AlignHorizontal_Mask
        for col in range(model.columnCount()):
            header = model.headerData(
                col, Qt.Orientation.Horizontal, Qt.ItemDataRole.TextAlignmentRole
            )
            cell = model.data(model.index(0, col), Qt.ItemDataRole.TextAlignmentRole)
            if col == tt.COL_PROGRESS:
                # A bar across the cell: the title is centred over it.
                expected = Qt.AlignmentFlag.AlignHCenter
            else:
                expected = Qt.AlignmentFlag(cell or Qt.AlignmentFlag.AlignLeft) & horizontal
            assert Qt.AlignmentFlag(header) & horizontal == expected, col

    def test_a_larger_font_keeps_the_modified_time_readable(self, qtbot):
        from PySide6.QtGui import QFont

        from hsync_desktop.date_format import format_mtime
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._local_table(qtbot)
        bigger = QFont(table.font())
        bigger.setPointSizeF(table.font().pointSizeF() * 1.6)
        table.setFont(bigger)

        table._ensure_readable_headers()

        today = format_mtime(time())
        width = table.horizontalHeader().sectionSize(tt.COL_MODIFIED)
        assert width >= table.fontMetrics().horizontalAdvance(today) + 8

    def test_a_status_cell_names_its_full_status_on_hover(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._local_table(qtbot)
        table.update_file_status("a.txt", "to_download", 1, 0.0)
        table.refresh_view()

        tip = _cell(table, 0, tt.COL_STATUS, Qt.ItemDataRole.ToolTipRole)
        assert tip == tr("detail.to_download")
        # Other cells of a file row stay quiet.
        assert _cell(table, 0, tt.COL_SIZE, Qt.ItemDataRole.ToolTipRole) is None


class TestLocalRowColour:
    """A "Local" row is grey only while a connection can compare it."""

    @staticmethod
    def _table_with_local(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.add_transfer(
            FileTransfer(
                filepath="a.txt",
                direction="—",
                size=1,
                status=TransferStatus.LOCAL,
            )
        )
        table.refresh_view()
        return table

    def test_idle_uses_the_default_text_colour(self, qtbot):
        from PySide6.QtGui import QPalette

        table = self._table_with_local(qtbot)

        colour = _cell(table, 0, 0, Qt.ItemDataRole.ForegroundRole)

        assert colour == table.palette().color(QPalette.ColorRole.Text)

    def test_connected_uses_the_local_grey(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table_with_local(qtbot)

        table.set_connected(True)

        colour = _cell(table, 0, tt.COL_STATUS, Qt.ItemDataRole.ForegroundRole)
        assert colour in (
            STATUS_COLORS[TransferStatus.LOCAL],
            STATUS_COLORS_DARK[TransferStatus.LOCAL],
        )

    def test_only_the_status_cell_carries_the_status_colour(self, qtbot):
        from PySide6.QtGui import QPalette

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table_with_local(qtbot)
        table.set_connected(True)

        text = table.palette().color(QPalette.ColorRole.Text)
        for col in (tt.COL_NAME, tt.COL_SIZE, tt.COL_MODIFIED):
            assert _cell(table, 0, col, Qt.ItemDataRole.ForegroundRole) == text

    def test_disconnecting_restores_the_default_colour(self, qtbot):
        from PySide6.QtGui import QPalette

        table = self._table_with_local(qtbot)
        table.set_connected(True)

        table.set_connected(False)

        colour = _cell(table, 0, 0, Qt.ItemDataRole.ForegroundRole)
        assert colour == table.palette().color(QPalette.ColorRole.Text)


class TestRestoredView:
    """A scoped Send/Receive reload keeps the user's folder and row."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        for filepath in ("sub/a.txt", "sub/b.txt", "top.txt"):
            table.add_transfer(
                FileTransfer(
                    filepath=filepath,
                    direction="—",
                    size=1,
                    status=TransferStatus.LOCAL,
                )
            )
        return table

    def test_restore_reopens_the_folder_and_selects_the_row(self, qtbot):
        table = self._table(qtbot)

        table.restore_view("sub", "b.txt")

        assert table.current_path == "sub"
        assert table._last_selected_row == table._row_index["b.txt"]

    def test_the_selection_survives_status_refreshes(self, qtbot):
        table = self._table(qtbot)
        table.restore_view("sub", "b.txt")

        table.refresh_view()

        assert table._last_selected_row == table._row_index["b.txt"]

    def test_a_row_that_appears_later_is_selected(self, qtbot):
        table = self._table(qtbot)
        table.restore_view("sub", "later.txt")

        table.add_transfer(
            FileTransfer(
                filepath="sub/later.txt",
                direction="—",
                size=1,
                status=TransferStatus.LOCAL,
            )
        )

        assert table._last_selected_row == table._row_index["later.txt"]

    def test_user_navigation_clears_the_restored_selection(self, qtbot):
        table = self._table(qtbot)
        table.restore_view("sub", "b.txt")

        table.navigate_to("")
        table.refresh_view()

        assert table._last_selected_row == -1


class TestNavigationDuringSync:
    """Folders stay navigable while an active sync rebuilds the table."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        for filepath in ("sub/a.txt", "sub/b.txt", "top.txt"):
            table.add_transfer(
                FileTransfer(
                    filepath=filepath,
                    direction="—",
                    size=1,
                    status=TransferStatus.LOCAL,
                )
            )
        table.refresh_view()
        return table

    def test_enter_opens_the_selected_folder(self, qtbot):
        from PySide6.QtCore import Qt

        table = self._table(qtbot)
        table.setCurrentIndex(table.model().index(table._row_index["sub"], 0))

        qtbot.keyClick(table, Qt.Key.Key_Return)

        assert table.current_path == "sub"

    def test_a_pending_click_defers_the_rebuild(self, qtbot):
        """A rebuild between the two clicks of a double-click would break it."""
        table = self._table(qtbot)
        table._click_timer.start()
        table._refresh_pending = True

        table._do_refresh_view()

        assert table._refresh_pending is True

        table._click_timer.stop()
        table._do_refresh_view()
        assert table._refresh_pending is False


class TestTableTypography:
    """The file table follows the global UI font scale."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def test_the_table_follows_the_ui_font(self, qtbot, monkeypatch):
        from hsync_desktop import fonts

        probe = fonts.ui_font()
        probe.setPointSizeF(12.0)
        monkeypatch.setattr(fonts, "_ui_font", probe)

        table = self._table(qtbot)

        assert table.font().pointSizeF() == pytest.approx(12.0)
        assert table.horizontalHeader().font().pointSizeF() == pytest.approx(12.0)

    def test_rows_keep_a_comfortable_height(self, qtbot):
        from hsync_desktop.fonts import _MIN_TABLE_ROW_HEIGHT

        table = self._table(qtbot)

        assert table.verticalHeader().defaultSectionSize() >= _MIN_TABLE_ROW_HEIGHT


class TestOptionalColumns:
    """Operation, the live metrics and Type are opt-in; the rest is visible."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def test_optional_columns_start_hidden(self, qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        header = table.horizontalHeader()

        # The row icon conveys the type (and the operation); the two live metrics
        # only say something while a transfer runs (ETA needs samples).
        assert header.isSectionHidden(tt.COL_TYPE)
        assert header.isSectionHidden(tt.COL_ETA)
        assert header.isSectionHidden(tt.COL_SPEED)
        for col in (tt.COL_NAME, tt.COL_SIZE, tt.COL_MODIFIED, tt.COL_PROGRESS, tt.COL_STATUS):
            assert not header.isSectionHidden(col)

    def test_the_default_order_puts_the_metrics_after_the_name(self, qtbot, tmp_path, monkeypatch):
        """Identity first, then the row's data in the transfer-queue order."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        # A clean profile: an existing user layout (any order) must not decide it.
        store = QSettings(str(tmp_path / "order.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        header = table.horizontalHeader()

        order = [header.logicalIndex(i) for i in range(header.count())]

        assert order == [
            tt.COL_NAME,
            tt.COL_SIZE,
            tt.COL_TYPE,
            tt.COL_MODIFIED,
            tt.COL_PROGRESS,
            tt.COL_STATUS,
            tt.COL_ETA,
            tt.COL_SPEED,
        ]

    def test_the_name_cell_carries_the_row_icon(self, qtbot):
        """The icon is a decoration of the name cell, not a column of its own."""
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=10, status=TransferStatus.LOCAL)
        )
        model = table.model()

        name_icon = model.data(model.index(0, tt.COL_NAME), Qt.ItemDataRole.DecorationRole)

        assert name_icon is not None and not name_icon.isNull()
        # No unlabeled section is left: the icon column is gone.
        assert all(tt._COLUMN_KEYS)

    def test_headers_include_the_optional_columns(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)

        headers = _header_texts(table)
        assert len(headers) == len(tt._COLUMN_KEYS)
        assert "Speed" in headers
        assert "Operation" not in headers

    def test_a_downloading_row_reports_direction_and_speed(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        transfer = FileTransfer(filepath="a.bin", direction="↓", size=4096)
        transfer.start_transfer("↓", now=100.0)
        transfer.note_progress(0, now=100.0)
        transfer.note_progress(2048, now=101.0)
        table.add_transfer(transfer)

        assert table.row_operation(0) == "↓"
        assert _cell_text(table, 0, tt.COL_SPEED).endswith("/s")

    def test_a_completed_row_has_no_speed(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="↓", size=10, status=TransferStatus.COMPLETED)
        )

        assert _cell_text(table, 0, tt.COL_SPEED) == ""

    def test_a_plan_refresh_does_not_downgrade_an_in_flight_row(self, qtbot):
        """A comparison pass must not blank the ETA of a row that is uploading.

        ``master_status`` re-emits ``file_status`` with a ``to_upload`` state for
        every file on each pass; applied to the row being served it flipped it
        from UPLOADING to TO_UPLOAD, which hides the ETA (it needs an in-flight
        status) while the progress bar keeps rendering.
        """
        table = self._table(qtbot)
        transfer = FileTransfer(filepath="big.bin", direction="↑", size=1_000_000)
        # Live timestamps: a row only tolerates a plan refresh while its last
        # sample is recent, so a synthetic past clock would read as stale.
        t0 = time()
        transfer.start_transfer("↑", now=t0)
        transfer.note_progress(0, now=t0)
        transfer.note_progress(500_000, now=t0 + 1.0)
        table.add_transfer(transfer)
        assert transfer.eta_seconds is not None

        table.update_file_status("big.bin", "to_upload", size=1_000_000)

        row = table._transfers["big.bin"]
        assert row.status is TransferStatus.UPLOADING
        assert row.eta_seconds is not None
        # A terminal status still lands: only *planned* claims are ignored.
        table.update_file_status("big.bin", "synced", size=1_000_000)
        assert table._transfers["big.bin"].status is TransferStatus.SYNCED

    def test_folder_tooltip_lists_the_planned_operations(self, qtbot):
        """A folder aggregates mixed actions: its tooltip spells them out."""
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(
                filepath="dir/a.bin", direction="↑", size=10, status=TransferStatus.TO_UPLOAD
            )
        )
        table.add_transfer(
            FileTransfer(
                filepath="dir/b.bin", direction="↓", size=10, status=TransferStatus.TO_DOWNLOAD
            )
        )
        table.add_transfer(
            FileTransfer(
                filepath="dir/c.bin", direction="↑", size=10, status=TransferStatus.TO_UPLOAD
            )
        )
        table.refresh_view()

        tooltip = _cell(table, 0, tt.COL_NAME, Qt.ItemDataRole.ToolTipRole)
        assert f"{tr('detail.to_upload')}: 2" in tooltip
        assert f"{tr('detail.to_download')}: 1" in tooltip

    def test_a_nested_folder_verdict_does_not_reach_its_parent(self, qtbot):
        """A folder is described by its children, not by its own stale verdict.

        A comparison can store a pending verdict on a folder that was empty when
        it was read (a copy fills it a moment later). Aggregating that row into
        its parent made every ancestor read "To sync" with all of its files
        synced.
        """
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        table.set_connected(True)
        for filepath, status in (
            ("album/", TransferStatus.TO_DOWNLOAD),
            ("album/track.txt", TransferStatus.SYNCED),
            ("album/sub/", TransferStatus.TO_DOWNLOAD),
            ("album/sub/deep.txt", TransferStatus.SYNCED),
        ):
            table.add_transfer(
                FileTransfer(filepath=filepath, direction="—", size=10, status=status)
            )
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_STATUS) == tr("folder.status.synced")

    def test_an_empty_folder_verdict_still_reaches_its_parent(self, qtbot):
        """A leaf folder has no children: its own verdict is the only one."""
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        table.set_connected(True)
        for filepath, status in (
            ("album/", TransferStatus.SYNCED),
            ("album/track.txt", TransferStatus.SYNCED),
            ("album/empty/", TransferStatus.TO_UPLOAD),
        ):
            table.add_transfer(
                FileTransfer(filepath=filepath, direction="—", size=10, status=status)
            )
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_STATUS) == tr("folder.status.to_sync")

    def test_folder_shows_the_aggregate_speed_of_its_children(self, qtbot):
        """The Speed column aggregates the in-flight children's rates."""
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        for name, transferred in (("dir/a.bin", 1_000), ("dir/b.bin", 2_000)):
            transfer = FileTransfer(filepath=name, direction="↑", size=10_000)
            transfer.start_transfer("↑", now=0.0)
            transfer.note_progress(0, now=0.0)
            transfer.note_progress(transferred, now=1.0)
            table.add_transfer(transfer)
        table.refresh_view()

        assert table._cached_items is not None
        folder = next(fd for name, _transfer, fd in table._cached_items if name == "dir")
        assert folder["speed"] == pytest.approx(3_000)
        assert _cell_text(table, 0, tt.COL_SPEED).endswith("/s")

    def test_share_totals_cover_planned_and_moving_rows_only(self, qtbot):
        """The share-wide "left" total sums the work rows across every folder."""
        table = self._table(qtbot)
        moving = FileTransfer(filepath="dir/a.bin", direction="↑", size=10_000)
        moving.start_transfer("↑", now=0.0)
        moving.note_progress(0, now=0.0)
        moving.note_progress(4_000, now=1.0)
        table.add_transfer(moving)
        for filepath, status in (
            ("other/b.bin", TransferStatus.TO_DOWNLOAD),
            ("other/c.bin", TransferStatus.SYNCED),
            ("other/d.bin", TransferStatus.TO_DELETE),
            ("other/", TransferStatus.TO_DOWNLOAD),
        ):
            table.add_transfer(
                FileTransfer(filepath=filepath, direction="—", size=500, status=status)
            )

        remaining, eta = table.pending_transfer_totals()

        assert remaining == 6_000 + 500
        # Before the share meter has measured, the moving rows' rate stands in.
        assert eta == pytest.approx(6_500 / 4_000)

    def test_visibility_is_persisted(self, qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        table = self._table(qtbot)
        table._toggle_column(tt.COL_SPEED, True)  # show Speed

        assert not table.horizontalHeader().isSectionHidden(tt.COL_SPEED)
        fresh = self._table(qtbot)
        assert not fresh.horizontalHeader().isSectionHidden(tt.COL_SPEED)
        # Untouched columns keep their default.
        assert fresh.horizontalHeader().isSectionHidden(tt.COL_TYPE)

    def test_showing_both_optional_columns_is_persisted(self, qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        table = self._table(qtbot)
        table._toggle_column(tt.COL_SPEED, True)
        table._toggle_column(tt.COL_TYPE, True)

        fresh = self._table(qtbot)
        assert not fresh.horizontalHeader().isSectionHidden(tt.COL_SPEED)
        assert not fresh.horizontalHeader().isSectionHidden(tt.COL_TYPE)

    def test_restored_selection_is_correct_under_a_column_sort(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        table.add_transfer(
            FileTransfer(filepath="a.txt", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.add_transfer(
            FileTransfer(filepath="m.txt", direction="—", size=99, status=TransferStatus.LOCAL)
        )
        table.sortByColumn(tt.COL_SIZE, Qt.SortOrder.DescendingOrder)

        table.restore_view("", "a.txt")

        assert table._last_selected_row >= 0
        assert _cell_text(table, table._last_selected_row, tt.COL_NAME) == "a.txt"


class TestColumnSorting:
    """Header sorting orders by value, never by the rendered text."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    @staticmethod
    def _names(table):
        return [_cell_text(table, row, 0) for row in range(table.model().rowCount())]

    def test_the_progress_column_sorts_by_value(self, qtbot):
        """The bar is drawn from UserRole, so every display text is empty.

        A text sort (the old behaviour) compared "" with "" and never reordered.
        """
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(
                filepath="a.bin",
                direction="↓",
                size=100,
                bytes_transferred=80,
                status=TransferStatus.DOWNLOADING,
            )
        )
        table.add_transfer(
            FileTransfer(
                filepath="b.bin",
                direction="↓",
                size=100,
                bytes_transferred=20,
                status=TransferStatus.DOWNLOADING,
            )
        )

        table.sortByColumn(tt.COL_PROGRESS, Qt.SortOrder.AscendingOrder)
        assert self._names(table) == ["b.bin", "a.bin"]

        table.sortByColumn(tt.COL_PROGRESS, Qt.SortOrder.DescendingOrder)
        assert self._names(table) == ["a.bin", "b.bin"]

    def test_the_size_column_sorts_numerically(self, qtbot):
        """``10.0MB`` must not sort before ``9.5MB`` just because '1' < '9'."""
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(
                filepath="big.bin",
                direction="↑",
                size=10 * 1024 * 1024,
                status=TransferStatus.SYNCED,
            )
        )
        table.add_transfer(
            FileTransfer(
                filepath="small.bin",
                direction="↑",
                size=int(9.5 * 1024 * 1024),
                status=TransferStatus.SYNCED,
            )
        )

        table.sortByColumn(tt.COL_SIZE, Qt.SortOrder.AscendingOrder)

        assert self._names(table) == ["small.bin", "big.bin"]

    def test_the_modified_column_sorts_chronologically(self, qtbot):
        """The localized date string sorts alphabetically ("18 Feb" < "8 Feb")."""
        from datetime import datetime

        from hsync_desktop.file_panel import transfer_table as tt

        older = datetime(2024, 2, 8, 11, 0).timestamp()
        newer = datetime(2024, 2, 18, 9, 0).timestamp()
        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(
                filepath="a.bin",
                direction="—",
                size=1,
                status=TransferStatus.SYNCED,
                mtime=newer,
            )
        )
        table.add_transfer(
            FileTransfer(
                filepath="b.bin",
                direction="—",
                size=1,
                status=TransferStatus.SYNCED,
                mtime=older,
            )
        )

        table.sortByColumn(tt.COL_MODIFIED, Qt.SortOrder.AscendingOrder)

        assert self._names(table) == ["b.bin", "a.bin"]

    def test_text_columns_still_sort_as_text(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="zeta.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.add_transfer(
            FileTransfer(filepath="alpha.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        )

        table.sortByColumn(tt.COL_NAME, Qt.SortOrder.AscendingOrder)

        assert self._names(table) == ["alpha.bin", "zeta.bin"]


class TestDirectionColumn:
    """Direction is empty at rest and its operative glyphs are bold."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        return table

    def test_a_resting_file_has_no_direction_text(self, qtbot):

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="idle.bin", direction="—", size=10, status=TransferStatus.LOCAL)
        )

        assert table.row_operation(0) == ""

    def test_a_planned_operation_is_shown_in_bold(self, qtbot):

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="up.bin", direction="↑", size=10, status=TransferStatus.TO_UPLOAD)
        )

        assert table.row_operation(0) == "↑"
        assert table._model._direction_font.bold()

    def test_a_folder_has_no_direction(self, qtbot):

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(
                filepath="dir/a.bin", direction="↑", size=10, status=TransferStatus.TO_UPLOAD
            )
        )

        assert table.row_operation(0) == ""


class TestColumnResizing:
    """Data columns are user-resizable and their widths are persisted."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def test_data_columns_are_interactive(self, qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QHeaderView

        from hsync_desktop.file_panel import transfer_table as tt

        # Isolate QSettings: a persisted header blob (a machine's saved layout)
        # must not decide this test's outcome.
        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        table = self._table(qtbot)
        header = table.horizontalHeader()

        for col in (
            tt.COL_SIZE,
            tt.COL_TYPE,
            tt.COL_MODIFIED,
            tt.COL_PROGRESS,
            tt.COL_ETA,
            tt.COL_STATUS,
            tt.COL_SPEED,
        ):
            assert header.sectionResizeMode(col) is QHeaderView.ResizeMode.Interactive
        # Name is Fixed (not Stretch): its width is driven by _stretch_name_column
        # down to a readable floor, and the scrollbar reports the shortage.
        assert header.sectionResizeMode(tt.COL_NAME) is QHeaderView.ResizeMode.Fixed
        assert header.minimumSectionSize() == tt._MIN_COLUMN_WIDTH
        # Name leads the rows: it stays the first section whatever is dragged.
        assert header.isFirstSectionMovable() is False

    def test_a_saved_layout_cannot_reintroduce_stretch_name(self, qtbot, tmp_path, monkeypatch):
        """Regression: a blob saved when Name was ``Stretch`` must not restore it."""
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QHeaderView

        from hsync_desktop.file_panel import transfer_table as tt

        # Craft a blob that carries a Stretch Name section.
        source = self._table(qtbot)
        source.horizontalHeader().setSectionResizeMode(tt.COL_NAME, QHeaderView.ResizeMode.Stretch)
        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        store.setValue(
            tt.FileTransferTable._HEADER_STATE_SETTINGS_KEY,
            source.horizontalHeader().saveState(),
        )
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        fresh = self._table(qtbot)

        assert (
            fresh.horizontalHeader().sectionResizeMode(tt.COL_NAME) is QHeaderView.ResizeMode.Fixed
        )

    def test_a_user_width_is_persisted_and_restored(self, qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        table = self._table(qtbot)
        table.horizontalHeader().resizeSection(tt.COL_SIZE, 222)  # schedules the save
        table._state_save_timer.stop()
        table._save_header_state()

        fresh = self._table(qtbot)
        assert fresh.horizontalHeader().sectionSize(tt.COL_SIZE) == 222

    def test_a_saved_width_survives_the_first_populated_refresh(self, qtbot, tmp_path, monkeypatch):
        """A restored layout is not re-fitted to the content on startup.

        The first populated refresh used to fit the data columns, overwriting the
        widths restored from the saved state. The user's choice must win.
        """
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        def populate(table):
            table.add_transfer(
                FileTransfer(
                    filepath="a.bin", direction="↓", size=123, status=TransferStatus.SYNCED
                )
            )
            table.refresh_view()

        first = self._table(qtbot)
        populate(first)  # first run: the content fit seeds the default widths
        first.horizontalHeader().resizeSection(tt.COL_SIZE, 321)
        # Above the column's content floor in any font: the floor rightly wins
        # over a narrower saved width (Segoe UI's floor is past 222 px).
        status_width = first._content_floor(tt.COL_STATUS) + 40
        first.horizontalHeader().resizeSection(tt.COL_STATUS, status_width)
        first._state_save_timer.stop()
        first._save_header_state()

        fresh = self._table(qtbot)
        populate(fresh)  # a populated refresh must not clobber the restore

        assert fresh.horizontalHeader().sectionSize(tt.COL_SIZE) == 321
        assert fresh.horizontalHeader().sectionSize(tt.COL_STATUS) == status_width

    def test_a_drag_is_persisted_after_the_debounce(self, qtbot, tmp_path, monkeypatch):
        """The layout write is coalesced, but it must land once the drag settles."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)

        table.horizontalHeader().resizeSection(tt.COL_SIZE, 222)

        assert not store.value(tt.FileTransferTable._HEADER_STATE_SETTINGS_KEY)
        qtbot.waitUntil(
            lambda: bool(store.value(tt.FileTransferTable._HEADER_STATE_SETTINGS_KEY)),
            timeout=tt._STATE_SAVE_DELAY_MS * 5,
        )

    def test_a_drag_below_the_data_floor_is_clamped(self, qtbot, tmp_path, monkeypatch):
        """A dragged column never goes under the readable data floor."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        header = table.horizontalHeader()

        header.resizeSection(tt.COL_STATUS, 5)

        assert header.sectionSize(tt.COL_STATUS) == tt._MIN_COLUMN_WIDTH

    def test_a_widened_last_column_stays_reachable(self, qtbot, tmp_path, monkeypatch):
        """The horizontal range follows the header, so the final column can be
        resized again.

        Regression: with Qt's per-item scroll default the range keeps one step,
        so once the scrollbar sat at its end, widening the last column (Speed,
        shown last by default) left the added width past the viewport with no
        scroll able to reach it: the resize handle went out of reach and the
        column could not be narrowed again.
        """
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        table.resize(700, 400)
        table.show()
        qtbot.waitExposed(table)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="↓", size=10, status=TransferStatus.LOCAL)
        )
        table._toggle_column(tt.COL_SPEED, True)
        header = table.horizontalHeader()
        # Name at its floor and a wide data set: the header overflows the
        # viewport, which is what puts Speed at the far right.
        for col in (tt.COL_SIZE, tt.COL_MODIFIED, tt.COL_PROGRESS, tt.COL_STATUS):
            header.resizeSection(col, 120)
        assert header.sectionSize(tt.COL_NAME) == table.name_floor()
        assert header.length() > table.viewport().width(), "the layout must overflow"

        bar = table.horizontalScrollBar()
        bar.setValue(bar.maximum())  # the user is at the far right to reach Speed
        header.resizeSection(tt.COL_SPEED, header.sectionSize(tt.COL_SPEED) + 120)
        qtbot.wait(10)  # let Qt recompute the scroll range from the new length
        bar.setValue(bar.maximum())

        left = header.sectionViewportPosition(header.visualIndex(tt.COL_SPEED))
        assert left + header.sectionSize(tt.COL_SPEED) <= table.viewport().width(), (
            "the widened column cannot be scrolled into view"
        )

    def test_a_window_resize_does_not_persist_a_layout(self, qtbot, tmp_path, monkeypatch):
        """The stretch column follows the window: that is not the user's layout."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        table.resize(600, 300)
        table.show()
        qtbot.wait(5)

        table.resize(1400, 300)
        qtbot.wait(tt._STATE_SAVE_DELAY_MS * 2)

        assert not store.value(tt.FileTransferTable._HEADER_STATE_SETTINGS_KEY)
        fresh = self._table(qtbot)
        assert fresh.has_saved_layout() is False
        assert fresh.name_floor() == tt._MIN_NAME_FIRST_RUN

    def test_column_order_is_persisted(self, qtbot, tmp_path, monkeypatch):
        """A header drag reorders the columns for good."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        header = table.horizontalHeader()
        header.moveSection(header.visualIndex(tt.COL_SIZE), 1)
        table._state_save_timer.stop()
        table._save_header_state()

        fresh = self._table(qtbot)
        fresh_header = fresh.horizontalHeader()
        order = [fresh_header.logicalIndex(i) for i in range(fresh_header.count())]

        assert order[0] == tt.COL_NAME
        assert order[1] == tt.COL_SIZE

    def test_the_primary_name_column_cannot_be_hidden(self, qtbot, tmp_path, monkeypatch):
        """A saved layout that hid Name is repaired: it carries the row identity."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        table.horizontalHeader().setSectionHidden(tt.COL_NAME, True)
        table._save_header_state()

        fresh = self._table(qtbot)

        assert not fresh.horizontalHeader().isSectionHidden(tt.COL_NAME)

    def test_showing_a_hidden_column_gives_it_a_readable_width(self, qtbot, tmp_path, monkeypatch):
        """A column hidden when the layout was saved comes back usable."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        table._save_header_state()  # Speed is hidden, so the blob stores no width

        fresh = self._table(qtbot)
        fresh._toggle_column(tt.COL_SPEED, True)

        assert fresh.horizontalHeader().sectionSize(tt.COL_SPEED) >= tt._MIN_COLUMN_WIDTH

    def test_restoring_a_layout_does_not_reapply_the_sort(self, qtbot, tmp_path, monkeypatch):
        """The blob carries a sort indicator, but startup applies no order."""
        from PySide6.QtCore import QSettings, Qt

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        table.sortByColumn(tt.COL_SIZE, Qt.SortOrder.DescendingOrder)
        table._save_header_state()

        fresh = self._table(qtbot)

        assert fresh.horizontalHeader().sortIndicatorSection() == -1
        assert fresh._model._sort_column is None

    def test_a_section_handle_double_click_fits_the_column(self, qtbot, tmp_path, monkeypatch):
        """A handle double-click fits one column instead of a manual drag."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = self._table(qtbot)
        table.resize(1200, 300)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=10, status=TransferStatus.LOCAL)
        )
        header = table.horizontalHeader()
        header.resizeSection(tt.COL_SIZE, 300)

        header.sectionHandleDoubleClicked.emit(tt.COL_SIZE)

        assert header.sectionSize(tt.COL_SIZE) >= tt._MIN_COLUMN_WIDTH
        assert header.sectionSize(tt.COL_SIZE) < 300

    def test_a_corrupt_layout_blob_falls_back_to_the_defaults(self, qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QByteArray, QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        store.setValue(tt.FileTransferTable._HEADER_STATE_SETTINGS_KEY, QByteArray(b"garbage"))
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        table = self._table(qtbot)
        header = table.horizontalHeader()

        assert header.isSectionHidden(tt.COL_SPEED)
        assert not header.isSectionHidden(tt.COL_NAME)

    def test_reset_columns_clears_the_saved_layout(self, qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        table = self._table(qtbot)
        table.horizontalHeader().resizeSection(tt.COL_SIZE, 222)
        table._state_save_timer.stop()
        table._save_header_state()
        assert store.value(table._HEADER_STATE_SETTINGS_KEY)

        table._reset_columns()

        assert not store.value(table._HEADER_STATE_SETTINGS_KEY)

    def test_setup_does_not_persist_widths(self, qtbot, tmp_path, monkeypatch):
        """Constructing the table must not save unfitted widths."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        table = self._table(qtbot)

        assert not store.value(table._HEADER_STATE_SETTINGS_KEY)
        assert not table._columns_sized

    def test_columns_are_fitted_once_from_the_content(self, qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)

        table = self._table(qtbot)
        assert not table._columns_sized
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=10, status=TransferStatus.LOCAL)
        )

        assert table._columns_sized
        header = table.horizontalHeader()
        assert header.sectionSize(tt.COL_SIZE) >= tt._MIN_COLUMN_WIDTH
        # The fitted pass leaves the progress bar at its explicit width.
        assert header.sectionSize(tt.COL_PROGRESS) == 130


class TestRequiredViewportWidth:
    """The startup window fit asks the table for the width its columns need.

    The Name column keeps a readable floor (``name_floor``): when the viewport
    cannot hold it, the column stays at the floor and the horizontal scrollbar
    reports the shortage. The requirement is the visible fixed-width sections
    plus that floor.
    """

    @staticmethod
    def _table(qtbot, tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    @staticmethod
    def _other_sections(tt, header, columns):
        return sum(
            header.sectionSize(col)
            for col in columns
            if not header.isSectionHidden(col) and col != tt.COL_NAME
        )

    def test_the_first_run_reserves_the_roomier_name_column(self, qtbot, tmp_path, monkeypatch):
        """Without a saved layout the very first launch asks for more room."""
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot, tmp_path, monkeypatch)
        header = table.horizontalHeader()
        columns = range(table.model().columnCount())

        expected = self._other_sections(tt, header, columns) + tt._MIN_NAME_FIRST_RUN

        assert table.has_saved_layout() is False
        assert table.name_floor() == tt._MIN_NAME_FIRST_RUN
        assert tt._MIN_NAME_FIRST_RUN > tt._MIN_NAME_WIDTH
        assert table.required_viewport_width() == expected

    def test_a_saved_layout_keeps_the_standard_name_floor(self, qtbot, tmp_path, monkeypatch):
        """From the first save on, the saved layout is the user's choice."""
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        # A layout the user would have produced: any real adjustment persists it.
        seed = tt.FileTransferTable()
        qtbot.addWidget(seed)
        seed._save_header_state()

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        header = table.horizontalHeader()

        expected = self._other_sections(tt, header, range(table.model().columnCount()))
        expected += tt._MIN_NAME_WIDTH

        assert table.has_saved_layout() is True
        assert table.name_floor() == tt._MIN_NAME_WIDTH
        assert table.required_viewport_width() == expected

    def test_a_hidden_name_column_asks_for_no_name_width(self, qtbot, tmp_path, monkeypatch):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot, tmp_path, monkeypatch)
        header = table.horizontalHeader()
        header.setSectionHidden(tt.COL_NAME, True)
        columns = range(table.model().columnCount())

        expected = self._other_sections(tt, header, columns)

        assert table.required_viewport_width() == expected

    def test_a_crushed_name_column_keeps_the_floor_and_scrolls(self, qtbot, tmp_path, monkeypatch):
        """The regression this guards: a crushed Name used to hide the shortage."""
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot, tmp_path, monkeypatch)
        table.add_transfer(
            FileTransfer(
                filepath="a-rather-long-file-name-report-final.pdf",
                direction="—",
                size=10,
                status=TransferStatus.LOCAL,
            )
        )
        # The layout the app persists on a first run (Qt's default 100/130 px
        # widths) restored into an 800 px table: too narrow for floor + columns.
        header = table.horizontalHeader()
        for col, width in (
            (tt.COL_SIZE, 130),
            (tt.COL_TYPE, 120),
            (tt.COL_MODIFIED, 140),
            (tt.COL_PROGRESS, 150),
            (tt.COL_ETA, 120),
            (tt.COL_STATUS, 130),
        ):
            header.resizeSection(col, width)
        table.resize(800, 300)
        table.show()
        qtbot.wait(5)

        assert header.sectionSize(tt.COL_NAME) == table.name_floor()
        assert table.horizontalScrollBar().maximum() > 0
        assert table.required_viewport_width() > table.viewport().width()

    def test_a_roomy_table_fills_name_with_the_leftover(self, qtbot, tmp_path, monkeypatch):
        """No shortage: Name grows to fill and there is nothing to scroll."""
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot, tmp_path, monkeypatch)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=10, status=TransferStatus.LOCAL)
        )
        table.resize(1600, 300)
        table.show()
        qtbot.wait(5)

        header = table.horizontalHeader()
        others = self._other_sections(tt, header, range(table.model().columnCount()))

        assert header.sectionSize(tt.COL_NAME) == table.viewport().width() - others
        assert header.sectionSize(tt.COL_NAME) > table.name_floor()
        assert table.horizontalScrollBar().maximum() == 0


class TestCopyPath:
    """The two clipboard entries copy host-native paths."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/share")
        return table

    @staticmethod
    def _clipboard_text() -> str:
        from PySide6.QtGui import QGuiApplication

        return QGuiApplication.clipboard().text()

    def test_the_absolute_path_uses_the_host_separators(self, qtbot):
        import os

        table = self._table(qtbot)
        transfer = FileTransfer(
            filepath="sub/dir/report.bin", direction="—", size=1, status=TransferStatus.LOCAL
        )

        text = table.copy_path(transfer)

        assert text == os.path.normpath(os.path.join("/share", "sub/dir/report.bin"))
        assert self._clipboard_text() == text

    def test_a_folder_loses_its_trailing_separator(self, qtbot):
        import os

        table = self._table(qtbot)
        folder = FileTransfer(
            filepath="sub/dir/", direction="—", size=0, status=TransferStatus.LOCAL
        )

        text = table.copy_path(folder)

        assert text == os.path.normpath("/share/sub/dir")
        assert not text.endswith(("/", os.sep))

    def test_the_relative_path_is_bucket_relative(self, qtbot):
        import os

        table = self._table(qtbot)
        transfer = FileTransfer(
            filepath="sub/dir/report.bin", direction="—", size=1, status=TransferStatus.LOCAL
        )

        text = table.copy_path(transfer, relative=True)

        assert text == os.path.normpath("sub/dir/report.bin")
        assert "share" not in text
        assert self._clipboard_text() == text

    def test_the_context_menu_groups_the_copy_actions(self, qtbot):
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.resize(400, 200)
        table.show()
        qtbot.wait(1)

        menu = table._build_file_context_menu(table.visualRect(table.model().index(0, 0)).center())

        assert menu is not None
        texts = [action.text() for action in menu.actions() if not action.isSeparator()]
        assert texts.index(tr("ctx.copy_to")) + 1 == texts.index(tr("ctx.copy_path"))
        assert texts.index(tr("ctx.copy_path")) + 1 == texts.index(tr("ctx.copy_path_relative"))
        assert texts.index(tr("ctx.copy_path_relative")) + 1 == texts.index(tr("ctx.rename"))
        assert texts[-1] == tr("ctx.properties")
        # Sanity: the table is the file panel one, with the name in the first cell.
        assert table.model().headerData(0, Qt.Orientation.Horizontal) == tr("file.name")


class TestContextMenuGating:
    """Destructive/read actions are gated while the engine owns the row.

    The context menu and the window File menu share the same helpers, and the
    ``_ctx_*`` handlers re-check them so a caller cannot race a transfer.
    """

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/share")
        return table

    @staticmethod
    def _action(menu, key):
        from hsync_desktop.i18n import tr

        return next(a for a in menu.actions() if not a.isSeparator() and a.text() == tr(key))

    def _open_menu(self, qtbot, *transfers):
        """Build the context menu of row 0 after adding ``transfers``."""
        table = self._table(qtbot)
        for transfer in transfers:
            table.add_transfer(transfer)
        table.resize(400, 200)
        table.show()
        qtbot.wait(1)
        menu = table._build_file_context_menu(table.visualRect(table.model().index(0, 0)).center())
        assert menu is not None
        return table, menu

    def test_resting_rows_keep_the_destructive_actions(self, qtbot):
        _, menu = self._open_menu(
            qtbot,
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL),
        )
        assert self._action(menu, "ctx.rename").isEnabled()
        assert self._action(menu, "ctx.trash").isEnabled()
        # Qt reports the action's text when no tooltip was set: an enabled entry
        # carries no refusal.
        assert self._action(menu, "ctx.trash").toolTip() == self._action(menu, "ctx.trash").text()
        assert self._action(menu, "ctx.copy_to").isEnabled()
        # A refused entry explains itself: the menu must show its tooltips.
        assert menu.toolTipsVisible()

    def test_an_in_flight_download_disables_rename_trash_and_copy(self, qtbot):
        _, menu = self._open_menu(
            qtbot,
            FileTransfer(
                filepath="a.bin", direction="↓", size=1024, status=TransferStatus.DOWNLOADING
            ),
        )
        assert not self._action(menu, "ctx.rename").isEnabled()
        assert not self._action(menu, "ctx.trash").isEnabled()
        assert self._action(menu, "ctx.trash").toolTip() == tr("ctx.trash_busy")
        assert not self._action(menu, "ctx.copy_to").isEnabled()

    def test_a_planned_upload_locks_renaming_but_copy_stays_usable(self, qtbot):
        _, menu = self._open_menu(
            qtbot,
            FileTransfer(filepath="a.bin", direction="↑", size=1, status=TransferStatus.TO_UPLOAD),
        )
        assert not self._action(menu, "ctx.rename").isEnabled()
        assert not self._action(menu, "ctx.trash").isEnabled()
        assert self._action(menu, "ctx.trash").toolTip() == tr("ctx.trash_busy")
        assert self._action(menu, "ctx.copy_to").isEnabled()

    def test_a_folder_with_in_flight_children_is_locked_too(self, qtbot):
        _, menu = self._open_menu(
            qtbot,
            FileTransfer(filepath="dir/", direction="—", size=0, status=TransferStatus.LOCAL),
            FileTransfer(
                filepath="dir/a.bin",
                direction="↓",
                size=1,
                status=TransferStatus.DOWNLOADING,
            ),
        )
        assert not self._action(menu, "ctx.rename").isEnabled()
        assert not self._action(menu, "ctx.trash").isEnabled()
        assert not self._action(menu, "ctx.copy_to").isEnabled()

    def test_an_excluded_row_refuses_the_trash_with_the_rule_reason(self, qtbot):
        _, menu = self._open_menu(
            qtbot,
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.EXCLUDED),
        )
        assert not self._action(menu, "ctx.trash").isEnabled()
        assert self._action(menu, "ctx.trash").toolTip() == tr("tip.excluded_action")

    def test_a_temporary_share_refuses_the_trash_with_its_reason(self, qtbot):
        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.set_temporary_mode(copy_only=True, drops_allowed=True, mutations_allowed=False)
        table.resize(400, 200)
        table.show()
        qtbot.wait(1)
        menu = table._build_file_context_menu(table.visualRect(table.model().index(0, 0)).center())
        assert menu is not None
        assert not self._action(menu, "ctx.trash").isEnabled()
        assert self._action(menu, "ctx.trash").toolTip() == tr("ctx.trash_temporary")

    def test_a_keep_policy_refuses_the_trash_with_the_policy_reason(self, qtbot, monkeypatch):
        from hsync_desktop.file_panel import transfer_table as tt

        monkeypatch.setattr(tt, "get_deletion_policy", lambda: "keep")
        _, menu = self._open_menu(
            qtbot,
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL),
        )
        assert not self._action(menu, "ctx.trash").isEnabled()
        assert self._action(menu, "ctx.trash").toolTip() == tr("ctx.trash_inert")

    def test_trash_availability_is_one_rule(self, qtbot, monkeypatch):
        """The row menu, the File menu and the handler share this answer."""
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        resting = FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        busy = FileTransfer(
            filepath="b.bin", direction="↓", size=1, status=TransferStatus.DOWNLOADING
        )
        excluded = FileTransfer(
            filepath="c.bin", direction="—", size=1, status=TransferStatus.EXCLUDED
        )

        assert table.trash_availability([]) == (False, None)
        assert table.trash_availability([resting]) == (True, None)
        assert table.trash_availability([busy]) == (False, "ctx.trash_busy")
        assert table.trash_availability([excluded]) == (False, "tip.excluded_action")

        monkeypatch.setattr(tt, "get_deletion_policy", lambda: "keep")
        assert table.trash_availability([resting]) == (False, "ctx.trash_inert")

        monkeypatch.setattr(tt, "get_deletion_policy", lambda: "apply")
        table.set_temporary_mode(copy_only=True, drops_allowed=True, mutations_allowed=False)
        assert table.trash_availability([resting]) == (False, "ctx.trash_temporary")

    def test_trash_many_reports_the_folder_wide_refusal(self, qtbot, monkeypatch):
        """A programmatic call gets the same reason instead of a silent no-op."""
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        transfer = FileTransfer(
            filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL
        )
        table.add_transfer(transfer)
        table.set_temporary_mode(copy_only=True, drops_allowed=True, mutations_allowed=False)
        warned: list[tuple] = []
        monkeypatch.setattr(tt.QMessageBox, "warning", lambda *args, **kwargs: warned.append(args))

        table._trash_many([transfer])

        assert warned
        assert tr("ctx.trash_temporary") in warned[0]

    def test_the_ctx_handlers_guard_programmatic_calls(self, qtbot, monkeypatch):
        """The window File menu lands in the same handlers: no dialog, no fs."""
        table = self._table(qtbot)
        transfer = FileTransfer(
            filepath="a.bin", direction="↓", size=1, status=TransferStatus.DOWNLOADING
        )
        table.add_transfer(transfer)

        monkeypatch.setattr(
            table,
            "_absolute_path",
            lambda *_a, **_k: pytest.fail("the guard must stop before the filesystem"),
        )
        monkeypatch.setattr(
            "hsync_desktop.file_panel.transfer_table._confirm_dialog",
            lambda *_a, **_k: pytest.fail("the guard must stop before any dialog"),
        )
        table._ctx_rename(transfer)
        table._copy_to_many([transfer])
        table._trash_many([transfer])

    def test_the_rename_dialog_is_wide_enough_to_read_the_name(self, qtbot, monkeypatch):
        from PySide6.QtWidgets import QDialog

        table = self._table(qtbot)
        transfer = FileTransfer(
            filepath="a-long-file-name-that-needs-room-to-edit.bin",
            direction="—",
            size=1,
            status=TransferStatus.LOCAL,
        )
        table.add_transfer(transfer)

        widths: list[int] = []

        def capture(dlg):
            widths.append(dlg.minimumWidth())
            return QDialog.DialogCode.Rejected

        monkeypatch.setattr(QDialog, "exec", capture)
        table._ctx_rename(transfer)

        assert len(widths) == 1
        assert widths[0] >= 400

    def test_rename_onto_a_busy_destination_is_blocked(self, qtbot, monkeypatch):
        """The selected row may rest while the destination is transferring."""
        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.add_transfer(
            FileTransfer(filepath="b.bin", direction="↓", size=1, status=TransferStatus.DOWNLOADING)
        )
        table.refresh_view()
        transfer = table._transfers["a.bin"]

        warnings = []
        monkeypatch.setattr(
            "hsync_desktop.file_panel.transfer_table.QMessageBox.warning",
            lambda *a, **k: warnings.append(a),
        )
        monkeypatch.setattr(
            "hsync_desktop.file_panel.transfer_table.os.rename",
            lambda *_a, **_k: pytest.fail("os.rename must not run over a busy destination"),
        )

        table._apply_rename(transfer, "b.bin")
        assert warnings
        assert table._transfers["a.bin"] is transfer  # the row was not re-keyed

    def test_rename_to_a_free_name_works_end_to_end(self, qtbot, tmp_path):
        """A rename to a resting destination still renames and re-keys the row."""
        table = self._table(qtbot)
        table.set_base_directory(str(tmp_path))
        (tmp_path / "a.bin").write_bytes(b"x")
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.refresh_view()
        transfer = table._transfers["a.bin"]

        table._apply_rename(transfer, "c.bin")
        assert (tmp_path / "c.bin").exists()
        assert not (tmp_path / "a.bin").exists()
        assert table._transfers["c.bin"] is transfer
        assert "a.bin" not in table._transfers

    def test_renaming_a_nested_directory_keeps_its_parent(self, qtbot, tmp_path):
        """A nested folder re-keys under its parent, not as a joined name."""
        table = self._table(qtbot)
        table.set_base_directory(str(tmp_path))
        (tmp_path / "sub" / "dir").mkdir(parents=True)
        table.add_transfer(
            FileTransfer(filepath="sub/dir/", direction="—", size=0, status=TransferStatus.LOCAL)
        )
        table.refresh_view()
        transfer = table._transfers["sub/dir/"]

        table._apply_rename(transfer, "newdir")

        assert (tmp_path / "sub" / "newdir").is_dir()
        assert not (tmp_path / "sub" / "dir").exists()
        assert table._transfers["sub/newdir/"] is transfer
        assert "sub/dir/" not in table._transfers

    def test_renaming_a_top_level_directory_keeps_its_trailing_slash(self, qtbot, tmp_path):
        """The top-level branch still appends the folder marker."""
        table = self._table(qtbot)
        table.set_base_directory(str(tmp_path))
        (tmp_path / "dir").mkdir()
        table.add_transfer(
            FileTransfer(filepath="dir/", direction="—", size=0, status=TransferStatus.LOCAL)
        )
        table.refresh_view()
        transfer = table._transfers["dir/"]

        table._apply_rename(transfer, "newdir")

        assert (tmp_path / "newdir").is_dir()
        assert table._transfers["newdir/"] is transfer

    def test_a_successful_rename_never_reports_a_failure(self, qtbot, tmp_path, monkeypatch):
        """An engine-side re-key must not turn the on-disk rename into an error.

        Renaming during an active sync can race the engine, which removes or
        re-keys the row before the dialog returns. The filesystem rename is what
        the user asked for; the row bookkeeping must follow without a false
        "cannot rename" dialog (the reported bug).
        """
        table = self._table(qtbot)
        table.set_base_directory(str(tmp_path))
        (tmp_path / "a.bin").write_bytes(b"x")
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.refresh_view()
        transfer = table._transfers.pop("a.bin")  # already re-keyed by the engine
        warnings: list[tuple] = []
        monkeypatch.setattr(
            "hsync_desktop.file_panel.transfer_table.QMessageBox.warning",
            lambda *a, **k: warnings.append(a),
        )

        table._apply_rename(transfer, "c.bin")

        assert (tmp_path / "c.bin").exists()
        assert not (tmp_path / "a.bin").exists()
        assert warnings == []
        assert table._transfers["c.bin"] is transfer

    def test_a_real_rename_failure_is_reported_and_keeps_the_row(
        self, qtbot, tmp_path, monkeypatch
    ):
        """Only the filesystem operation triggers the rename-failure dialog."""
        table = self._table(qtbot)
        table.set_base_directory(str(tmp_path))
        (tmp_path / "a.bin").write_bytes(b"x")
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.refresh_view()
        transfer = table._transfers["a.bin"]
        warnings: list[tuple] = []
        monkeypatch.setattr(
            "hsync_desktop.file_panel.transfer_table.QMessageBox.warning",
            lambda *a, **k: warnings.append(a),
        )

        def _boom(*_a, **_k):
            raise OSError("boom")

        monkeypatch.setattr("hsync_desktop.file_panel.transfer_table.rename_no_replace", _boom)

        table._apply_rename(transfer, "c.bin")

        assert warnings
        assert table._transfers["a.bin"] is transfer
        assert "c.bin" not in table._transfers


class TestVirtualRowSelection:
    """Rows with no FileTransfer of their own select exactly like catalogued rows.

    An aggregated folder (children on disk while the sync is off) has no
    transfer of its own, yet the row context menu already builds from a
    synthesized resting entry. The selection signal must do the same, or the
    window File menu stays disabled while such a row is selected.
    """

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        # ``docs`` is a folder with children but no transfer of its own: the
        # model renders it as an aggregated row whose transfer is ``None``.
        table.add_transfer(
            FileTransfer(filepath="docs/a.txt", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        return table

    def test_the_aggregated_folder_has_no_transfer_of_its_own(self, qtbot):
        table = self._table(qtbot)
        row = table._row_index["docs"]

        assert table._get_transfer_at_row(row) is None

    def test_synthesis_returns_a_virtual_folder_entry(self, qtbot):
        table = self._table(qtbot)
        row = table._row_index["docs"]

        transfer = table._transfer_for_row(row, synthesize=True)

        assert transfer is not None
        assert transfer.filepath == "docs/"
        assert transfer.status == TransferStatus.LOCAL

    def test_synthesis_keeps_the_real_transfer_when_present(self, qtbot):
        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=1, status=TransferStatus.SYNCED)
        )
        row = table._row_index["a.bin"]

        assert table._transfer_for_row(row, synthesize=True) is table._transfers["a.bin"]

    def test_synthesis_off_returns_none_for_a_virtual_row(self, qtbot):
        table = self._table(qtbot)
        row = table._row_index["docs"]

        assert table._transfer_for_row(row) is None

    def test_a_click_on_the_virtual_folder_emits_a_synthesized_selection(self, qtbot):
        table = self._table(qtbot)
        row = table._row_index["docs"]
        emitted: list[FileTransfer] = []
        table.row_selected.connect(emitted.append)

        table._pending_click_row = row
        table._last_selected_row = -1
        table._on_single_click_confirmed()

        assert len(emitted) == 1
        transfer = emitted[0]
        assert transfer.filepath == "docs/"
        assert transfer.status == TransferStatus.LOCAL
        assert table._last_selected_row == row


class TestEmptyFolderStatus:
    """An empty folder shows its own status; a remote-created dir is SYNCED."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        return table

    def test_synced_empty_folder_is_synced_and_green(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        # A "synced" label needs a link to back it (see TestUnverifiedSyncedStatus).
        table.set_connected(True)
        table.add_transfer(
            FileTransfer(filepath="newdir/", direction="—", size=0, status=TransferStatus.SYNCED)
        )
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_STATUS) == tr("folder.status.synced")
        assert _cell(table, 0, tt.COL_STATUS, Qt.ItemDataRole.ForegroundRole) in (
            STATUS_COLORS[TransferStatus.SYNCED],
            STATUS_COLORS_DARK[TransferStatus.SYNCED],
        )

    def test_local_empty_folder_stays_local(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="newdir/", direction="—", size=0, status=TransferStatus.LOCAL)
        )
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_STATUS) == tr("folder.status.local")

    def test_a_local_child_wins_over_the_folder_status(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="dir/", direction="—", size=0, status=TransferStatus.SYNCED)
        )
        table.add_transfer(
            FileTransfer(filepath="dir/f.txt", direction="—", size=1, status=TransferStatus.LOCAL)
        )
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_STATUS) == tr("folder.status.local")


class TestUnverifiedSyncedStatus:
    """A "Synced" row is only asserted while a link backs the claim.

    The rows keep the last known state (so the information is not lost) but say
    it is unverified and turn as muted as "Local"; flipping them to "Local"
    would be a different, wrong statement about the remote copy.
    """

    @staticmethod
    def _synced_table(qtbot, *, connected: bool):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        table.set_connected(connected)
        table.add_transfer(
            FileTransfer(filepath="x.jpg", direction="—", size=10, status=TransferStatus.SYNCED)
        )
        table.refresh_view()
        return table

    def test_connected_rows_say_synced(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._synced_table(qtbot, connected=True)

        assert _cell_text(table, 0, tt.COL_STATUS) == tr("detail.synced")

    def test_disconnected_rows_say_unverified(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._synced_table(qtbot, connected=False)

        assert _cell_text(table, 0, tt.COL_STATUS) == tr("detail.synced_stale")
        assert _cell(table, 0, tt.COL_STATUS, Qt.ItemDataRole.ToolTipRole) == tr(
            "tip.synced_stale_unverified"
        )
        # Same muted grey as "Local": the green would read as a fresh claim.
        assert _cell(table, 0, tt.COL_STATUS, Qt.ItemDataRole.ForegroundRole) in (
            STATUS_COLORS[TransferStatus.LOCAL],
            STATUS_COLORS_DARK[TransferStatus.LOCAL],
        )

    def test_the_tooltip_reports_the_last_verification_time(self, qtbot):
        from hsync_desktop.date_format import format_time
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._synced_table(qtbot, connected=True)
        table.mark_verified()
        table.set_connected(False)
        table.refresh_view()

        stamp = format_time(table._last_verified_at)
        assert _cell(table, 0, tt.COL_STATUS, Qt.ItemDataRole.ToolTipRole) == tr(
            "tip.synced_stale_verified"
        ).format(time=stamp)
        assert _cell_text(table, 0, tt.COL_STATUS) == tr("detail.synced_stale")

    def test_a_local_row_stays_local_when_disconnected(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        table.add_transfer(
            FileTransfer(
                filepath="only-local.txt", direction="—", size=1, status=TransferStatus.LOCAL
            )
        )
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_STATUS) == tr("detail.local")


class TestShareSize:
    """The existing scan exposes the local folder size without a second walk."""

    def test_scan_reports_the_total_size(self, tmp_path):
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        (tmp_path / "a.bin").write_bytes(b"x" * 10)
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "b.bin").write_bytes(b"y" * 20)
        worker = DirectoryScanWorker(str(tmp_path), IgnoreMatcher(str(tmp_path)))
        sizes: list[int] = []
        worker.size_progress.connect(sizes.append)

        worker.run()

        assert sizes[-1] == 30

    def test_sizes_beyond_2_33_gib_survive_the_64_bit_signal(self, tmp_path):
        """A share above the 32-bit int ceiling crosses the signal intact."""
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        big = tmp_path / "big.bin"
        big.touch()
        os.truncate(big, 3_000_000_000)

        worker = DirectoryScanWorker(str(tmp_path), IgnoreMatcher(str(tmp_path)))
        sizes: list[int] = []
        worker.size_progress.connect(sizes.append)

        worker.run()

        assert sizes[-1] == 3_000_000_000

    def test_an_empty_share_reports_zero(self, tmp_path):
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        worker = DirectoryScanWorker(str(tmp_path), IgnoreMatcher(str(tmp_path)))
        sizes: list[int] = []
        worker.size_progress.connect(sizes.append)

        worker.run()

        assert sizes == [0]

    def test_run_always_emits_finished_when_the_scan_raises(self, tmp_path, monkeypatch):
        """An unhandled scan error must never strand the worker thread."""
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        (tmp_path / "a.bin").write_bytes(b"x")
        worker = DirectoryScanWorker(str(tmp_path), IgnoreMatcher(str(tmp_path)))
        done: list[bool] = []
        worker.finished.connect(lambda: done.append(True))

        def boom(*_args) -> None:
            raise RuntimeError("boom")

        monkeypatch.setattr(worker, "_scan_with_scandir", boom)

        worker.run()

        assert done == [True]

    def test_panel_forwards_the_scan_size(self, qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        seen: list[int] = []
        panel.share_size_changed.connect(seen.append)

        panel._on_scan_size(42)

        assert seen[-1] == 42

    def test_panel_forwards_a_share_size_beyond_2_33_gib(self, qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        seen: list[int] = []
        panel.share_size_changed.connect(seen.append)

        panel._on_scan_size(3_000_000_000)

        assert seen[-1] == 3_000_000_000


class TestScanTeardown:
    """Stopping/clearing a scan never destroys a still-running thread."""

    def test_clear_parks_an_inflight_scan_instead_of_aborting(self, qtbot, tmp_path, monkeypatch):
        import threading

        import hsync_desktop.file_panel.panel as panel_mod
        from hsync_desktop.file_panel import FilePanel
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        (tmp_path / "a.bin").write_bytes(b"x")
        entered = threading.Event()
        release = threading.Event()
        thread_done: list[bool] = []
        original_scan = DirectoryScanWorker._scan_with_scandir

        def slow_scan(self, base_path, total):
            entered.set()
            release.wait(5)
            return original_scan(self, base_path, total)

        monkeypatch.setattr(DirectoryScanWorker, "_scan_with_scandir", slow_scan)
        # A short budget forces the "park, don't destroy" branch.
        monkeypatch.setattr(panel_mod, "_THREAD_STOP_WAIT_MS", 200)

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel.load_local_files(str(tmp_path))
        assert entered.wait(5)
        thread = panel._scan_thread
        assert thread is not None and thread.isRunning()
        thread.finished.connect(lambda: thread_done.append(True))

        try:
            panel.clear()
        finally:
            release.set()

        assert panel._scan_thread is None
        assert panel._scan_worker is None
        # The parked thread ends by itself and is released, never destroyed alive.
        qtbot.waitUntil(lambda: bool(thread_done), timeout=5000)
        qtbot.waitUntil(lambda: not panel._detached_threads, timeout=5000)


class TestEntryFiltering:
    """The sync-set predicate mirrors the engine, not a dot-name heuristic."""

    def test_dotfiles_are_synced_entries(self, tmp_path):
        from hsync_desktop.file_panel.filter import is_synced_entry

        matcher = IgnoreMatcher(str(tmp_path))

        assert is_synced_entry(matcher, str(tmp_path / ".env"), is_dir=False)
        assert is_synced_entry(matcher, str(tmp_path / ".git"), is_dir=True)

    def test_internal_and_cache_names_are_not_synced_entries(self, tmp_path):
        from hsync_desktop.file_panel.filter import is_synced_entry

        matcher = IgnoreMatcher(str(tmp_path))

        for name, is_dir in (
            (".hsynckeep", False),
            (".hsyncignore", False),
            (".DS_Store", False),
            ("Thumbs.db", False),
            ("a.bin.hsync-part", False),
        ):
            assert not is_synced_entry(matcher, str(tmp_path / name), is_dir=is_dir), name

    def test_hsyncignore_patterns_apply(self, tmp_path):
        from hsync_desktop.file_panel.filter import is_synced_entry

        (tmp_path / ".hsyncignore").write_text("data/\n")
        matcher = IgnoreMatcher(str(tmp_path))

        assert not is_synced_entry(matcher, str(tmp_path / "data"), is_dir=True)
        assert is_synced_entry(matcher, str(tmp_path / "docs"), is_dir=True)

    def test_has_dot_segment(self):
        from hsync_desktop.file_panel.filter import has_dot_segment

        assert has_dot_segment(".env")
        assert has_dot_segment("sub/.env")
        assert has_dot_segment(".git/config")
        assert not has_dot_segment("sub/file.txt")
        assert not has_dot_segment("a.b/c.txt")


class TestPanelExtraIgnorePatterns:
    """The panel excludes what the launched command line excludes.

    *Extra ignore patterns* reach the client as ``--ignore-pattern``; the panel
    builds its own matcher, so it must read the very same field — otherwise it
    lists a file as synchronisable that the engine drops.
    """

    @staticmethod
    def _panel_with(monkeypatch, settings, qtbot, folder):
        from hsync_desktop.file_panel import FilePanel
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.settings import ignore_rules

        # Both stores: the panel reads the extra patterns, the table reads the
        # view options. Without this the test would read (and write) the
        # developer's own configuration.
        monkeypatch.setattr(ignore_rules, "app_settings", lambda: settings)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: settings)
        panel = FilePanel()
        qtbot.addWidget(panel)
        panel.load_local_files(str(folder))
        qtbot.waitUntil(lambda: panel._scan_worker is None, timeout=5000)
        return panel

    def test_extras_from_settings_are_not_listed(self, qtbot, tmp_path, monkeypatch, settings):
        # The share is a subfolder: the ``settings`` fixture keeps its own INI
        # inside tmp_path, and scanning it would list that file as a share entry.
        share = tmp_path / "share"
        share.mkdir()
        # ``*.private`` is deliberately not a built-in default pattern, so only
        # the settings field can exclude it.
        settings.setValue("sync/ignore_patterns", "*.private")
        (share / "keep.txt").write_text("keep")
        (share / "notes.private").write_text("private")

        panel = self._panel_with(monkeypatch, settings, qtbot, share)

        assert "keep.txt" in panel._table._transfers
        assert "notes.private" not in panel._table._transfers

    def test_a_changed_setting_reaches_the_matcher(self, qtbot, tmp_path, monkeypatch, settings):
        share = tmp_path / "share"
        share.mkdir()
        (share / "notes.private").write_text("private")

        panel = self._panel_with(monkeypatch, settings, qtbot, share)
        assert "notes.private" in panel._table._transfers

        settings.setValue("sync/ignore_patterns", " *.private , ,/build/ ")

        matcher = panel._refresh_matcher()
        assert matcher.matches(str(share / "notes.private")) is True
        assert matcher.matches(str(share / "build"), is_dir=True) is True


class TestPanelExcludedView:
    """The "show excluded items" view is filled by the panel's own walk."""

    def test_enabling_the_view_lists_what_the_rules_exclude(
        self, qtbot, tmp_path, monkeypatch, settings
    ):
        from hsync_desktop.file_panel import FilePanel
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.settings import ignore_rules

        # Isolate both stores: the extra patterns and the view options come from
        # QSettings, and an inherited value would decide the assertions.
        monkeypatch.setattr(ignore_rules, "QSettings", lambda *a, **k: settings)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: settings)
        share = tmp_path / "share"
        share.mkdir()
        (share / ".hsyncignore").write_text("*.log\n", encoding="utf-8")
        (share / "keep.txt").write_text("keep")
        (share / "debug.log").write_text("log")

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel.load_local_files(str(share))
        qtbot.waitUntil(lambda: panel._scan_worker is None, timeout=5000)
        assert "debug.log" not in panel._table._row_index

        panel._table.set_show_excluded(True)

        assert "debug.log" in panel._table._row_index
        # The row carries the rule that excluded it, not a generic label.
        row = panel._table._row_index["debug.log"]
        transfer = panel._table._transfer_for_row(row)
        assert transfer is not None
        assert transfer.exclusion is not None
        assert transfer.exclusion.pattern == "*.log"


class TestExcludedRows:
    """Excluded entries are a view: grey rows, never part of the sync."""

    @staticmethod
    def _settings(tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        return store

    @staticmethod
    def _table(qtbot, files):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        table.add_transfers_batch(
            [
                FileTransfer(filepath=path, direction="—", size=10, status=TransferStatus.LOCAL)
                for path in files
            ]
        )
        table.refresh_view()
        return table

    @staticmethod
    def _excluded(*paths, kind="hsyncignore", pattern="*.log") -> list[FileTransfer]:
        from hsync_common.ignore import ExclusionReason

        reason = ExclusionReason(kind, pattern, 4)
        return [
            FileTransfer(
                filepath=path,
                direction="—",
                size=1,
                status=TransferStatus.EXCLUDED,
                exclusion=reason,
            )
            for path in paths
        ]

    def test_rows_appear_only_when_enabled(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.set_excluded_entries(self._excluded("debug.log"))

        assert "debug.log" not in table._row_index
        table.set_show_excluded(True)
        assert "debug.log" in table._row_index

    def test_the_rule_is_the_row_tooltip(self, qtbot, tmp_path, monkeypatch):
        from hsync_desktop.file_panel.utils import COL_STATUS

        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.set_excluded_entries(self._excluded("debug.log"))
        table.set_show_excluded(True)

        row = table._row_index["debug.log"]
        tooltip = _cell(table, row, COL_STATUS, Qt.ItemDataRole.ToolTipRole)
        # The reason names the rule, not just "excluded".
        assert "*.log" in tooltip

    def test_an_excluded_row_is_muted_on_every_cell(self, qtbot, tmp_path, monkeypatch):
        from hsync_desktop.file_panel.utils import COL_NAME

        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.set_excluded_entries(self._excluded("debug.log"))
        table.set_show_excluded(True)

        row = table._row_index["debug.log"]
        assert _cell(table, row, COL_NAME, Qt.ItemDataRole.ForegroundRole) in (
            STATUS_COLORS[TransferStatus.EXCLUDED],
            STATUS_COLORS_DARK[TransferStatus.EXCLUDED],
        )

    def test_an_excluded_row_is_never_selectable(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.set_excluded_entries(self._excluded("debug.log"))
        table.set_show_excluded(True)

        model = table.model()
        row = table._row_index["debug.log"]
        flags = model.flags(model.index(row, 0))
        assert not (flags & Qt.ItemFlag.ItemIsSelectable)
        # A real row keeps its normal selection behaviour.
        keep_flags = model.flags(model.index(table._row_index["keep.txt"], 0))
        assert keep_flags & Qt.ItemFlag.ItemIsSelectable

    def test_excluded_children_do_not_move_the_folder_aggregate(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["sub/a.txt"])
        table.set_excluded_entries(self._excluded("sub/debug.log"))
        table.set_show_excluded(True)

        data = next(fd for name, _transfer, fd in table._cached_items if name == "sub")
        # Only the synchronised child counts: the excluded one is not work.
        assert data["count"] == 1
        assert data["size_bytes"] == 10

    def test_dot_excluded_rows_follow_the_hidden_toggle(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        # The excluded entry is the hidden folder itself, not a child of a
        # visible folder: only then does the hidden-name rule decide its row.
        table.set_excluded_entries(self._excluded(".cache/", pattern=".cache/"))
        table.set_show_excluded(True)

        assert ".cache" not in table._row_index
        table.set_show_hidden(True)
        assert ".cache" in table._row_index

    def test_the_choice_is_persisted(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.set_show_excluded(True)

        fresh = self._table(qtbot, ["keep.txt"])

        assert fresh.show_excluded is True

    def test_disabling_drops_the_rows(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.set_excluded_entries(self._excluded("debug.log"))
        table.set_show_excluded(True)
        table.set_show_excluded(False)

        assert table._excluded == {}


class TestNotAppliedRows:
    """Direction-blocked transfers are a diagnostic view, never pending work."""

    @staticmethod
    def _settings(tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        return store

    @staticmethod
    def _table(qtbot, files):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        table.add_transfers_batch(
            [
                FileTransfer(filepath=path, direction="—", size=10, status=TransferStatus.LOCAL)
                for path in files
            ]
        )
        table.refresh_view()
        return table

    def test_rows_appear_only_when_enabled(self, qtbot, tmp_path, monkeypatch):
        from hsync_desktop.file_panel import transfer_table as tt

        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.update_file_status("peer-only.bin", "to_download_blocked", 10)

        # Never in the real rows, never in "pending": a diagnostic, like EXCLUDED.
        assert "peer-only.bin" not in table._row_index
        assert table._transfers.get("peer-only.bin") is None
        assert tt.row_is_change(table._blocked.get("peer-only.bin")) is False

        table.set_show_not_applied(True)
        assert "peer-only.bin" in table._row_index

    def test_the_reason_is_the_row_tooltip(self, qtbot, tmp_path, monkeypatch):
        from hsync_desktop.file_panel.utils import COL_STATUS

        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.update_file_status("peer-only.bin", "to_download_blocked", 10)
        table.set_show_not_applied(True)

        row = table._row_index["peer-only.bin"]
        tooltip = _cell(table, row, COL_STATUS, Qt.ItemDataRole.ToolTipRole)
        assert tooltip  # names the reason

    def test_a_not_applied_row_is_never_selectable(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.update_file_status("peer-only.bin", "to_download_blocked", 10)
        table.set_show_not_applied(True)

        model = table.model()
        row = table._row_index["peer-only.bin"]
        flags = model.flags(model.index(row, 0))
        assert not (flags & Qt.ItemFlag.ItemIsSelectable)

    def test_the_choice_is_persisted(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["keep.txt"])
        table.set_show_not_applied(True)

        fresh = self._table(qtbot, ["keep.txt"])

        assert fresh.show_not_applied() is True

    def test_none_becomes_blocked(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, [])
        table.update_file_status("local-only.bin", "to_upload_blocked", 5)
        table.set_show_not_applied(True)

        assert table._blocked["local-only.bin"].status is TransferStatus.TO_UPLOAD_BLOCKED
        assert "local-only.bin" in table._row_index
        assert "debug.log" not in table._row_index


class TestIgnoreRuleRowAction:
    """The row menu can exclude an entry, or include an excluded one again."""

    @staticmethod
    def _settings(tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        return store

    @staticmethod
    def _table(qtbot, *paths, status=TransferStatus.LOCAL):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/share")
        table.add_transfers_batch(
            [FileTransfer(filepath=path, direction="—", size=1, status=status) for path in paths]
        )
        table.refresh_view()
        table.resize(400, 200)
        table.show()
        qtbot.wait(1)
        return table

    @staticmethod
    def _action(menu, key):
        return next(
            action
            for action in menu.actions()
            if not action.isSeparator() and action.text() == tr(key)
        )

    @staticmethod
    def _select(table, *rows):
        from PySide6.QtCore import QItemSelectionModel

        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        for row in rows:
            table.selectionModel().select(table.model().index(row, 0), flags)

    def _menu(self, table, row=0):
        menu = table._build_file_context_menu(
            table.visualRect(table.model().index(row, 0)).center()
        )
        assert menu is not None
        return menu

    def _excluded_row(self, table, path, reason):
        """Put one excluded row in the table (it is never selectable)."""
        table.set_excluded_entries(
            [
                FileTransfer(
                    filepath=path,
                    direction="—",
                    size=1,
                    status=TransferStatus.EXCLUDED,
                    exclusion=reason,
                )
            ]
        )
        table.set_show_excluded(True)
        return table._row_index[path]

    def test_a_synced_row_offers_exclusion(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, "a.bin")

        entry = self._action(self._menu(table), "ctx.exclude")

        assert entry.isEnabled()
        assert entry.toolTip() == tr("tip.ctx_exclude")

    def test_an_excluded_row_offers_inclusion(self, qtbot, tmp_path, monkeypatch):
        from hsync_common.ignore import ExclusionReason

        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, "keep.bin")
        row = self._excluded_row(
            table, "debug.log", ExclusionReason("hsyncignore", "/debug.log", 2)
        )

        entry = self._action(self._menu(table, row), "ctx.include")

        assert entry.isEnabled()
        assert entry.toolTip() == tr("tip.ctx_include")

    def test_a_running_sync_refuses_both_directions(self, qtbot, tmp_path, monkeypatch):
        from hsync_common.ignore import ExclusionReason

        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, "a.bin")
        row = self._excluded_row(
            table, "debug.log", ExclusionReason("hsyncignore", "/debug.log", 2)
        )
        table.set_sync_active(True)

        # A rule changed mid-run would leave the plan already computed
        # describing rules that no longer exist.
        for entry in (
            self._action(self._menu(table, table._row_index["a.bin"]), "ctx.exclude"),
            self._action(self._menu(table, row), "ctx.include"),
        ):
            assert not entry.isEnabled()
            assert entry.toolTip() == tr("tip.ctx_ignore_sync_active")

    def test_an_extra_pattern_is_not_undone_here(self, qtbot, tmp_path, monkeypatch):
        from hsync_common.ignore import ExclusionReason

        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, "keep.bin")
        row = self._excluded_row(table, "notes.private", ExclusionReason("extra", "*.private", 0))

        entry = self._action(self._menu(table, row), "ctx.include")

        assert not entry.isEnabled()
        # The extra layer sits after the ignore file: the negation would lose.
        assert entry.toolTip() == tr("tip.ctx_ignore_extra")

    def test_an_engine_file_cannot_be_included(self, qtbot, tmp_path, monkeypatch):
        from hsync_common.ignore import ExclusionReason

        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, "keep.bin")
        table.set_show_hidden(True)
        row = self._excluded_row(table, ".hsyncignore", ExclusionReason("internal", ".hsyncignore"))

        entry = self._action(self._menu(table, row), "ctx.include")

        assert not entry.isEnabled()
        assert entry.toolTip() == tr("tip.ctx_ignore_internal")

    def test_a_busy_row_cannot_be_excluded(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, "a.bin", status=TransferStatus.DOWNLOADING)

        entry = self._action(self._menu(table), "ctx.exclude")

        assert not entry.isEnabled()
        assert entry.toolTip() == tr("tip.ctx_ignore_busy")

    def test_a_name_that_cannot_be_a_rule_disables_the_entry(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, "two\nlines.bin")

        entry = self._action(self._menu(table), "ctx.exclude")

        assert not entry.isEnabled()
        assert entry.toolTip() == tr("tip.ctx_ignore_name")

    def test_the_entry_carries_the_whole_selection(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, "a.bin", "b.bin")
        self._select(table, 0, 1)
        seen: list[list[str]] = []
        table.ignore_rule_toggle_requested.connect(
            lambda targets: seen.append([transfer.filepath for transfer in targets])
        )

        self._action(self._menu(table), "ctx.exclude").trigger()

        assert seen == [["a.bin", "b.bin"]]


class TestPanelIgnoreRuleWrite:
    """The row action edits the real rule file and re-syncs the tree."""

    @staticmethod
    def _panel(
        qtbot, tmp_path, monkeypatch, settings, *, confirm=True, files=("a.txt", "keep.txt")
    ):
        from hsync_desktop.file_panel import FilePanel
        from hsync_desktop.file_panel import panel as panel_mod
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.settings import ignore_rules

        monkeypatch.setattr(ignore_rules, "QSettings", lambda *a, **k: settings)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: settings)
        monkeypatch.setattr(panel_mod, "_confirm_dialog", lambda *a, **k: confirm)
        share = tmp_path / "share"
        share.mkdir()
        for name in files:
            (share / name).write_text("x", encoding="utf-8")
        panel = FilePanel()
        qtbot.addWidget(panel)
        panel.load_local_files(str(share))
        qtbot.waitUntil(lambda: panel._scan_worker is None, timeout=5000)
        return panel, share

    def test_exclude_writes_the_rule_and_drops_the_row(
        self, qtbot, tmp_path, monkeypatch, settings
    ):
        panel, share = self._panel(qtbot, tmp_path, monkeypatch, settings)

        panel._on_ignore_rule_toggle([panel._table._transfers["a.txt"]])
        qtbot.waitUntil(lambda: panel._scan_worker is None, timeout=5000)

        assert (share / ".hsyncignore").read_text(encoding="utf-8") == "/a.txt\n"
        assert "a.txt" not in panel._table._transfers
        assert "keep.txt" in panel._table._transfers

    def test_include_writes_the_negation_and_brings_the_row_back(
        self, qtbot, tmp_path, monkeypatch, settings
    ):
        panel, share = self._panel(qtbot, tmp_path, monkeypatch, settings)
        (share / ".hsyncignore").write_text("/a.txt\n", encoding="utf-8")
        panel.load_local_files(str(share))
        qtbot.waitUntil(lambda: panel._scan_worker is None, timeout=5000)
        assert "a.txt" not in panel._table._transfers

        panel._table.set_show_excluded(True)
        row = panel._table._row_index["a.txt"]
        excluded = panel._table._transfer_for_row(row)
        panel._on_ignore_rule_toggle([excluded])
        qtbot.waitUntil(lambda: panel._scan_worker is None, timeout=5000)

        assert (share / ".hsyncignore").read_text(encoding="utf-8") == "!/a.txt\n"
        assert "a.txt" in panel._table._transfers

    def test_the_selection_writes_one_rule_per_row(self, qtbot, tmp_path, monkeypatch, settings):
        panel, share = self._panel(
            qtbot, tmp_path, monkeypatch, settings, files=("a.txt", "b.txt", "keep.txt")
        )

        panel._on_ignore_rule_toggle(
            [panel._table._transfers["a.txt"], panel._table._transfers["b.txt"]]
        )
        qtbot.waitUntil(lambda: panel._scan_worker is None, timeout=5000)

        assert (share / ".hsyncignore").read_text(encoding="utf-8") == "/a.txt\n/b.txt\n"

    def test_a_declined_confirmation_writes_nothing(self, qtbot, tmp_path, monkeypatch, settings):
        panel, share = self._panel(qtbot, tmp_path, monkeypatch, settings, confirm=False)

        panel._on_ignore_rule_toggle([panel._table._transfers["a.txt"]])

        assert not (share / ".hsyncignore").exists()
        assert "a.txt" in panel._table._transfers

    def test_a_running_sync_refuses_the_write(self, qtbot, tmp_path, monkeypatch, settings):
        panel, share = self._panel(qtbot, tmp_path, monkeypatch, settings)
        panel._table.set_sync_active(True)

        panel._on_ignore_rule_toggle([panel._table._transfers["a.txt"]])

        assert not (share / ".hsyncignore").exists()


class TestScanFiltering:
    """DirectoryScanWorker lists and counts exactly what the engine syncs."""

    def test_scan_includes_dotfiles_and_excludes_internal_entries(self, tmp_path):
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        (tmp_path / "visible.bin").write_bytes(b"a" * 10)
        (tmp_path / ".env").write_bytes(b"b" * 7)
        (tmp_path / ".hsynckeep").write_bytes(b"")
        (tmp_path / ".DS_Store").write_bytes(b"c" * 3)
        (tmp_path / ".hsyncignore").write_text("*.log\n")
        (tmp_path / "debug.log").write_text("ignored")
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "b.bin").write_bytes(b"d" * 5)

        worker = DirectoryScanWorker(str(tmp_path), IgnoreMatcher(str(tmp_path)))
        found: list[tuple[str, int, float]] = []
        sizes: list[int] = []
        worker.files_found.connect(found.extend)
        worker.size_progress.connect(sizes.append)

        worker.run()

        paths = {path for path, _size, _mtime in found}
        assert "visible.bin" in paths
        assert ".env" in paths
        assert "sub/b.bin" in paths
        assert ".hsynckeep" not in paths
        assert ".DS_Store" not in paths
        assert ".hsyncignore" not in paths
        assert "debug.log" not in paths
        assert sizes[-1] == 22  # 10 + 7 + 5; .hsynckeep and ignored files excluded

    def test_a_dot_only_directory_is_not_reported_as_empty(self, tmp_path):
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        dotonly = tmp_path / "dotonly"
        dotonly.mkdir()
        (dotonly / ".env").write_bytes(b"x" * 4)

        worker = DirectoryScanWorker(str(tmp_path), IgnoreMatcher(str(tmp_path)))
        found: list[tuple[str, int, float]] = []
        worker.files_found.connect(found.extend)

        worker.run()

        paths = {path for path, _size, _mtime in found}
        assert "dotonly/.env" in paths
        assert "dotonly/" not in paths

    def test_a_directory_with_only_ignored_files_is_an_empty_dir_entry(self, tmp_path):
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        (tmp_path / ".hsyncignore").write_text("*.log\n")
        cache = tmp_path / "cache"
        cache.mkdir()
        (cache / "debug.log").write_text("x")

        worker = DirectoryScanWorker(str(tmp_path), IgnoreMatcher(str(tmp_path)))
        found: list[tuple[str, int, float]] = []
        worker.files_found.connect(found.extend)

        worker.run()

        paths = {path for path, _size, _mtime in found}
        assert "cache/" in paths

    def test_size_only_scan_reports_the_total_without_rows(self, tmp_path):
        from hsync_desktop.file_panel.workers import DirectoryScanWorker

        (tmp_path / "a.bin").write_bytes(b"x" * 10)
        (tmp_path / ".env").write_bytes(b"y" * 7)
        (tmp_path / ".hsynckeep").write_bytes(b"")
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "b.bin").write_bytes(b"z" * 5)

        worker = DirectoryScanWorker(str(tmp_path), IgnoreMatcher(str(tmp_path)), emit_rows=False)
        rows: list[tuple[str, int, float]] = []
        sizes: list[int] = []
        worker.files_found.connect(rows.extend)
        worker.size_progress.connect(sizes.append)

        worker.run()

        assert rows == []
        assert sizes[-1] == 22  # 10 + 7 + 5; .hsynckeep excluded


class TestShareSizeRefresh:
    """``refresh_share_size`` recomputes the total without reloading the table."""

    def test_is_skipped_without_a_folder(self, qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)

        panel.refresh_share_size()

        assert panel._scan_worker is None

    def test_reports_the_current_total(self, qtbot, tmp_path):
        from hsync_desktop.file_panel import FilePanel

        (tmp_path / "a.bin").write_bytes(b"x" * 10)
        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._current_directory = str(tmp_path)
        panel._matcher = IgnoreMatcher(str(tmp_path))
        seen: list[int] = []
        panel.share_size_changed.connect(seen.append)

        panel.refresh_share_size()
        qtbot.waitUntil(lambda: bool(seen), timeout=5000)

        assert seen[-1] == 10


class TestShowHiddenToggle:
    """Dot-prefixed names are a persisted view option (default: hidden)."""

    @staticmethod
    def _settings(tmp_path, monkeypatch):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        return store

    @staticmethod
    def _table(qtbot, files):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        table.add_transfers_batch(
            [
                FileTransfer(
                    filepath=path,
                    direction="—",
                    size=1,
                    status=TransferStatus.LOCAL,
                )
                for path in files
            ]
        )
        table.refresh_view()
        return table

    def test_dot_entries_are_hidden_by_default(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(
            qtbot, ["visible.txt", ".env", ".git/config", "sub/.hidden", "sub/a.txt"]
        )

        assert "visible.txt" in table._row_index
        assert "sub" in table._row_index
        assert ".env" not in table._row_index
        assert ".git" not in table._row_index

    def test_enabling_shows_dot_entries(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["visible.txt", ".env", ".git/config"])

        table.set_show_hidden(True)

        assert ".env" in table._row_index
        assert ".git" in table._row_index

    def test_the_choice_is_persisted(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["a.txt"])
        table.set_show_hidden(True)

        fresh = self._table(qtbot, ["a.txt"])

        assert fresh._show_hidden is True

    def test_folder_counts_ignore_view_hidden_children(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["sub/a.txt", "sub/.hidden"])

        assert table._cached_items is not None
        data = next(fd for name, _transfer, fd in table._cached_items if name == "sub")
        assert data["count"] == 1

    def test_a_folder_with_only_hidden_children_stays_listed(self, qtbot, tmp_path, monkeypatch):
        self._settings(tmp_path, monkeypatch)
        table = self._table(qtbot, ["onlyhidden/.env"])

        assert "onlyhidden" in table._row_index


class TestConsistencyFiltering:
    """The periodic consistency pass uses the same engine predicate."""

    def test_a_dot_only_directory_is_not_emptied(self, qtbot, tmp_path):
        from hsync_desktop.file_panel import FilePanel

        dotonly = tmp_path / "dotonly"
        dotonly.mkdir()
        (dotonly / ".env").write_text("x")

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._current_directory = str(tmp_path)
        panel._matcher = IgnoreMatcher(str(tmp_path))
        panel._table.set_base_directory(str(tmp_path))

        panel._check_directory_consistency()

        assert "dotonly/.env" in panel._table._transfers
        assert "dotonly/" not in panel._table._transfers

    def test_a_locally_deleted_synced_row_is_reconciled(self, qtbot, tmp_path):
        """A synced file deleted on disk must disappear from the view.

        The structured delete event normally arrives first (red marker); this
        scan is the safety net for a missed event, so it must not keep a stale
        SYNCED row just because it is not LOCAL.
        """
        from hsync_desktop.file_panel import FilePanel
        from hsync_desktop.file_panel import transfer_table as tt

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._current_directory = str(tmp_path)
        panel._matcher = IgnoreMatcher(str(tmp_path))
        panel._table.set_base_directory(str(tmp_path))
        panel._table.add_transfer(
            FileTransfer(
                filepath="gone.bin",
                direction="—",
                size=10,
                status=TransferStatus.SYNCED,
            )
        )

        panel._check_directory_consistency()
        # The deleted marker is deferred briefly so a rename can cancel it.
        qtbot.wait(tt._DELETE_DISPLAY_GRACE_MS + 200)

        row = panel._table._transfers["gone.bin"]
        assert row.status is TransferStatus.DELETED

    def test_a_download_in_flight_is_not_removed_by_the_scan(self, qtbot, tmp_path):
        """The scan must not drop the row of a file not yet on disk."""
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._current_directory = str(tmp_path)
        panel._matcher = IgnoreMatcher(str(tmp_path))
        panel._table.set_base_directory(str(tmp_path))
        panel._table.update_transfer_progress("incoming.bin", 5, 10, "download")

        panel._check_directory_consistency()

        assert panel._table._transfers["incoming.bin"].status is TransferStatus.DOWNLOADING

    def test_a_pending_download_is_not_marked_deleted(self, qtbot, tmp_path):
        """A planned row absent from disk is a plan, not a vanished file.

        The consistency pass compares every tracked row with the disk, so a
        ``to_download`` row (planned, not downloaded yet) used to be reconciled as
        a deletion: with a large plan that marked thousands of rows at once.
        """
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._current_directory = str(tmp_path)
        panel._matcher = IgnoreMatcher(str(tmp_path))
        panel._table.set_base_directory(str(tmp_path))
        panel._table.add_transfer(
            FileTransfer(
                filepath="pending.bin",
                direction="↓",
                size=10,
                status=TransferStatus.TO_DOWNLOAD,
            )
        )

        panel._check_directory_consistency()

        assert panel._table._transfers["pending.bin"].status is TransferStatus.TO_DOWNLOAD
        assert "pending.bin" not in panel._table._pending_deletes

    def test_new_on_disk_paths_ask_for_a_status_refresh(self, qtbot, tmp_path):
        """A missed event leaves a stale Local; the scan asks for a preview."""
        from hsync_desktop.file_panel import FilePanel

        (tmp_path / "new.txt").write_text("x", encoding="utf-8")
        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._current_directory = str(tmp_path)
        panel._matcher = IgnoreMatcher(str(tmp_path))
        panel._table.set_base_directory(str(tmp_path))

        with qtbot.waitSignal(panel.scan_found_new_files, timeout=1000):
            panel._check_directory_consistency()


class TestConsistencyPathPrefix:
    """The relative-key prefix must match os.scandir's child-path join.

    ``DirEntry.path`` is ``os.path.join(base, name)``, so the separator is
    appended only when ``base`` does not already end with one — including the
    Windows alt separator. A wrong prefix shifts every relative key by one
    character and mis-marks every row as deleted.
    """

    def test_posix_prefix_appends_only_without_a_trailing_separator(self):
        from hsync_desktop.file_panel.utils import scandir_child_prefix

        assert scandir_child_prefix("/share", "/", None) == "/share/"
        assert scandir_child_prefix("/share/", "/", None) == "/share/"

    def test_windows_alt_separator_is_not_doubled(self):
        from hsync_desktop.file_panel.utils import scandir_child_prefix

        # os.scandir("C:/share/") yields "C:/share/name", so no extra "\".
        assert scandir_child_prefix("C:/share/", "\\", "/") == "C:/share/"
        assert scandir_child_prefix("C:\\share", "\\", "/") == "C:\\share\\"
        assert scandir_child_prefix("C:\\share\\", "\\", "/") == "C:\\share\\"

    def test_a_trailing_separator_does_not_shift_the_relative_keys(self, qtbot, tmp_path):
        from hsync_desktop.file_panel import FilePanel

        (tmp_path / "a.txt").write_text("a", encoding="utf-8")
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "b.txt").write_text("b", encoding="utf-8")
        base = str(tmp_path) + os.sep  # a share path typed with a trailing separator

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._current_directory = base
        panel._matcher = IgnoreMatcher(base)
        panel._table.set_base_directory(base)

        panel._check_directory_consistency()

        assert set(panel._table._transfers) == {"a.txt", "sub/b.txt"}


class TestConsistencyResilience:
    """One unreadable subtree must not abort the whole reconciliation."""

    def test_a_nested_scandir_error_does_not_freeze_the_pass(self, qtbot, tmp_path, monkeypatch):
        from hsync_desktop.file_panel import FilePanel
        from hsync_desktop.file_panel import panel as panel_module
        from hsync_desktop.file_panel import transfer_table as tt

        (tmp_path / "ok").mkdir()
        (tmp_path / "locked").mkdir()
        # tracked but gone from disk: the pass must still detect this deletion
        # even while the sibling "locked" subtree is unreadable.
        real_scandir = os.scandir

        def fake_scandir(path="."):
            if str(path).endswith("locked"):
                raise PermissionError(13, "Permission denied", str(path))
            return real_scandir(path)

        monkeypatch.setattr(panel_module.os, "scandir", fake_scandir)

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._current_directory = str(tmp_path)
        panel._matcher = IgnoreMatcher(str(tmp_path))
        panel._table.set_base_directory(str(tmp_path))
        panel._table.add_transfer(
            FileTransfer(
                filepath="ok/gone.txt", direction="—", size=10, status=TransferStatus.SYNCED
            )
        )

        panel._check_directory_consistency()
        # The deleted marker is deferred briefly so a rename can cancel it.
        qtbot.wait(tt._DELETE_DISPLAY_GRACE_MS + 200)

        assert panel._table._transfers["ok/gone.txt"].status is TransferStatus.DELETED


class TestTransferRate:
    """The displayed rate comes from progress samples, not from the start time."""

    def test_rate_uses_the_sample_window(self):
        transfer = FileTransfer(filepath="a.bin", direction="↓", size=10_000_000)
        transfer.start_transfer("↓", now=1000.0)
        transfer.note_progress(0, now=1000.0)
        transfer.note_progress(1_048_576, now=1001.0)

        assert transfer.speed_bps is not None
        assert abs(transfer.speed_bps - 1_048_576) < 1024
        expected_eta = (10_000_000 - 1_048_576) / 1_048_576
        assert transfer.eta_seconds is not None
        assert abs(transfer.eta_seconds - expected_eta) < 1.0

    def test_a_burst_settles_on_the_sustained_rate(self):
        """The window reports the last seconds, so a burst stops dominating it."""
        transfer = FileTransfer(filepath="a.bin", direction="↑", size=100_000_000)
        transfer.start_transfer("↑", now=0.0)
        transfer.note_progress(0, now=0.0)

        # 2 MiB in 1 s: 512 KiB every 0.25 s.
        for step in range(1, 5):
            transfer.note_progress(step * 524_288, now=step * 0.25)
        assert transfer.speed_bps == pytest.approx(2_097_152)

        # 1 MiB/s sustained afterwards: 256 KiB every 0.25 s.
        sent = 2_097_152
        for step in range(1, 17):
            sent += 262_144
            transfer.note_progress(sent, now=1.0 + step * 0.25)
        assert transfer.speed_bps == pytest.approx(1_048_576, rel=0.01)

    def test_a_burst_inside_one_tick_reports_no_rate(self):
        """The engine flushes its final sample right after ``total`` is reached.

        Two samples milliseconds apart are not a measurement: dividing a burst
        by that interval reported hundreds of MB/s (and an ETA of zero).
        """
        transfer = FileTransfer(filepath="a.bin", direction="↑", size=40_000_000)
        transfer.start_transfer("↑", now=1000.0)
        transfer.note_progress(0, now=1000.0)
        transfer.note_progress(40_000_000, now=1000.001)

        assert transfer.speed_bps is None

    def test_a_burst_does_not_block_the_next_real_measurement(self):
        """After a burst absorbed inside one tick, the next window measures."""
        transfer = FileTransfer(filepath="a.bin", direction="↑", size=100_000_000)
        transfer.start_transfer("↑", now=1000.0)
        transfer.note_progress(0, now=1000.0)
        transfer.note_progress(10_000_000, now=1000.02)  # absorbed instantly
        assert transfer.speed_bps is None

        for second in range(1, 5):
            transfer.note_progress(10_000_000 + second * 10_000_000, now=1000.02 + second)

        # Once the burst leaves the window the measured rate is the real one:
        # 10 MB/s, not a burst divided by a millisecond.
        assert transfer.speed_bps == pytest.approx(10_000_000, rel=0.01)

    def test_a_backwards_sample_restarts_the_measurement(self):
        transfer = FileTransfer(filepath="a.bin", direction="↓", size=1000)
        transfer.start_transfer("↓", now=10.0)
        transfer.note_progress(0, now=10.0)
        transfer.note_progress(500, now=11.0)
        transfer.note_progress(100, now=11.5)  # resume restarted the counter

        assert transfer.speed_bps is None

    def test_a_long_gap_re_anchors_the_rate(self):
        """After a pause/resume the measurement restarts at the new sample.

        A resumed upload's first sample jumps to the resumption offset; the
        minutes of idle must not fold into the rate window. A sample
        arriving after a gap that long re-anchors: the rate stays
        None until a second fresh sample exists.
        """
        transfer = FileTransfer(filepath="a.bin", direction="↑", size=20_000_000)
        transfer.start_transfer("↑", now=100.0)
        transfer.note_progress(11_000_000, now=100.0)  # resumed position
        assert transfer.speed_bps is None

        transfer.note_progress(11_524_288, now=104.5)  # 4.5 s gap → re-anchor
        assert transfer.speed_bps is None

        transfer.note_progress(12_048_576, now=104.75)  # fresh 0.25 s window
        assert transfer.speed_bps == pytest.approx(2_097_152)

    def test_stop_transfer_returns_the_row_to_rest(self):
        transfer = FileTransfer(filepath="a.bin", direction="↓", size=1000)
        transfer.start_transfer("↓", now=1.0)
        transfer.note_progress(0, now=1.0)
        transfer.note_progress(500, now=2.0)

        transfer.stop_transfer()

        assert transfer.status is TransferStatus.LOCAL
        assert transfer.direction == "—"
        assert transfer.bytes_transferred == 0
        assert transfer.speed_bps is None

    def test_eta_is_none_once_the_receiver_holds_every_byte(self):
        """``remaining == 0`` in flight is not a ``0s`` arrival: the row waits."""
        transfer = FileTransfer(filepath="a.bin", direction="↑", size=1_000_000)
        transfer.start_transfer("↑", now=1000.0)
        transfer.note_progress(0, now=1000.0)
        transfer.note_progress(500_000, now=1000.5)  # a real rate to project from
        assert transfer.eta_seconds is not None

        transfer.note_progress(1_000_000, now=1001.0)  # the receiver has every byte

        assert transfer.remaining == 0
        assert transfer.eta_seconds is None

    def test_a_receiver_sample_below_the_wire_sample_reanchors(self):
        """A serve's wire sample gives way to the peer's lower delivery count.

        The forward sample is the burst handed to the socket; when the peer's
        echo arrives lower, the measurement restarts instead of folding the two
        scales into one spurious rate.
        """
        transfer = FileTransfer(filepath="a.bin", direction="↑", size=2_000_000)
        transfer.start_transfer("↑", now=1000.0)
        transfer.note_progress(0, now=1000.0)
        transfer.note_progress(1_500_000, now=1000.25)  # wire burst handed off
        assert transfer.speed_bps == pytest.approx(6_000_000)

        transfer.note_progress(500_000, now=1000.5)  # the peer's lower echo

        assert transfer.speed_bps is None
        assert transfer.bytes_transferred == 500_000

        transfer.note_progress(1_000_000, now=1000.75)  # fresh 0.25 s window
        assert transfer.speed_bps == pytest.approx(2_000_000)


class TestLiveTransferProgress:
    """A progress event creates the row of a file that is not on disk yet."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def test_progress_creates_the_row_of_a_received_file(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.update_transfer_progress("incoming.bin", 512_000, 1_024_000, "download")
        table.refresh_view()  # flush the debounce

        assert table.model().rowCount() == 1
        assert table.row_operation(0) == "↓"
        assert _cell_text(table, 0, tt.COL_SIZE) == _format_size(1_024_000)
        pct = _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole)
        assert pct == 50

    def test_progress_keeps_the_on_disk_size_of_a_compressed_upload(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(
                filepath="big.bin",
                direction="↑",
                size=1_000_000,
                status=TransferStatus.TO_UPLOAD,
            )
        )
        table.update_transfer_progress("big.bin", 400_000, 400_000, "upload")
        table.refresh_view()

        assert table._transfers["big.bin"].size == 1_000_000  # the file
        assert table._transfers["big.bin"].total_bytes == 400_000  # the wire
        assert table.row_operation(0) == "↑"
        # The wire payload is fully handed over, but the peer has not confirmed
        # it: an in-flight upload never reads as finished.
        assert _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole) == 99

    def test_the_progress_cell_tells_a_screen_reader_its_percentage(self, qtbot):
        """The bar is painted, so the number must reach assistive technology."""
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.update_transfer_progress("incoming.bin", 256_000, 1_024_000, "download")
        table.update_transfer_progress("other.bin", 0, 0, "download")
        table.refresh_view()

        rows = {_cell_text(table, r, tt.COL_NAME): r for r in range(table.model().rowCount())}
        role = Qt.ItemDataRole.AccessibleTextRole
        assert _cell(table, rows["incoming.bin"], tt.COL_PROGRESS, role) == "25%"
        assert _cell(table, rows["other.bin"], tt.COL_PROGRESS, role) == ""

    def test_a_download_still_reaches_100(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.update_transfer_progress("incoming.bin", 1_024_000, 1_024_000, "download")
        table.refresh_view()

        # The bytes are on disk, so the bar may say the transfer is done (the
        # row itself still ends on the terminal event).
        assert _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole) == 100

    def test_an_upload_reaches_100_only_when_the_row_ends(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.update_transfer_progress("out.bin", 1_024_000, 1_024_000, "upload")
        table.refresh_view()
        assert _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole) == 99

        table.update_file_status("out.bin", "synced", size=1_024_000)
        table.refresh_view()
        assert _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole) == -1

    def test_a_trailing_progress_sample_does_not_reopen_a_synced_upload(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.update_transfer_progress("out.bin", 1_024_000, 1_024_000, "upload")
        table.update_file_status("out.bin", "synced", size=1_024_000)
        assert table._transfers["out.bin"].status is TransferStatus.SYNCED

        # The peer echoes progress asynchronously from the upload commit, so a
        # trailing sample can trail the terminal event: it must not restart the
        # finished row (which would strand it at the upload cap).
        table.update_transfer_progress("out.bin", 1_000_000, 1_024_000, "upload")
        table.refresh_view()

        assert table._transfers["out.bin"].status is TransferStatus.SYNCED
        assert _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole) == -1

    @pytest.mark.parametrize(
        ("op", "status"),
        [("upload", TransferStatus.UPLOADING), ("download", TransferStatus.DOWNLOADING)],
    )
    def test_a_new_attempt_reopens_a_synced_row(self, qtbot, op, status):
        """A live change re-transfers a synced file without announcing a plan."""
        table = self._table(qtbot)
        table.update_transfer_progress("a.bin", 1000, 1000, op, "first")
        table.note_transfer_completed("first")
        table.update_file_status("a.bin", "synced", size=1000)

        table.update_transfer_progress("a.bin", 900, 1000, op, "first")
        assert table._transfers["a.bin"].status is TransferStatus.SYNCED

        table.update_transfer_progress("a.bin", 100, 1000, op, "second")
        row = table._transfers["a.bin"]
        assert (row.status, row.bytes_transferred) == (status, 100)

        # The first attempt's echo cannot move the row of the second either.
        table.update_transfer_progress("a.bin", 950, 1000, op, "first")
        assert row.bytes_transferred == 100

    def test_the_completed_attempts_are_bounded(self, qtbot, monkeypatch):
        from hsync_desktop.file_panel import transfer_table as tt

        monkeypatch.setattr(tt, "_ENDED_TRANSFERS_MAX", 2)
        table = self._table(qtbot)
        for transfer_id in ("a", "b", "", "c"):
            table.note_transfer_completed(transfer_id)

        assert list(table._ended_transfers) == ["b", "c"]

    def test_a_preview_status_resolves_a_stale_in_flight_row(self, qtbot):
        from hsync_desktop.file_panel.models import IN_FLIGHT_STALE_SECONDS

        table = self._table(qtbot)
        table.update_transfer_progress("out.bin", 500, 1_000, "upload")
        assert table._transfers["out.bin"].status is TransferStatus.UPLOADING

        # While the transfer is live, a dry-run answer never overrides it.
        table.update_file_status("out.bin", "synced", preview=True)
        assert table._transfers["out.bin"].status is TransferStatus.UPLOADING

        # Once its terminal event is lost and the row goes stale, the engine's
        # status answer (a preview) resolves the frozen row.
        table._transfers["out.bin"].last_progress_at -= IN_FLIGHT_STALE_SECONDS + 1
        table.update_file_status("out.bin", "synced", preview=True)
        table.refresh_view()

        assert table._transfers["out.bin"].status is TransferStatus.SYNCED

    def test_a_folder_still_uploading_a_child_is_never_finished(self, qtbot):
        table = self._table(qtbot)
        child = FileTransfer(filepath="sub/in.bin", direction="↑", size=1024)
        child.start_transfer("↑")
        child.note_progress(1024)

        data = table._aggregate_folder([child])

        assert data["progress"] == 99

    def test_a_folder_of_downloads_reaches_100(self, qtbot):
        table = self._table(qtbot)
        child = FileTransfer(filepath="sub/in.bin", direction="↓", size=1024)
        child.start_transfer("↓")
        child.note_progress(1024)

        data = table._aggregate_folder([child])

        assert data["progress"] == 100

    def test_a_folder_aggregates_the_time_left_of_its_children(self, qtbot):
        """The folder row carries an arrival estimate of its own.

        A folder row is synthetic, so the Time left column has nothing to read
        from a ``FileTransfer``; the aggregate (remaining wire bytes over the
        summed rate of the moving children) is what the column shows.
        """
        table = self._table(qtbot)
        moving = FileTransfer(filepath="sub/in.bin", direction="↓", size=4000)
        moving.start_transfer("↓", now=1000.0)
        moving.progress_total = 4000
        moving.note_progress(1000, now=1000.0)
        moving.note_progress(3000, now=1000.5)  # 2000 B in 0.5 s -> 4000 B/s
        queued = FileTransfer(filepath="sub/next.bin", direction="↓", size=1000)

        data = table._aggregate_folder([moving, queued])

        # 4000 + 1000 bytes to move, 3000 already moved: 2000 left at 4000 B/s.
        assert data["eta"] == pytest.approx(0.5)

    def test_a_folder_row_shows_a_time_left(self, qtbot):
        """The default (folder) view shows the column while children move.

        Regression: the column stayed empty for every folder row because only a
        file's own ``eta_seconds`` was considered, so a sync in progress looked
        like it had no estimate at all.
        """
        import time

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.update_transfer_progress("sub/in.bin", 1_000_000, 200_000_000, "download")
        time.sleep(0.2)
        table.update_transfer_progress("sub/in.bin", 2_000_000, 200_000_000, "download")
        table.refresh_view()

        text = _cell_text(table, 0, tt.COL_ETA)

        assert text and text != "0s", text

    def test_a_completed_download_shows_the_final_size(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.update_transfer_progress("incoming.bin", 512, 1024, "download")
        table.update_file_status("incoming.bin", "synced", size=1024, mtime=1.0)
        table.refresh_view()  # flush the debounce

        assert _cell_text(table, 0, tt.COL_SIZE) == _format_size(1024)
        assert _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole) == -1
        assert _cell_text(table, 0, tt.COL_SPEED) == ""

    def test_a_failed_transfer_flags_the_row_as_error(self, qtbot):
        from PySide6.QtCore import Qt

        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.update_transfer_progress("incoming.bin", 512, 1024, "download")
        table.mark_failed("incoming.bin")

        assert table._transfers["incoming.bin"].status is TransferStatus.ERROR
        assert _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole) == -1
        assert _cell_text(table, 0, tt.COL_SPEED) == ""

    def test_a_retried_transfer_clears_an_error_row(self, qtbot):
        """The error is the last known outcome, not a permanent flag.

        A transfer that fails and is then retried (or delivered by another
        device) must close its row: the progress of the retry ends the error
        state, and so does the terminal ``synced`` the client reports.
        """
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.file_panel.models import TransferStatus

        table = self._table(qtbot)
        table.update_transfer_progress("flaky.bin", 512, 1024, "upload")
        table.mark_failed("flaky.bin")

        # The retry reports progress again...
        table.update_transfer_progress("flaky.bin", 1024, 1024, "upload")
        assert table._transfers["flaky.bin"].status is TransferStatus.UPLOADING

        # ...and its terminal status closes the row for good.
        table.update_file_status("flaky.bin", "synced", size=1024)
        assert table._transfers["flaky.bin"].status is TransferStatus.SYNCED
        assert _cell(table, 0, tt.COL_PROGRESS, Qt.ItemDataRole.UserRole) == -1

    def test_stop_clears_in_flight_rows(self, qtbot, tmp_path):
        table = self._table(qtbot)
        (tmp_path / "kept.bin").write_bytes(b"abcd")
        table.update_transfer_progress("kept.bin", 2, 4, "download")
        table.update_transfer_progress("gone.bin", 2, 4, "download")

        table.clear_transient_progress(str(tmp_path))

        assert "gone.bin" not in table._transfers
        assert table._transfers["kept.bin"].status is TransferStatus.LOCAL

    def test_preview_status_does_not_downgrade_an_in_flight_row(self, qtbot):
        """A preview must not hide the progress of an active transfer, while a
        real completion still applies."""
        table = self._table(qtbot)
        table.update_transfer_progress("up.bin", 1, 10, "upload")

        table.update_file_status("up.bin", "synced", size=10, preview=True)
        assert table._transfers["up.bin"].status is TransferStatus.UPLOADING

        table.update_file_status("up.bin", "synced", size=10)
        assert table._transfers["up.bin"].status is TransferStatus.SYNCED


class TestStalledInFlightRows:
    """An in-flight row the engine stopped reporting on is asked about once."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def test_a_fresh_in_flight_row_is_not_stale(self, qtbot):
        table = self._table(qtbot)
        table.update_transfer_progress("out.bin", 1, 10, "upload")

        assert table.stale_in_flight_paths(now=time(), timeout=60.0) == []

    def test_a_row_silent_for_the_timeout_is_stale(self, qtbot):
        table = self._table(qtbot)
        table.update_transfer_progress("out.bin", 1, 10, "upload")
        table._transfers["out.bin"].last_progress_at = 1000.0

        assert table.stale_in_flight_paths(now=1100.0, timeout=60.0) == ["out.bin"]

    def test_an_upload_at_the_wire_total_awaits_the_commit_after_the_grace(self, qtbot):
        """Handing over every byte is not a commit: only the terminal event is."""
        table = self._table(qtbot)
        table.update_transfer_progress("out.bin", 5, 10, "upload", "t1")
        table.update_transfer_progress("out.bin", 10, 10, "upload", "t1")
        row = table._transfers["out.bin"]
        row.last_progress_at = time() - 4.0

        table._flag_awaited_commits()

        assert row.status is TransferStatus.UPLOADING
        assert row.status_key == "detail.awaiting_confirmation"
        assert row.speed_bps is None
        assert not table._upload_commit_timer.isActive()

        # The receiver's own count is behind: the row is moving again.
        table.update_transfer_progress("out.bin", 4, 10, "upload", "t1")
        assert row.status_key == "detail.uploading"

        table.update_file_status("out.bin", "synced", size=10)
        assert row.status_key == "detail.synced"

    def test_a_folder_awaiting_a_commit_claims_no_speed(self, qtbot):
        table = self._table(qtbot)
        table.update_transfer_progress("d/out.bin", 10, 10, "upload", "t1")
        table._transfers["d/out.bin"].awaiting_commit = True
        meter = models.FolderRateMeter()
        meter.wire.rate = meter.work.rate = 1000.0

        data = table._aggregate_folder(list(table._transfers.values()), meter=meter)

        assert (data["speed"], data["eta"]) == (0.0, None)

    def test_a_row_that_left_flight_is_not_stale(self, qtbot):
        table = self._table(qtbot)
        table.update_transfer_progress("out.bin", 1, 10, "upload")
        table._transfers["out.bin"].last_progress_at = 1000.0
        table.update_file_status("out.bin", "synced", size=10)

        assert table.stale_in_flight_paths(now=1100.0, timeout=60.0) == []

    def test_a_stopped_row_forgets_its_samples(self, qtbot, tmp_path):
        table = self._table(qtbot)
        (tmp_path / "out.bin").write_bytes(b"x")
        table.update_transfer_progress("out.bin", 1, 10, "upload")
        table._transfers["out.bin"].last_progress_at = 1000.0

        table.clear_transient_progress(str(tmp_path))

        assert table._transfers["out.bin"].status is TransferStatus.LOCAL
        assert table._transfers["out.bin"].last_progress_at == 0.0


class TestStalledRowRefreshRequest:
    """The panel asks the engine once per stall, so a frozen bar always ends."""

    @staticmethod
    def _panel(qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        return panel

    def test_the_panel_asks_once_per_stall(self, qtbot, monkeypatch):
        import hsync_desktop.file_panel.panel as panel_mod

        panel = self._panel(qtbot)
        panel._table.update_transfer_progress("out.bin", 1, 10, "upload")
        panel._table._transfers["out.bin"].last_progress_at = 1000.0
        monkeypatch.setattr(panel_mod, "time", lambda: 1100.0)
        asked: list[str] = []
        panel.scan_found_new_files.connect(lambda: asked.append("asked"))

        panel._request_status_for_stalled_rows()
        panel._request_status_for_stalled_rows()

        assert asked == ["asked"]

    def test_a_continuing_stall_is_re_checked(self, qtbot, monkeypatch):
        """The refresh can fail with the link down: the row is asked again."""
        import hsync_desktop.file_panel.panel as panel_mod

        panel = self._panel(qtbot)
        panel._table.update_transfer_progress("out.bin", 1, 10, "upload")
        panel._table._transfers["out.bin"].last_progress_at = 1000.0
        monkeypatch.setattr(panel_mod, "time", lambda: 1100.0)
        asked: list[str] = []
        panel.scan_found_new_files.connect(lambda: asked.append("asked"))
        panel._request_status_for_stalled_rows()

        # Still stalled and still inside the re-check window: no second request.
        panel._request_status_for_stalled_rows()
        assert asked == ["asked"]

        monkeypatch.setattr(panel_mod, "time", lambda: 1100.0 + 300.0)
        panel._request_status_for_stalled_rows()

        assert asked == ["asked", "asked"]

    def test_a_fresh_sample_lets_the_next_stall_ask_again(self, qtbot, monkeypatch):
        import hsync_desktop.file_panel.panel as panel_mod

        panel = self._panel(qtbot)
        panel._table.update_transfer_progress("out.bin", 1, 10, "upload")
        panel._table._transfers["out.bin"].last_progress_at = 1000.0
        monkeypatch.setattr(panel_mod, "time", lambda: 1100.0)
        asked: list[str] = []
        panel.scan_found_new_files.connect(lambda: asked.append("asked"))
        panel._request_status_for_stalled_rows()

        # The engine reports again: the row is not stalled any more.
        panel._table._transfers["out.bin"].last_progress_at = 1100.0
        panel._request_status_for_stalled_rows()
        # …and stalls again later.
        panel._table._transfers["out.bin"].last_progress_at = 1200.0
        monkeypatch.setattr(panel_mod, "time", lambda: 1300.0)
        panel._request_status_for_stalled_rows()

        assert asked == ["asked", "asked"]


class TestReloadKeepsClassifications:
    """A local rescan rebuilds the tree: it must not wipe what the engine said.

    ``TransferStatus.LOCAL`` is the only claim a scan can make ("exists here,
    status unknown"), so a scanned row may never downgrade a classified one.
    Losing them turned every row grey after a drag & drop import, and they came
    back only with the next comparison.
    """

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/base")
        return table

    @staticmethod
    def _scanned(filepath, size=10, mtime=1.0):
        """The placeholder row a directory scan emits for one path."""
        return FileTransfer(
            filepath=filepath,
            direction="—",
            size=size,
            status=TransferStatus.LOCAL,
            mtime=mtime,
        )

    def test_the_snapshot_keeps_only_classified_rows(self, qtbot):
        table = self._table(qtbot)
        table.add_transfers_batch([self._scanned("plain.txt")])
        table.update_file_status("kept.txt", "synced")

        assert set(table.status_snapshot()) == {"kept.txt"}

    def test_a_scanned_row_keeps_the_known_classification(self, qtbot):
        table = self._table(qtbot)
        table.update_file_status("a.txt", "synced", holders=2, devices=3)
        snapshot = table.status_snapshot()

        table.clear_transfers()
        table.add_transfers_batch([self._scanned("a.txt", size=99, mtime=5.0)], known=snapshot)

        row = table._transfers["a.txt"]
        assert row.status is TransferStatus.SYNCED
        assert (row.holders, row.devices) == (2, 3)
        # The filesystem facts are the scan's: it just read them.
        assert (row.size, row.mtime) == (99, 5.0)

    def test_a_classification_that_lands_during_the_scan_survives(self, qtbot):
        """The engine can classify a path between two scan batches."""
        table = self._table(qtbot)
        table.clear_transfers()
        table.update_file_status("a.txt", "to_upload")

        table.add_transfers_batch([self._scanned("a.txt")], known={})

        assert table._transfers["a.txt"].status is TransferStatus.TO_UPLOAD

    def test_an_unknown_path_stays_local(self, qtbot):
        table = self._table(qtbot)

        table.add_transfers_batch([self._scanned("new.txt")], known={})

        assert table._transfers["new.txt"].status is TransferStatus.LOCAL

    def test_a_rescan_never_downgrades_a_live_classification(self, qtbot):
        """Once classified, a row stays classified while it exists."""
        table = self._table(qtbot)
        table.update_file_status("a.txt", "synced")
        snapshot = table.status_snapshot()
        table.clear_transfers()
        table.add_transfers_batch([self._scanned("a.txt")], known=snapshot)

        table.add_transfers_batch([self._scanned("a.txt")])

        assert table._transfers["a.txt"].status is TransferStatus.SYNCED

    @pytest.mark.parametrize("keep_planned", [True, False])
    def test_a_reload_within_a_run_keeps_the_pending_downloads(self, qtbot, tmp_path, keep_planned):
        """They are not on disk, so the scan alone would drop them."""
        from hsync_desktop.file_panel import FilePanel

        (tmp_path / ".hsyncignore").write_text("*.skip\n", encoding="utf-8")
        panel = FilePanel()
        qtbot.addWidget(panel)
        panel.load_local_files(str(tmp_path))
        qtbot.waitUntil(lambda: panel._scan_thread is None, timeout=5000)
        panel.update_file_status("d/new.bin", "to_download", 10, preview=True)
        panel.update_file_status("d/new.skip", "to_download", 10, preview=True)
        panel.update_file_status("gone.bin", "synced", 10)

        panel.load_local_files(str(tmp_path), keep_planned=keep_planned)
        qtbot.waitUntil(lambda: panel._scan_thread is None, timeout=5000)

        rows = panel.table._transfers
        assert ("d/new.bin" in rows) is keep_planned
        assert "d/new.skip" not in rows
        assert "gone.bin" not in rows
        panel.clear()

    def test_a_reload_keeps_the_classifications(self, qtbot, tmp_path):
        """The reload after an import (or a scoped Send now) keeps them."""
        from hsync_desktop.file_panel import FilePanel

        (tmp_path / "a.txt").write_text("x", encoding="utf-8")
        panel = FilePanel()
        qtbot.addWidget(panel)
        panel.load_local_files(str(tmp_path))
        qtbot.waitUntil(lambda: panel._scan_thread is None, timeout=5000)
        panel.update_file_status("a.txt", "synced")

        panel.load_local_files(str(tmp_path))
        qtbot.waitUntil(lambda: panel._scan_thread is None, timeout=5000)

        assert panel._table._transfers["a.txt"].status is TransferStatus.SYNCED

    def test_a_reload_of_another_folder_starts_clean(self, qtbot, tmp_path):
        """Statuses are keyed by relative path: another base has its own."""
        from hsync_desktop.file_panel import FilePanel

        first = tmp_path / "first"
        second = tmp_path / "second"
        for folder in (first, second):
            folder.mkdir()
            (folder / "a.txt").write_text("x", encoding="utf-8")
        panel = FilePanel()
        qtbot.addWidget(panel)
        panel.load_local_files(str(first))
        qtbot.waitUntil(lambda: panel._scan_thread is None, timeout=5000)
        panel.update_file_status("a.txt", "synced")

        panel.load_local_files(str(second))
        qtbot.waitUntil(lambda: panel._scan_thread is None, timeout=5000)

        assert panel._table._transfers["a.txt"].status is TransferStatus.LOCAL


class TestMultiSelection:
    """More than one row can be selected, and the actions follow the selection.

    Every action either applies to the whole selection or is disabled, so a
    mis-click can never silently act on a row the user did not mean to touch.
    """

    @staticmethod
    def _table(qtbot, *filepaths, base="/share"):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory(base)
        for filepath in filepaths:
            table.add_transfer(
                FileTransfer(
                    filepath=filepath,
                    direction="—",
                    size=1,
                    status=TransferStatus.LOCAL,
                )
            )
        table.resize(400, 300)
        table.show()
        qtbot.wait(1)
        return table

    @staticmethod
    def _action(menu, key):
        from hsync_desktop.i18n import tr

        return next(a for a in menu.actions() if not a.isSeparator() and a.text() == tr(key))

    @staticmethod
    def _select(table, *rows):
        from PySide6.QtCore import QItemSelectionModel

        model = table.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        for row in rows:
            model.select(table.model().index(row, 0), flags)

    def test_the_table_supports_extended_selection(self, qtbot):
        from PySide6.QtWidgets import QAbstractItemView

        table = self._table(qtbot, "a.bin", "b.bin")

        assert table.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection

    def test_every_selected_row_is_returned(self, qtbot):
        table = self._table(qtbot, "a.bin", "b.bin", "c.bin")

        self._select(table, 0, 2)

        assert {transfer.filepath for transfer in table.selected_transfers()} == {
            "a.bin",
            "c.bin",
        }
        assert table.selection_count() == 2

    def test_a_selection_change_is_published(self, qtbot):
        table = self._table(qtbot, "a.bin", "b.bin")
        seen: list[list[str]] = []
        table.selected_rows_changed.connect(
            lambda transfers: seen.append([t.filepath for t in transfers])
        )

        table.selectRow(0)

        assert seen == [["a.bin"]]

    def test_the_selection_survives_a_refresh(self, qtbot):
        table = self._table(qtbot, "a.bin", "b.bin", "c.bin")
        table.restore_view("", ["a.bin", "c.bin"])

        table.refresh_view()

        assert {transfer.filepath for transfer in table.selected_transfers()} == {
            "a.bin",
            "c.bin",
        }

    def test_a_restored_row_that_disappeared_is_dropped(self, qtbot):
        table = self._table(qtbot, "a.bin")

        table.restore_view("", ["gone.bin", "a.bin"])

        assert {transfer.filepath for transfer in table.selected_transfers()} == {"a.bin"}

    def test_the_context_menu_acts_on_every_selected_row(self, qtbot):
        table = self._table(qtbot, "a.bin", "b.bin")
        self._select(table, 0, 1)

        menu = table._build_file_context_menu(table.visualRect(table.model().index(0, 0)).center())

        assert menu is not None
        assert self._action(menu, "ctx.trash").isEnabled()
        # Rename is inherently single-target.
        assert not self._action(menu, "ctx.rename").isEnabled()
        assert not self._action(menu, "ctx.open_with").isEnabled()

    def test_right_clicking_outside_the_selection_targets_that_row(self, qtbot):
        table = self._table(qtbot, "a.bin", "b.bin")
        self._select(table, 0)

        menu = table._build_file_context_menu(table.visualRect(table.model().index(1, 0)).center())

        assert menu is not None
        assert self._action(menu, "ctx.rename").isEnabled()

    def test_send_receive_are_disabled_across_folders(self, qtbot):
        table = self._table(qtbot, "dir1/a.bin", "dir2/b.bin")
        self._select(table, 0, 1)

        menu = table._build_file_context_menu(table.visualRect(table.model().index(0, 0)).center())

        assert menu is not None
        from hsync_desktop.i18n import tr

        send = self._action(menu, "action.send_now")
        assert not send.isEnabled()
        assert send.toolTip() == tr("tip.send_receive_same_folder")

    def test_send_receive_are_enabled_for_files_in_one_folder(self, qtbot):
        table = self._table(qtbot, "a.bin", "b.bin")
        self._select(table, 0, 1)

        menu = table._build_file_context_menu(table.visualRect(table.model().index(0, 0)).center())

        assert menu is not None
        assert self._action(menu, "action.send_now").isEnabled()
        assert self._action(menu, "action.receive_now").isEnabled()

    def _trashing_table(self, qtbot, monkeypatch, *paths, ok=True, message=""):
        """A table whose deletes go through one recorded ``hsync trash add``."""
        import hsync_desktop.file_panel.transfer_table as tt
        from hsync_desktop.engine import TrashAddResult

        table = self._table(qtbot, *paths)
        table.set_base_directory("/share")
        calls: list[tuple[str, str, tuple[str, ...]]] = []

        def fake_trash_add(binary, folder, batch):
            batches = tuple(batch)
            calls.append((binary, folder, batches))
            if ok:
                return TrashAddResult(ok=True, added=batches)
            return TrashAddResult(ok=True, failed=tuple((path, message) for path in batches))

        monkeypatch.setattr(tt, "find_hsync_binary", lambda: "/usr/bin/hsync")
        monkeypatch.setattr(tt, "trash_add", fake_trash_add)
        monkeypatch.setattr(tt, "_confirm_dialog", lambda *a, **k: True)
        return table, calls, tt

    @staticmethod
    def _settle_trash(qtbot, table):
        qtbot.waitUntil(lambda: not table._trash_batch, timeout=5000)

    def test_trash_many_parks_every_entry_in_one_client_call(self, qtbot, monkeypatch):
        """The whole selection travels in one process, off the UI thread."""
        table, calls, _tt = self._trashing_table(qtbot, monkeypatch, "a.bin", "b.bin")

        table._trash_many(list(table.selected_transfers()) or [])
        assert calls == []  # nothing selected, nothing moved

        self._select(table, 0, 1)
        table._trash_many(table.selected_transfers())
        self._settle_trash(qtbot, table)

        assert len(calls) == 1
        _binary, folder, batch = calls[0]
        assert [os.path.basename(path) for path in batch] == ["a.bin", "b.bin"]
        assert folder == "/share"
        assert table.model().rowCount() == 0

    def test_trash_many_drops_only_the_entries_that_moved(self, qtbot, monkeypatch):
        """A partial refusal keeps the rows the client could not park."""
        from hsync_desktop.engine import TrashAddResult

        table, calls, tt = self._trashing_table(qtbot, monkeypatch, "a.bin", "b.bin")

        def partial(binary, folder, batch):
            paths = tuple(batch)
            calls.append((binary, folder, paths))
            return TrashAddResult(
                ok=True, added=(paths[0],), failed=((paths[1], "Cannot move it: boom."),)
            )

        monkeypatch.setattr(tt, "trash_add", partial)
        shown: list[str] = []
        monkeypatch.setattr(tt.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))

        self._select(table, 0, 1)
        table._trash_many(table.selected_transfers())
        self._settle_trash(qtbot, table)

        assert table.model().rowCount() == 1
        assert shown == [tr("ctx.trash_many_failed", 1)]

    def test_a_cancelled_confirmation_moves_nothing(self, qtbot, monkeypatch):
        table, calls, tt = self._trashing_table(qtbot, monkeypatch, "a.bin")
        monkeypatch.setattr(tt, "_confirm_dialog", lambda *a, **k: False)

        self._select(table, 0)
        table._trash_many(table.selected_transfers())

        assert calls == []
        assert table.model().rowCount() == 1

    def test_the_confirmation_states_the_scope_and_the_restore_path(self, qtbot, monkeypatch):
        """The dialog says when the removal applies and where the bytes stay."""
        from hsync_desktop.i18n import tr

        table, _calls, tt = self._trashing_table(qtbot, monkeypatch, "a.bin", "b.bin")
        shown: list[str] = []

        def capture(_parent, _title, message):
            shown.append(message)
            return False

        monkeypatch.setattr(tt, "_confirm_dialog", capture)

        self._select(table, 0, 1)
        table._trash_many(table.selected_transfers())

        assert shown == [tr("ctx.confirm_trash_many", 2)]
        question, _, scope = shown[0].partition("\n\n")
        assert question and scope, "the scope must be its own paragraph"
        # "Sync → Trash…" is the path the user restores from, in every locale.
        assert tr("menu.sync.trash") in scope

    def test_a_trash_with_no_run_active_reports_when_it_applies(self, qtbot, monkeypatch):
        """Rows parked while nothing runs announce the next cycle instead of vanishing."""
        table, _calls, _tt = self._trashing_table(qtbot, monkeypatch, "a.bin", "b.bin")
        seen: list[int] = []
        table.trash_queued.connect(seen.append)
        table.set_sync_active(False)

        self._select(table, 0, 1)
        table._trash_many(table.selected_transfers())
        self._settle_trash(qtbot, table)

        assert seen == [2]

    def test_a_trash_during_a_run_reports_nothing(self, qtbot, monkeypatch):
        """With a run active the current cycle applies the removal, so there is no queue."""
        table, _calls, _tt = self._trashing_table(qtbot, monkeypatch, "a.bin")
        seen: list[int] = []
        table.trash_queued.connect(seen.append)
        table.set_sync_active(True)

        self._select(table, 0)
        table._trash_many(table.selected_transfers())
        self._settle_trash(qtbot, table)

        assert seen == []

    def test_a_refused_move_reports_the_client_message(self, qtbot, monkeypatch):
        table, _calls, tt = self._trashing_table(
            qtbot, monkeypatch, "a.bin", ok=False, message="Cannot move it: boom"
        )
        shown: list[str] = []
        monkeypatch.setattr(tt.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))

        self._select(table, 0)
        table._trash_many(table.selected_transfers())
        self._settle_trash(qtbot, table)

        assert shown == [tr("ctx.error_trash").format(error="Cannot move it: boom")]
        # The row survives: nothing was moved.
        assert table.model().rowCount() == 1

    def test_without_the_client_nothing_is_moved(self, qtbot, monkeypatch):
        table, calls, tt = self._trashing_table(qtbot, monkeypatch, "a.bin")
        monkeypatch.setattr(tt, "find_hsync_binary", lambda: None)
        shown: list[str] = []
        monkeypatch.setattr(tt.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))

        self._select(table, 0)
        table._trash_many(table.selected_transfers())

        assert calls == []
        assert shown == [tr("ctx.trash_many_failed", 1)]
        assert table.model().rowCount() == 1

    def test_trash_many_is_refused_while_deletions_are_kept(self, qtbot, monkeypatch):
        """A device that keeps deletions never removes the local copy."""
        table, calls, tt = self._trashing_table(qtbot, monkeypatch, "a.bin")
        monkeypatch.setattr(tt, "get_deletion_policy", lambda: "keep")
        shown: list[str] = []
        monkeypatch.setattr(tt.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))

        self._select(table, 0)
        table._trash_many(table.selected_transfers())

        # No client call and no removed row: the peers would keep their copy and
        # the next sync would download the file back.
        assert calls == []
        assert table.model().rowCount() == 1
        assert shown == [tr("ctx.trash_inert")]

    def test_the_context_menu_explains_a_disabled_trash(self, qtbot, monkeypatch):
        """With deletions kept the trash action is greyed out and names the reason."""
        import hsync_desktop.file_panel.transfer_table as tt

        table = self._table(qtbot, "a.bin")
        monkeypatch.setattr(tt, "get_deletion_policy", lambda: "keep")
        self._select(table, 0)

        menu = table._build_file_context_menu(table.visualRect(table.model().index(0, 0)).center())

        assert menu is not None
        trash = self._action(menu, "ctx.trash")
        assert not trash.isEnabled()
        assert trash.toolTip() == tr("ctx.trash_inert")

    def test_copy_many_copies_every_entry(self, qtbot, tmp_path, monkeypatch):
        import hsync_desktop.file_panel.transfer_table as tt

        base = tmp_path / "share"
        base.mkdir()
        (base / "a.bin").write_bytes(b"a")
        (base / "b.bin").write_bytes(b"b")
        dest = tmp_path / "dest"
        dest.mkdir()
        table = self._table(qtbot, "a.bin", "b.bin", base=str(base))
        monkeypatch.setattr(tt.QFileDialog, "getExistingDirectory", lambda *a, **k: str(dest))
        monkeypatch.setattr(tt, "_confirm_dialog", lambda *a, **k: True)
        plans: list[list] = []
        table.copy_requested.connect(plans.append)

        self._select(table, 0, 1)
        table._copy_to_many(table.selected_transfers())

        assert [[(item.src, item.dest, item.replace) for item in plan] for plan in plans] == [
            [(str(base / name), str(dest / name), False) for name in ("a.bin", "b.bin")]
        ]


class TestUnknownTransferTotal:
    """A compressed serve reports an unknown total, never a wrong percentage.

    The sender moves wire bytes while the receiver counts the decompressed file:
    zstd emits most of the output early, so the two scales disagree badly (55%
    against 98%). The sender therefore reports a negative total, and the row — and
    the folder containing it — render an indeterminate bar.
    """

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/share")
        return table

    def test_a_negative_total_marks_the_row_unknown(self, qtbot):
        table = self._table(qtbot)

        table.update_transfer_progress("a.bin", 512, -1, "upload")

        transfer = table._transfers["a.bin"]
        assert transfer.total_bytes == -1
        assert transfer.eta_seconds is None

    def test_the_row_renders_no_percentage(self, qtbot):
        table = self._table(qtbot)

        table.update_transfer_progress("a.bin", 512, -1, "upload")

        assert table._model._row_progress(table._transfers["a.bin"], None, False) == -1

    def test_a_known_file_size_does_not_leak_back_as_the_total(self, qtbot):
        """The row exists from the local scan; its size must not become the scale."""
        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=10_000, status=TransferStatus.LOCAL)
        )

        table.update_transfer_progress("a.bin", 512, -1, "upload")

        assert table._transfers["a.bin"].total_bytes == -1
        assert table._model._row_progress(table._transfers["a.bin"], None, False) == -1

    def test_a_zero_total_keeps_the_previous_behaviour(self, qtbot):
        """Zero still means "keep the row's own size" (delta literal payloads)."""
        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="—", size=1_000, status=TransferStatus.LOCAL)
        )

        table.update_transfer_progress("a.bin", 500, 0, "download")

        assert table._transfers["a.bin"].total_bytes == 1_000

    def test_an_unknown_row_stays_in_the_folder_work(self, qtbot):
        """An unknown wire total has no measurable fraction, yet the file is work.

        Dropping it from the scale would make the folder bar fall back the
        moment the file completes and rejoins it at its full weight.
        """
        table = self._table(qtbot)
        table.update_file_status("dir/known.bin", "to_download", size=1_000)
        table.update_file_status("dir/unknown.bin", "to_upload", size=9_000)
        table.update_transfer_progress("dir/known.bin", 500, 1_000, "download")
        table.update_transfer_progress("dir/unknown.bin", 900, -1, "upload")
        rows = [table._transfers["dir/known.bin"], table._transfers["dir/unknown.bin"]]

        data = table._aggregate_folder(rows)

        assert data["work_bytes"] == 10_000
        assert data["progress"] == 5

        table.update_file_status("dir/unknown.bin", "synced", size=9_000)
        assert table._aggregate_folder(rows)["progress"] == 95


class TestFolderProgressStability:
    """A folder's bar, speed and time left follow its planned work, not the file in flight.

    Regression: the folder summed whatever its children held — files outside the
    transfer diluted the bar, a re-planned file kept the counters of its previous
    transfer, and the speed was the sum of per-file rates, which dropped to zero
    at every file boundary and never saw a file too small to produce a rate.
    """

    @pytest.fixture
    def clock(self, monkeypatch):
        from hsync_desktop.file_panel import models
        from hsync_desktop.file_panel import transfer_table as tt

        now = [1000.0]
        monkeypatch.setattr(models, "time", lambda: now[0])
        monkeypatch.setattr(tt, "time", lambda: now[0])
        return now

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/share")
        return table

    @staticmethod
    def _folder(table, name="dir"):
        table.refresh_view()
        assert table._cached_items is not None
        return next(fd for row, _transfer, fd in table._cached_items if row == name)

    def test_files_outside_the_transfer_do_not_dilute_the_bar(self, qtbot, clock):
        table = self._table(qtbot)
        table.update_file_status("dir/old.bin", "synced", size=500_000)
        table.update_file_status("dir/a.bin", "to_upload", size=100_000)
        table.update_file_status("dir/b.bin", "to_upload", size=100_000)
        table.update_transfer_progress("dir/a.bin", 40_000, 40_000, "upload")
        table.update_file_status("dir/a.bin", "synced", size=100_000)
        table.update_transfer_progress("dir/b.bin", 0, 40_000, "upload")

        assert self._folder(table)["progress"] == 50

    def test_a_compressed_child_does_not_rescale_the_bar(self, qtbot, clock):
        """The plan size is the scale: a smaller wire total keeps the file's share."""
        table = self._table(qtbot)
        table.update_file_status("dir/a.bin", "to_upload", size=100_000)
        table.update_file_status("dir/b.bin", "to_upload", size=300_000)
        table.update_transfer_progress("dir/a.bin", 20_000, 40_000, "upload")

        assert self._folder(table)["progress"] == 12  # 50% of 100k over 400k

    def test_a_replanned_file_does_not_reuse_its_old_counters(self, qtbot, clock):
        table = self._table(qtbot)
        table.update_file_status("dir/a.bin", "to_download", size=1_000)
        table.update_transfer_progress("dir/a.bin", 1_000, 1_000, "download")
        table.update_file_status("dir/a.bin", "synced", size=1_000)
        self._folder(table)  # the cycle ends: nothing is left to transfer

        table.update_file_status("dir/a.bin", "to_download", size=1_000)
        table.update_file_status("dir/b.bin", "to_download", size=1_000)
        seen = []
        for path in ("dir/b.bin", "dir/a.bin"):
            for moved in (0, 500, 1_000):
                clock[0] += 0.25
                table.update_transfer_progress(path, moved, 1_000, "download")
                seen.append(self._folder(table)["progress"])
            table.update_file_status(path, "synced", size=1_000)

        assert seen == sorted(seen)
        assert seen[0] == 0

    def test_a_new_cycle_starts_from_its_own_work(self, qtbot, clock):
        table = self._table(qtbot)
        table.update_file_status("dir/a.bin", "to_download", size=1_000)
        table.update_transfer_progress("dir/a.bin", 1_000, 1_000, "download")
        table.update_file_status("dir/a.bin", "synced", size=1_000)
        self._folder(table)

        table.update_file_status("dir/b.bin", "to_download", size=1_000)
        table.update_transfer_progress("dir/b.bin", 500, 1_000, "download")

        assert self._folder(table)["progress"] == 50

    def test_the_speed_holds_across_a_file_boundary(self, qtbot, clock):
        table = self._table(qtbot)
        for path in ("dir/a.bin", "dir/b.bin"):
            table.update_file_status(path, "to_download", size=1_000_000)
        for step in range(1, 11):
            clock[0] += 0.25
            table.update_transfer_progress("dir/a.bin", step * 100_000, 1_000_000, "download")
            self._folder(table)
        table.update_file_status("dir/a.bin", "synced", size=1_000_000)
        clock[0] += 0.25
        table.update_transfer_progress("dir/b.bin", 100_000, 1_000_000, "download")

        folder = self._folder(table)
        assert folder["speed"] == pytest.approx(400_000)
        # 1.9 MB of 2 MB still to come at 400 kB/s... 0.9 MB.
        assert folder["eta"] == pytest.approx(900_000 / 400_000)

    def test_the_share_estimate_holds_across_a_file_boundary(self, qtbot, clock):
        """The status bar's "left" estimate is measured like a folder row."""
        table = self._table(qtbot)
        for path in ("dir/a.bin", "other/b.bin"):
            table.update_file_status(path, "to_download", size=1_000_000)
        for step in range(1, 11):
            clock[0] += 0.25
            table.update_transfer_progress("dir/a.bin", step * 100_000, 1_000_000, "download")
            table.pending_transfer_totals()
        table.update_file_status("dir/a.bin", "synced", size=1_000_000)
        clock[0] += 0.25
        table.update_transfer_progress("other/b.bin", 100_000, 1_000_000, "download")

        remaining, eta = table.pending_transfer_totals()

        assert remaining == 900_000
        assert eta == pytest.approx(900_000 / 400_000)

    def test_a_failed_file_is_not_left_to_move(self, qtbot, clock):
        table = self._table(qtbot)
        table.update_file_status("dir/a.bin", "to_download", size=1_000)
        table.update_file_status("dir/b.bin", "to_download", size=3_000)
        table.update_transfer_progress("dir/a.bin", 500, 1_000, "download")
        table.mark_failed("dir/a.bin")

        assert table.pending_transfer_totals()[0] == 3_000

    def test_small_files_still_move_the_folder_speed(self, qtbot, clock):
        """A file done within one sample has no rate of its own."""
        table = self._table(qtbot)
        paths = [f"dir/{i}.bin" for i in range(8)]
        # A file still queued keeps the cycle open while the others complete.
        for path in [*paths, "dir/last.bin"]:
            table.update_file_status(path, "to_download", size=50_000)
        for path in paths:
            clock[0] += 0.25
            table.update_transfer_progress(path, 50_000, 50_000, "download")
            table.update_file_status(path, "synced", size=50_000)
            folder = self._folder(table)

        assert folder["speed"] == pytest.approx(200_000)

    def test_only_unknown_totals_give_an_indeterminate_bar(self, qtbot, clock):
        table = self._table(qtbot)
        table.update_file_status("dir/a.bin", "to_upload", size=9_000)
        table.update_transfer_progress("dir/a.bin", 900, -1, "upload")

        assert self._folder(table)["progress"] == -1


class TestSeveralDevices:
    """One row stands for a file sent to several devices at once."""

    SIZE = 100_000_000

    @pytest.fixture
    def clock(self, monkeypatch):
        from hsync_desktop.file_panel import models
        from hsync_desktop.file_panel import transfer_table as tt

        now = [1000.0]
        monkeypatch.setattr(tt, "time", lambda: now[0])
        monkeypatch.setattr(models, "time", lambda: now[0])
        return now

    def _table(self, qtbot, holders=0, devices=2):
        table = FileTransferTable()
        qtbot.addWidget(table)
        table.set_connected(True)
        self._verdict(table, "to_upload", holders, devices)
        return table

    def _verdict(self, table, status, holders, devices=2):
        table.update_file_status(
            "d/f.bin", status, size=self.SIZE, holders=holders, devices=devices, preview=True
        )

    def _send(self, table, percent, transfer_id, device=""):
        table.update_transfer_progress(
            "d/f.bin", self.SIZE * percent // 100, self.SIZE, "upload", transfer_id, device
        )

    def _group_table(self, qtbot, others):
        """A serving device whose file no comparison has covered yet."""
        table = FileTransferTable()
        qtbot.addWidget(table)
        table.set_connected(True)
        table.set_group_devices(others)
        return table

    def _share_file(self, table, tmp_path):
        """Put the row's file on disk and return a function that edits it."""
        table.set_base_directory(str(tmp_path))
        path = tmp_path / "d" / "f.bin"
        path.parent.mkdir()
        path.write_bytes(b"first")

        def edit():
            os.utime(path, ns=(0, path.stat().st_mtime_ns + 1_000_000))

        return edit

    @staticmethod
    def _row(table):
        return table._transfers["d/f.bin"]

    def _percent(self, table):
        return table._model._row_progress(self._row(table), None, False)

    def _status_text(self, table):
        return table._model._row_status(self._row(table), None, False)[0]

    def test_the_row_aggregates_the_devices(self, qtbot, clock):
        """Delivered share, summed speed, and the slowest device's time left."""
        table = self._table(qtbot)
        seen = []
        for tick in range(17):
            clock[0] = 1000.0 + tick * 0.25
            for transfer_id, per_tick in (("a", 2_500_000), ("b", 1_000_000)):
                table.update_transfer_progress(
                    "d/f.bin", tick * per_tick, self.SIZE, "upload", transfer_id
                )
                seen.append(self._percent(table))

        row = self._row(table)
        assert seen == sorted(seen)
        assert seen[-1] == 28  # (40 + 16) MB of 200 MB
        assert row.speed_bps == pytest.approx(14_000_000)
        assert row.eta_seconds == pytest.approx(84 / 4)

        folder = table._aggregate_folder([row])
        assert folder["progress"] == 28
        assert folder["speed"] == pytest.approx(14_000_000)
        assert folder["eta"] == pytest.approx(84 / 4)

    def test_a_device_joining_later_does_not_lower_the_bar(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 60, "a")
        assert self._percent(table) == 30

        self._send(table, 10, "b")
        assert self._percent(table) == 35

    def test_the_row_settles_with_the_last_device(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 100, "a")
        self._send(table, 40, "b")

        assert table.complete_attempt("d/f.bin", "a") is False
        # The device that finished publishes its inventory: the comparison that
        # follows reports the file held, while the other one still fetches it.
        self._verdict(table, "synced", holders=1)

        assert self._row(table).status is TransferStatus.UPLOADING
        assert self._percent(table) == 70
        assert self._status_text(table) == f"{tr('detail.uploading')} · 1/2"
        assert table.complete_attempt("d/f.bin", "b") is True

    def test_a_device_yet_to_start_keeps_the_progress(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 100, "a")

        assert table.complete_attempt("d/f.bin", "a") is False
        assert self._row(table).status is TransferStatus.TO_UPLOAD
        # A verdict computed before the first device published changes nothing.
        self._verdict(table, "to_upload", holders=0)
        assert self._percent(table) == 50

        self._send(table, 20, "b")
        assert self._row(table).status is TransferStatus.UPLOADING
        assert self._percent(table) == 60

    def test_a_device_served_elsewhere_is_not_awaited(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 60, "a")
        self._verdict(table, "synced", holders=1)

        assert self._percent(table) == 60
        assert table.complete_attempt("d/f.bin", "a") is True

    def test_a_device_that_never_fetches_does_not_hold_the_row(self, qtbot, clock):
        """A send-only device counts among the devices but asks for nothing."""
        table = self._table(qtbot)
        self._send(table, 100, "a")
        table.complete_attempt("d/f.bin", "a")
        self._verdict(table, "synced", holders=1)
        table.refresh_view()

        assert self._row(table).status is TransferStatus.SYNCED
        assert self._percent(table) == -1
        assert self._status_text(table).endswith("1/2")

    def test_a_device_starting_after_the_verdict_resumes_the_bar(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 100, "a")
        table.complete_attempt("d/f.bin", "a")
        self._verdict(table, "synced", holders=1)
        table.refresh_view()

        self._send(table, 10, "b")
        assert self._percent(table) == 55
        assert self._status_text(table).endswith("1/2")

    def test_a_file_without_a_verdict_expects_the_whole_group(self, qtbot, clock):
        table = self._group_table(qtbot, others=2)
        self._send(table, 60, "a")
        assert self._percent(table) == 30

        self._send(table, 10, "b")
        assert self._percent(table) == 35

    def test_an_edit_before_the_next_verdict_expects_every_device(self, qtbot, clock):
        table = self._group_table(qtbot, others=2)
        for transfer_id in ("a", "b"):
            self._send(table, 100, transfer_id)
        table.complete_attempt("d/f.bin", "a")
        assert table.complete_attempt("d/f.bin", "b") is True
        holders, devices = table.coverage_after("d/f.bin", sent=True)
        table.update_file_status(
            "d/f.bin", "synced", size=self.SIZE, holders=holders, devices=devices
        )

        self._send(table, 60, "a2")
        assert self._percent(table) == 30

    def test_a_received_file_expects_the_devices_but_its_sender(self, qtbot, clock):
        table = self._group_table(qtbot, others=3)
        assert table.coverage_after("d/f.bin", sent=False) == (1, 3)
        table.update_file_status("d/f.bin", "synced", size=self.SIZE, holders=1, devices=3)

        self._send(table, 50, "a")
        assert self._row(table).device_progress == (0, 2)

    def test_a_device_the_verdict_did_not_compare_is_expected(self, qtbot, clock):
        table = self._table(qtbot)
        self._verdict(table, "synced", holders=2)
        table.set_group_devices(3)

        self._send(table, 50, "newcomer")
        assert self._row(table).device_progress == (0, 1)

    def test_a_copy_overtaken_by_an_edit_is_missing_again(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 50, "a", device="A")
        self._send(table, 50, "b", device="B")

        table.postpone_attempt("d/f.bin", "a")
        assert self._percent(table) == 25
        assert self._status_text(table) == f"{tr('detail.uploading')} · 0/2"

        self._send(table, 10, "a2", device="A")
        assert self._percent(table) == 30

    def test_an_edit_under_a_send_takes_back_the_delivered_copies(self, qtbot, clock, tmp_path):
        """Their progress belongs to a version nobody needs any more."""
        table = self._table(qtbot)
        edit = self._share_file(table, tmp_path)
        self._send(table, 100, "a", device="A")
        table.complete_attempt("d/f.bin", "a")
        self._send(table, 50, "b", device="B")

        edit()
        table.postpone_attempt("d/f.bin", "b")

        row = self._row(table)
        assert row.status is TransferStatus.TO_UPLOAD
        assert (row.bytes_transferred, row.device_progress) == (0, (0, 2))

    def test_folder_time_left_follows_the_device_that_ends_last(self, qtbot, clock):
        """Files fetched in parallel share a device's bandwidth, so their own
        estimates (here 40 s each for the slow device) must not be the folder's."""
        table = self._group_table(qtbot, 2)
        size = 40_000_000
        names = [f"d/{i}.bin" for i in range(4)]
        for name in names:
            table.update_file_status(
                name, "to_upload", size=size, holders=0, devices=2, preview=True
            )
        # The fast device gets 8 MB/s and the slow one 4 MB/s, split over two files each.
        for tick in range(21):
            clock[0] = 1000.0 + tick * 0.25
            for device, rate in (("fast", 4_000_000), ("slow", 2_000_000)):
                for name in names[:2]:
                    table.update_transfer_progress(
                        name, int(tick * 0.25 * rate), size, "upload", device + name, device
                    )

        files = [table._transfers[name] for name in names]
        eta = table._aggregate_folder(files, now=clock[0])["eta"]
        # Slow device: 160 MB to get, 20 MB delivered in 5 s.
        assert eta == pytest.approx(35, rel=0.05)

    def test_a_device_fetching_again_does_not_count_twice(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 100, "a", device="A")
        table.complete_attempt("d/f.bin", "a")

        self._send(table, 10, "a2", device="A")
        assert self._percent(table) == 5
        assert table.complete_attempt("d/f.bin", "a2") is False
        assert self._row(table).device_progress == (1, 2)

    def test_an_edit_asks_again_the_devices_already_served(self, qtbot, clock, tmp_path):
        table = self._table(qtbot)
        edit = self._share_file(table, tmp_path)
        self._send(table, 100, "a", device="A")
        table.complete_attempt("d/f.bin", "a")
        edit()

        self._send(table, 10, "b", device="B")
        assert self._row(table).device_progress == (0, 2)
        assert self._percent(table) == 5
        assert table.complete_attempt("d/f.bin", "b") is False

    def test_a_copy_overtaken_by_an_edit_is_not_a_delivery(self, qtbot, clock, tmp_path):
        table = self._table(qtbot)
        edit = self._share_file(table, tmp_path)
        self._send(table, 50, "a", device="A")
        edit()
        self._send(table, 10, "b", device="B")

        assert table.complete_attempt("d/f.bin", "a") is False
        assert self._row(table).device_progress == (0, 2)

    def test_a_failed_copy_waits_for_its_own_device(self, qtbot, clock):
        table = self._table(qtbot, devices=3)
        self._send(table, 40, "a", device="A")
        self._send(table, 40, "b", device="B")
        table.mark_failed("d/f.bin", "a")

        self._send(table, 10, "c", device="C")
        assert self._row(table).has_failed_attempt
        self._send(table, 10, "a2", device="A")
        assert not self._row(table).has_failed_attempt
        assert self._row(table).device_progress == (0, 3)

    @pytest.mark.parametrize("reports", [True, False])
    def test_a_stalled_device_leaves_no_time_left(self, qtbot, clock, reports):
        """Neither a frozen counter nor silence has an arrival time."""
        table = self._table(qtbot)
        self._send(table, 10, "b")
        for tick in range(13):
            clock[0] = 1000.0 + tick
            self._send(table, tick * 5, "a")
            if reports:
                self._send(table, 10, "b")

        row = self._row(table)
        assert row.speed_bps == pytest.approx(5_000_000)
        assert row.eta_seconds is None
        assert table._aggregate_folder([row])["eta"] is None

    def test_a_failure_leaves_the_other_device_running(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 30, "a")
        self._send(table, 50, "b")

        table.mark_failed("d/f.bin", "a")
        assert self._row(table).status is TransferStatus.UPLOADING
        assert self._percent(table) == 40
        assert self._status_text(table).endswith(tr("status.error"))

        # The retry takes the place of the failed copy instead of adding a third.
        self._send(table, 30, "a2")
        assert self._row(table).device_progress == (0, 2)
        assert self._percent(table) == 40
        assert not self._status_text(table).endswith(tr("status.error"))

    def test_a_failure_surfaces_once_the_others_are_done(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 30, "a")
        self._send(table, 100, "b")
        table.mark_failed("d/f.bin", "a")

        assert table.complete_attempt("d/f.bin", "b") is False
        assert self._row(table).status is TransferStatus.ERROR

    def test_a_live_edit_expects_every_device(self, qtbot, clock):
        table = self._table(qtbot)
        self._verdict(table, "synced", holders=2)

        self._send(table, 60, "a")
        assert self._percent(table) == 30

    def test_an_untagged_sample_cannot_move_a_shared_row(self, qtbot, clock):
        table = self._table(qtbot)
        self._send(table, 40, "a")
        self._send(table, 20, "b")
        self._send(table, 90, "")

        assert self._percent(table) == 30

    def test_a_silent_device_stops_counting_towards_the_speed(self, qtbot, clock):
        table = self._table(qtbot)
        for tick in range(5):
            clock[0] = 1000.0 + tick
            self._send(table, tick * 5, "a")
            self._send(table, tick * 2, "b")
        for tick in range(5, 10):
            clock[0] = 1000.0 + tick
            self._send(table, tick * 2, "b")

        assert self._row(table).speed_bps == pytest.approx(2_000_000)

    def test_a_new_download_attempt_replaces_the_previous_one(self, qtbot, clock):
        table = FileTransferTable()
        qtbot.addWidget(table)
        table.update_transfer_progress("in.bin", 80, 100, "download", "first")
        table.update_transfer_progress("in.bin", 10, 100, "download", "second")

        row = table._transfers["in.bin"]
        assert (row.bytes_transferred, row.total_bytes) == (10, 100)


class TestRateMeter:
    def test_a_monotonic_counter_absorbs_a_decrease(self):
        """A child restarting lowers a folder's sum; the window keeps measuring."""
        from hsync_desktop.file_panel.models import RateMeter

        meter = RateMeter(1.0, monotonic=True)
        for t, value in ((0.0, 0), (0.5, 500), (1.0, 1_000), (1.25, 200), (1.5, 450)):
            meter.note(value, t)

        # Window 0.5 → 1.5 s: +500, then +0 across the restart, then +250.
        assert meter.rate == pytest.approx(750)

    def test_a_plain_counter_restarts_on_a_decrease(self):
        from hsync_desktop.file_panel.models import RateMeter

        meter = RateMeter(1.0)
        meter.note(0, 0.0)
        meter.note(1_000, 1.0)
        meter.note(100, 1.25)

        assert meter.rate is None


class TestFolderDirection:
    """A folder names what it is doing: sending, receiving, or both.

    The folder row is an aggregate, so it used to say only "Syncing" and leave the
    Direction column empty, while its files carried the arrow: watching a folder
    sync made it impossible to tell an upload from a download.
    """

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/share")
        return table

    @staticmethod
    def _child(filepath, direction, status):
        child = FileTransfer(filepath=filepath, direction=direction, size=100)
        child.status = status
        return child

    def _folder(self, table, *children):
        return table._aggregate_folder(list(children))

    def test_an_uploading_folder_sends(self, qtbot):
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        data = self._folder(table, self._child("dir/a.bin", "↑", TransferStatus.UPLOADING))

        assert data["sending"] == 1 and data["receiving"] == 0
        assert data["status_key"] == "folder.status.sending"
        assert tr(data["status_key"]) == tr("folder.status.sending")

    def test_a_receiving_folder_receives(self, qtbot):
        table = self._table(qtbot)
        data = self._folder(table, self._child("dir/a.bin", "↓", TransferStatus.DOWNLOADING))

        assert data["receiving"] == 1 and data["sending"] == 0
        assert data["status_key"] == "folder.status.receiving"

    def test_a_mixed_folder_names_both(self, qtbot):
        table = self._table(qtbot)
        data = self._folder(
            table,
            self._child("dir/a.bin", "↑", TransferStatus.UPLOADING),
            self._child("dir/b.bin", "↓", TransferStatus.DOWNLOADING),
        )

        assert (data["sending"], data["receiving"]) == (1, 1)
        assert data["status_key"] == "folder.status.syncing_both"

    def test_a_resting_folder_has_no_direction(self, qtbot):
        table = self._table(qtbot)
        data = self._folder(
            table,
            self._child("dir/a.bin", "—", TransferStatus.LOCAL),
            self._child("dir/b.bin", "—", TransferStatus.LOCAL),
        )

        assert (data["sending"], data["receiving"]) == (0, 0)
        assert data["status_key"] == "folder.status.local"

    def test_a_failed_child_does_not_hide_the_activity(self, qtbot):
        table = self._table(qtbot)
        moving = self._child("dir/a.bin", "↓", TransferStatus.DOWNLOADING)
        moving.size, moving.bytes_transferred = 100, 50
        failed = self._child("dir/b.bin", "↓", TransferStatus.ERROR)

        data = self._folder(table, moving, failed)

        assert data["status_key"] == "folder.status.receiving"
        assert table._model._row_progress(None, data, True) == 50
        text, status = table._model._row_status(None, data, True)
        assert text == f"{tr('folder.status.receiving')} · {tr('folder.status.error')}"
        assert status is TransferStatus.DOWNLOADING

        # Once nothing moves, the failure is the folder's state.
        assert self._folder(table, failed)["status_key"] == "folder.status.error"

    def test_a_settled_row_does_not_count(self, qtbot):
        """``direction`` survives the transfer; only an in-flight status counts."""
        table = self._table(qtbot)
        data = self._folder(table, self._child("dir/a.bin", "↑", TransferStatus.COMPLETED))

        assert (data["sending"], data["receiving"]) == (0, 0)

    def test_a_completed_upload_child_has_no_residual_speed(self, qtbot):
        table = self._table(qtbot)
        data = self._folder(table, self._child("dir/a.bin", "↑", TransferStatus.COMPLETED))

        assert data["speed"] == 0.0

    def test_a_queued_row_counts_with_its_direction(self, qtbot):
        table = self._table(qtbot)
        data = self._folder(table, self._child("dir/a.bin", "↑", TransferStatus.QUEUED))

        assert data["sending"] == 1
        assert data["status_key"] == "folder.status.sending"

    def test_a_missing_direction_falls_back_to_the_status(self, qtbot):
        """A row built without an arrow still counts by its uploading status."""
        table = self._table(qtbot)
        data = self._folder(table, self._child("dir/a.bin", "—", TransferStatus.UPLOADING))

        assert data["sending"] == 1

    def test_the_column_shows_the_folder_arrow(self, qtbot):

        table = self._table(qtbot)
        for path, direction, status in (
            ("dir/a.bin", "↑", TransferStatus.UPLOADING),
            ("dir/b.bin", "↑", TransferStatus.UPLOADING),
        ):
            table.add_transfer(
                FileTransfer(filepath=path, direction=direction, size=1, status=status)
            )
        table.refresh_view()

        assert table.row_operation(0) == "↑"

    def test_a_mixed_folder_column_shows_both(self, qtbot):

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(
                filepath="dir/a.bin", direction="↑", size=1, status=TransferStatus.UPLOADING
            )
        )
        table.add_transfer(
            FileTransfer(
                filepath="dir/b.bin", direction="↓", size=1, status=TransferStatus.DOWNLOADING
            )
        )
        table.refresh_view()

        assert table.row_operation(0) == "↕"

    def test_a_single_file_keeps_its_own_arrow(self, qtbot):
        """Regression: the per-file Direction column is unchanged."""

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(filepath="a.bin", direction="↓", size=1, status=TransferStatus.DOWNLOADING)
        )
        table.refresh_view()

        assert table.row_operation(0) == "↓"

    def test_the_folder_tooltip_names_the_transfers_in_progress(self, qtbot):
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        table.add_transfer(
            FileTransfer(
                filepath="dir/a.bin", direction="↑", size=1, status=TransferStatus.UPLOADING
            )
        )
        table.refresh_view()

        model = table._model
        tooltip = model._tooltip(None, model._rows[0][2], True, 0)

        assert tooltip is not None
        assert tr("detail.uploading") in tooltip


class TestRenameDeleteDebounce:
    """A rename must not flash a deleted row before it reappears renamed."""

    def _table(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def _add(self, table, path: str) -> None:
        table.add_transfer(
            FileTransfer(filepath=path, direction="—", size=10, status=TransferStatus.SYNCED)
        )

    def test_a_delete_is_deferred(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        self._add(table, "a.bin")

        table.mark_deleted("a.bin")

        assert table._transfers["a.bin"].status is TransferStatus.SYNCED
        assert "a.bin" in table._pending_deletes

        qtbot.wait(tt._DELETE_DISPLAY_GRACE_MS + 200)
        assert table._transfers["a.bin"].status is TransferStatus.DELETED

    def test_a_rename_cancels_the_pending_delete(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        self._add(table, "a.bin")
        table.mark_deleted("a.bin")
        assert "a.bin" in table._pending_deletes

        table.rename_file("a.bin", "b.bin")

        assert "a.bin" not in table._pending_deletes
        assert "b.bin" in table._transfers
        assert table._transfers["b.bin"].status is TransferStatus.SYNCED

        # Even after the grace elapses, the renamed row was never marked deleted.
        qtbot.wait(tt._DELETE_DISPLAY_GRACE_MS + 200)
        assert table._transfers["b.bin"].status is TransferStatus.SYNCED

    def test_a_returning_file_cancels_the_pending_delete(self, qtbot):
        table = self._table(qtbot)
        self._add(table, "a.bin")
        table.mark_deleted("a.bin")

        self._add(table, "a.bin")

        assert "a.bin" not in table._pending_deletes
        assert table._transfers["a.bin"].status is TransferStatus.SYNCED

    def test_a_new_transfer_cancels_the_pending_delete(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        self._add(table, "a.bin")
        table.mark_deleted("a.bin")

        table.update_transfer_progress("a.bin", 1, 10, "download", "t1")

        assert table._pending_deletes == {}
        qtbot.wait(tt._DELETE_DISPLAY_GRACE_MS + 200)
        assert table._transfers["a.bin"].status is TransferStatus.DOWNLOADING

    def test_a_file_back_during_the_marker_keeps_its_row(self, qtbot):
        table = self._table(qtbot)
        self._add(table, "a.bin")
        table._commit_deleted("a.bin")

        table.update_transfer_progress("a.bin", 1, 10, "download", "t1")
        table._remove_file("a.bin")

        assert table._transfers["a.bin"].status is TransferStatus.DOWNLOADING

    def test_the_interrupted_attempt_does_not_undo_a_delete(self, qtbot):
        table = self._table(qtbot)
        table.update_transfer_progress("a.bin", 1, 10, "upload", "t1")
        table.mark_deleted("a.bin")

        table.update_transfer_progress("a.bin", 2, 10, "upload", "t1")
        assert "a.bin" in table._pending_deletes

        table._commit_deleted("a.bin")
        table.update_transfer_progress("a.bin", 3, 10, "upload", "t1")
        assert table._transfers["a.bin"].status is TransferStatus.DELETED

    @pytest.mark.parametrize(
        ("status", "preview", "cancelled"),
        [("synced", False, True), ("to_download", True, True), ("synced", True, False)],
    )
    def test_only_a_newer_fact_cancels_the_pending_delete(self, qtbot, status, preview, cancelled):
        table = self._table(qtbot)
        self._add(table, "a.bin")
        table.mark_deleted("a.bin")

        table.update_file_status("a.bin", status, preview=preview)

        assert ("a.bin" not in table._pending_deletes) is cancelled

    def test_clearing_cancels_pending_deletes(self, qtbot):
        table = self._table(qtbot)
        self._add(table, "a.bin")
        table.mark_deleted("a.bin")

        table.clear_transfers()

        assert table._pending_deletes == {}

    def test_a_mass_delete_coalesces_into_one_rebuild(self, qtbot, monkeypatch):
        """A burst of deletions must not rebuild the whole table once per row.

        The deleted-marker path used to call ``refresh_view`` directly for every
        file (twice: commit then remove), which is quadratic over a large plan and
        froze the window while the plan summary dialog was open.
        """
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        for i in range(100):
            self._add(table, f"f{i}.bin")

        calls: list[int] = []
        real = table.refresh_view

        def counting() -> None:
            calls.append(1)
            real()

        monkeypatch.setattr(table, "refresh_view", counting)

        for i in range(100):
            table.mark_deleted(f"f{i}.bin")

        assert calls == []  # nothing rebuilt synchronously
        qtbot.wait(tt._DELETE_DISPLAY_GRACE_MS + tt._DELETED_MARKER_MS + 400)
        # The 100 commits and 100 expirations coalesce through the debounce into a
        # couple of rebuilds instead of one per row.
        assert len(calls) <= 6


class TestFolderProperties:
    """The properties/detail pane of a folder shows its aggregate, not the placeholder."""

    def _table(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def _row(
        self,
        path: str,
        *,
        size: int = 0,
        mtime: float = 0.0,
        status: TransferStatus = TransferStatus.SYNCED,
        devices: int = -1,
        holders: int = -1,
        last_synced_at: float = 0.0,
    ) -> FileTransfer:
        return FileTransfer(
            filepath=path,
            direction="—",
            size=size,
            mtime=mtime,
            status=status,
            devices=devices,
            holders=holders,
            last_synced_at=last_synced_at,
        )

    def _populate(self, table) -> None:
        # The directory row itself is a LOCAL placeholder (size 0) exactly like the
        # scan creates it; the children carry the real metadata.
        table.add_transfer(self._row("Moto/", mtime=1.0, status=TransferStatus.LOCAL))
        table.add_transfer(
            self._row("Moto/a.bin", size=100, mtime=10.0, devices=2, holders=2, last_synced_at=50.0)
        )
        table.add_transfer(
            self._row(
                "Moto/sub/b.bin", size=50, mtime=20.0, devices=2, holders=1, last_synced_at=60.0
            )
        )

    def test_folder_summary_aggregates_children(self, qtbot):
        table = self._table(qtbot)
        self._populate(table)

        summary = table.folder_summary(table._transfers["Moto/"])

        assert summary is not None
        assert summary["size_bytes"] == 150
        assert summary["mtime"] == 20.0
        assert summary["devices"] == 2
        assert summary["holders"] == 2
        assert summary["last_synced_at"] == 60.0
        assert summary["status_key"] == "folder.status.synced"

    def test_a_file_has_no_folder_summary(self, qtbot):
        table = self._table(qtbot)
        table.add_transfer(self._row("a.bin", size=1))

        assert table.folder_summary(table._transfers["a.bin"]) is None

    def test_properties_panel_shows_the_folder_aggregate(self, qtbot):
        from hsync_desktop.date_format import format_mtime
        from hsync_desktop.file_panel import FilePanel
        from hsync_desktop.i18n import tr

        panel = FilePanel()
        qtbot.addWidget(panel)
        self._populate(panel._table)

        panel._on_properties_requested(panel._table._transfers["Moto/"])

        detail = panel._detail
        assert detail._lbl_size.text() == _format_size(150)
        assert detail._lbl_modified.text() == format_mtime(20.0)
        assert detail._lbl_status.text() == tr("folder.status.synced")
        assert detail._lbl_devices.text() == "2/2"
        assert detail._lbl_last_synced.text() == format_mtime(60.0)
        assert detail._lbl_elements.text() == tr("folder.items", 2)
        assert not detail._lbl_elements.isHidden()
        assert not detail._lbl_elements_label.isHidden()


class TestFolderSizeColumn:
    """The Size column reads a folder's on-disk bytes; the count lives elsewhere."""

    def _table(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def _row(self, path: str, **kwargs) -> FileTransfer:
        return FileTransfer(filepath=path, direction="—", **kwargs)

    def test_a_folder_size_cell_reads_the_on_disk_sum(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(self._row("Moto/a.bin", size=100, status=TransferStatus.SYNCED))
        table.add_transfer(self._row("Moto/sub/b.bin", size=50, status=TransferStatus.SYNCED))
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_SIZE) == _format_size(150)

    def test_a_folder_without_files_shows_a_dash(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(self._row("Empty/", size=0, status=TransferStatus.LOCAL))
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_SIZE) == "—"

    def test_the_folder_size_uses_disk_bytes_not_the_wire_total(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        # An in-flight compressed upload: progress_total (wire) differs from size.
        table.add_transfer(
            self._row("Moto/a.bin", size=1000, progress_total=100, status=TransferStatus.UPLOADING)
        )
        table.refresh_view()

        assert _cell_text(table, 0, tt.COL_SIZE) == _format_size(1000)

    def test_the_size_tooltip_shows_the_item_count(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt
        from hsync_desktop.i18n import tr

        table = self._table(qtbot)
        table.add_transfer(self._row("Moto/a.bin", size=10, status=TransferStatus.SYNCED))
        table.add_transfer(self._row("Moto/b.bin", size=10, status=TransferStatus.SYNCED))
        table.refresh_view()
        assert _cell(table, 0, tt.COL_SIZE, Qt.ItemDataRole.ToolTipRole) == tr("folder.items", 2)

        single = self._table(qtbot)
        single.add_transfer(self._row("Solo/x.bin", size=10, status=TransferStatus.SYNCED))
        single.refresh_view()
        assert _cell(single, 0, tt.COL_SIZE, Qt.ItemDataRole.ToolTipRole) == tr("folder.items", 1)

    def test_sorting_by_size_orders_folders_by_bytes(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = self._table(qtbot)
        table.add_transfer(self._row("Big/a.bin", size=100, status=TransferStatus.SYNCED))
        table.add_transfer(self._row("Small/b.bin", size=10, status=TransferStatus.SYNCED))
        table.refresh_view()
        table.sortByColumn(tt.COL_SIZE, Qt.SortOrder.AscendingOrder)

        assert _cell_text(table, 0, tt.COL_NAME) == "Small"
        assert _cell_text(table, 1, tt.COL_NAME) == "Big"

    def test_the_properties_elements_row_is_hidden_for_a_file(self, qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._table.add_transfer(self._row("a.bin", size=1, status=TransferStatus.SYNCED))

        panel._on_properties_requested(panel._table._transfers["a.bin"])

        assert panel._detail._lbl_elements.isHidden()
        assert panel._detail._lbl_elements_label.isHidden()


class TestResetColumns:
    """Reset restores the defaults: order, visibility, Name pinned first."""

    @staticmethod
    def _table(qtbot, monkeypatch, tmp_path):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table, tt, store

    def test_it_restores_order_visibility_and_the_pinned_name(self, qtbot, monkeypatch, tmp_path):
        table, tt, store = self._table(qtbot, monkeypatch, tmp_path)
        header = table.horizontalHeader()
        # A user layout: Status hidden, ETA moved to the front, Size narrowed.
        header.setSectionHidden(tt.COL_STATUS, True)
        header.moveSection(header.visualIndex(tt.COL_ETA), 1)
        header.resizeSection(tt.COL_SIZE, 40)
        table._save_header_state()

        table._reset_columns()

        assert [header.logicalIndex(visual) for visual in range(header.count())] == [
            tt.COL_NAME,
            tt.COL_SIZE,
            tt.COL_TYPE,
            tt.COL_MODIFIED,
            tt.COL_PROGRESS,
            tt.COL_STATUS,
            tt.COL_ETA,
            tt.COL_SPEED,
        ]
        assert {col for col in range(header.count()) if header.isSectionHidden(col)} == {
            tt.COL_TYPE,
            tt.COL_ETA,
            tt.COL_SPEED,
        }
        assert header.logicalIndex(0) == tt.COL_NAME
        assert not header.isSectionHidden(tt.COL_NAME)

    def test_a_reopened_profile_sees_the_defaults(self, qtbot, monkeypatch, tmp_path):
        table, tt, store = self._table(qtbot, monkeypatch, tmp_path)
        header = table.horizontalHeader()
        header.setSectionHidden(tt.COL_STATUS, True)
        table._save_header_state()
        table._reset_columns()
        table._save_header_state()  # what the post-reset layout pass persists

        reopened = tt.FileTransferTable()
        qtbot.addWidget(reopened)
        reopened_header = reopened.horizontalHeader()

        assert [reopened_header.logicalIndex(v) for v in range(reopened_header.count())] == list(
            range(reopened_header.count())
        )
        assert {
            c for c in range(reopened_header.count()) if reopened_header.isSectionHidden(c)
        } == {
            tt.COL_TYPE,
            tt.COL_ETA,
            tt.COL_SPEED,
        }

    def test_it_leaves_the_active_sort_alone(self, qtbot, monkeypatch, tmp_path):
        """The sort is a transient view choice the app never persists."""
        from PySide6.QtCore import Qt

        table, tt, _store = self._table(qtbot, monkeypatch, tmp_path)
        table.sortByColumn(tt.COL_SIZE, Qt.SortOrder.AscendingOrder)

        table._reset_columns()

        assert table.horizontalHeader().sortIndicatorSection() == tt.COL_SIZE
        assert table._model._sort_column == tt.COL_SIZE


class TestColumnMenuOrder:
    """The column menu lists the columns in the order the table shows them."""

    @staticmethod
    def _table(qtbot, monkeypatch, tmp_path):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table, tt

    @staticmethod
    def _texts(menu) -> list[str]:
        return [action.text() for action in menu.actions() if not action.isSeparator()]

    def test_the_menu_follows_the_default_order(self, qtbot, monkeypatch, tmp_path):
        table, tt = self._table(qtbot, monkeypatch, tmp_path)
        header = table.horizontalHeader()

        texts = self._texts(table._build_header_menu())

        expected = [
            tr(tt._COLUMN_KEYS[header.logicalIndex(visual)])
            for visual in range(header.count())
            if header.logicalIndex(visual) != tt.COL_NAME
        ]
        assert texts[: len(expected)] == expected
        # Name never hides, so it is not offered.
        assert tr("file.name") not in texts

    def test_the_menu_follows_a_reordered_header(self, qtbot, monkeypatch, tmp_path):
        """Dragging a column reorders the menu with it, or the menu would lie."""
        table, tt = self._table(qtbot, monkeypatch, tmp_path)
        header = table.horizontalHeader()
        # A reorder the user can perform: Name stays pinned as the first section,
        # the data columns move among themselves.
        assert header.logicalIndex(0) == tt.COL_NAME
        header.moveSection(header.visualIndex(tt.COL_STATUS), header.visualIndex(tt.COL_PROGRESS))

        texts = self._texts(table._build_header_menu())

        assert texts.index(tr("file.status")) + 1 == texts.index(tr("file.progress"))


class TestSearchFilter:
    """The collapsible name filter narrows the visible rows, and never hides state."""

    @staticmethod
    def _panel(qtbot, monkeypatch, tmp_path):
        import hsync_desktop.file_panel.panel as panel_mod

        panel = panel_mod.FilePanel()
        qtbot.addWidget(panel)
        panel._table.set_base_directory("/base")
        for filepath, status in (
            ("Report.txt", TransferStatus.SYNCED),
            ("notes.md", TransferStatus.TO_UPLOAD),
            ("archive/report-old.txt", TransferStatus.SYNCED),
        ):
            panel._table.add_transfer(
                FileTransfer(filepath=filepath, direction="—", size=1, status=status)
            )
        panel._table.refresh_view()
        return panel

    @staticmethod
    def _names(panel) -> list[str]:
        model = panel._table.model()
        return [model.display_name(row) for row in range(model.rowCount())]

    def test_the_field_starts_hidden_and_the_button_opens_it(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)

        assert panel._search.isHidden()
        assert panel._btn_search.isChecked() is False

        panel._btn_search.setChecked(True)

        assert panel._search.isVisibleTo(panel)

    def test_the_clear_button_hides_once_the_query_is_empty(self, qtbot, monkeypatch, tmp_path):
        """Qt leaves its clear button visible after the text empties."""
        from PySide6.QtWidgets import QToolButton

        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_search.setChecked(True)

        def visible_clear_buttons() -> list[QToolButton]:
            return [b for b in panel._search.findChildren(QToolButton) if not b.isHidden()]

        panel._search.setText("report")
        qtbot.wait(20)
        assert len(visible_clear_buttons()) == 1

        panel._search.setText("")
        qtbot.wait(20)
        assert visible_clear_buttons() == []

        # Closing and reopening must not resurrect a stale clear button.
        panel._search.setText("report")
        qtbot.wait(20)
        panel._btn_search.setChecked(False)
        panel._btn_search.setChecked(True)
        qtbot.wait(20)
        assert visible_clear_buttons() == []

    def test_typing_searches_names_and_paths_recursively(self, qtbot, monkeypatch, tmp_path):
        """The query is a file-manager search: it reaches subfolders."""
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_search.setChecked(True)

        panel._search.setText("REPORT")
        qtbot.wait(200)  # debounce

        # Paths relative to the folder being browsed, sorted; the subfolder match
        # is found without opening it.
        assert self._names(panel) == ["archive/report-old.txt", "Report.txt"]

    def test_the_search_matches_folder_names_in_the_path(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_search.setChecked(True)

        panel._search.setText("arch")
        qtbot.wait(200)

        assert self._names(panel) == ["archive/report-old.txt"]

    def test_double_click_on_a_result_reveals_it_and_clears_the_search(
        self, qtbot, monkeypatch, tmp_path
    ):
        from hsync_desktop.file_panel import transfer_table as tt

        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_search.setChecked(True)
        panel._search.setText("report-old")
        qtbot.wait(200)
        assert self._names(panel) == ["archive/report-old.txt"]

        panel._table._on_cell_double_clicked(0, tt.COL_NAME)

        assert panel._search.text() == ""
        assert panel._table.current_path == "archive"
        assert [transfer.filepath for transfer in panel._table.selected_transfers()] == [
            "archive/report-old.txt"
        ]

    def test_closing_the_field_clears_the_filter(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_search.setChecked(True)
        panel._search.setText("report")
        qtbot.wait(200)
        assert panel._table.text_filter == "report"

        panel._btn_search.setChecked(False)

        assert panel._search.text() == ""
        assert panel._table.text_filter == ""
        assert self._names(panel) == ["archive", "notes.md", "Report.txt"]

    def test_escape_closes_the_filter_and_returns_focus_to_the_list(
        self, qtbot, monkeypatch, tmp_path
    ):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_search.setChecked(True)
        panel._search.setText("report")
        qtbot.wait(200)

        QTest.keyClick(panel._search, Qt.Key.Key_Escape)

        assert panel._btn_search.isChecked() is False
        assert panel._search.isHidden()
        assert panel._table.text_filter == ""

    def test_a_result_two_levels_down_is_found_with_its_path(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._table.add_transfer(
            FileTransfer(
                filepath="Peter Gabriel/i-o/1-01 Panopticom (Bright-Side mix).mp3",
                direction="—",
                size=1,
                status=TransferStatus.SYNCED,
            )
        )
        panel._table.refresh_view()
        panel._btn_search.setChecked(True)

        panel._search.setText("pan")
        qtbot.wait(200)

        assert self._names(panel) == ["Peter Gabriel/i-o/1-01 Panopticom (Bright-Side mix).mp3"]

    def test_a_query_that_matches_nothing_says_so(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_search.setChecked(True)

        panel._search.setText("zzz")
        qtbot.wait(200)

        assert panel._table.model().rowCount() == 0
        assert not panel._empty_state_label.isHidden()
        assert panel._empty_state_label.text() == tr("file.filter_no_match").replace(
            "{query}", "zzz"
        )

    def test_the_filter_survives_navigation(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_search.setChecked(True)
        panel._search.setText("report")
        qtbot.wait(200)

        panel._table.navigate_to("archive")

        assert panel._search.text() == "report"
        assert panel._table.text_filter == "report"

    def test_find_shortcut_opens_the_filter(self, qtbot, monkeypatch, tmp_path):
        from PySide6.QtGui import QKeySequence

        panel = self._panel(qtbot, monkeypatch, tmp_path)

        assert panel._search_shortcut.key() == QKeySequence(QKeySequence.StandardKey.Find)

        panel._focus_search()

        assert panel._btn_search.isChecked() is True
        assert panel._search.isVisibleTo(panel)


class TestOperationGlyph:
    """The operation is drawn next to the type icon; the column is opt-in."""

    @staticmethod
    def _table(qtbot, monkeypatch, tmp_path):
        from PySide6.QtCore import QSettings

        from hsync_desktop.file_panel import transfer_table as tt

        # The defaults under test only hold for a profile with no saved layout.
        store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(tt, "app_settings", lambda *a, **k: store)
        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/share")
        return table, tt

    @staticmethod
    def _icon_image(table, row, tt):
        from PySide6.QtCore import Qt

        model = table.model()
        icon = model.data(model.index(row, tt.COL_NAME), Qt.ItemDataRole.DecorationRole)
        return icon.pixmap(tt._TABLE_ICON_PX + tt._OP_GLYPH_PX, tt._TABLE_ICON_PX).toImage()

    def test_the_glyph_is_reachable_for_a_visible_row(self, qtbot, monkeypatch, tmp_path):
        table, tt = self._table(qtbot, monkeypatch, tmp_path)
        table.add_transfer(
            FileTransfer(filepath="up.bin", direction="↑", size=1, status=TransferStatus.TO_UPLOAD)
        )
        table.refresh_view()

        assert table.row_operation(0) == "↑"
        assert table.row_operation(1) == ""

    def test_rows_with_and_without_an_operation_have_different_icons(
        self, qtbot, monkeypatch, tmp_path
    ):
        table, tt = self._table(qtbot, monkeypatch, tmp_path)
        for filepath, direction, status in (
            ("up.bin", "↑", TransferStatus.TO_UPLOAD),
            ("down.bin", "↓", TransferStatus.TO_DOWNLOAD),
            ("idle.bin", "—", TransferStatus.SYNCED),
        ):
            table.add_transfer(
                FileTransfer(filepath=filepath, direction=direction, size=1, status=status)
            )
        table.refresh_view()

        up = self._icon_image(table, 0, tt)
        down = self._icon_image(table, 1, tt)
        idle = self._icon_image(table, 2, tt)

        # Same type icon, different operation (or none) -> different composition.
        assert up != down
        assert up != idle

    def test_the_composed_icon_is_cached_per_type_and_operation(self, qtbot, monkeypatch, tmp_path):
        table, tt = self._table(qtbot, monkeypatch, tmp_path)
        transfer = FileTransfer(
            filepath="up.bin", direction="↑", size=1, status=TransferStatus.TO_UPLOAD
        )
        table.add_transfer(transfer)
        table.refresh_view()
        model = table.model()

        first = model._row_icon(transfer, None, False)
        second = model._row_icon(transfer, None, False)

        assert first is second
        sizes = first.availableSizes()
        assert sizes and sizes[0].width() == tt._TABLE_ICON_PX + tt._OP_GLYPH_PX


class TestPendingScope:
    """The share-wide pending list: one row per pending file, revealed in its folder."""

    @staticmethod
    def _panel(qtbot, monkeypatch, tmp_path):
        import hsync_desktop.file_panel.panel as panel_mod

        panel = panel_mod.FilePanel()
        qtbot.addWidget(panel)
        panel._table.set_base_directory("/base")
        for filepath, status in (
            ("docs/report.pdf", TransferStatus.TO_UPLOAD),
            ("docs/old.txt", TransferStatus.SYNCED),
            ("img/photo.jpg", TransferStatus.TO_DOWNLOAD),
            ("notes.md", TransferStatus.SYNCED),
        ):
            panel._table.add_transfer(
                FileTransfer(filepath=filepath, direction="—", size=1, status=status)
            )
        panel._table.refresh_view()
        return panel

    @staticmethod
    def _names(panel) -> list[str]:
        model = panel._table.model()
        return [model.display_name(row) for row in range(model.rowCount())]

    def test_it_lists_only_pending_files_by_relative_path(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)

        panel._btn_pending.setChecked(True)

        assert self._names(panel) == ["docs/report.pdf", "img/photo.jpg"]
        assert panel._btn_pending.text() == f"{tr('file.pending_toggle')} (2)"
        assert panel._breadcrumb_label.text() == tr("file.pending_breadcrumb")

    def test_leaving_the_scope_restores_the_browser(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._table.navigate_to("docs")
        assert self._names(panel) == ["old.txt", "report.pdf"]
        panel._table.selectRow(1)  # report.pdf
        assert panel._table.selected_transfers()

        panel._btn_pending.setChecked(True)
        assert panel._table.selected_transfers() == []
        panel._btn_pending.setChecked(False)

        assert panel._table.current_path == "docs"
        assert self._names(panel) == ["old.txt", "report.pdf"]
        assert [transfer.filepath for transfer in panel._table.selected_transfers()] == [
            "docs/report.pdf"
        ]

    def test_navigating_from_the_scope_leaves_it(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_pending.setChecked(True)

        panel._table.navigate_to("img")

        assert panel._btn_pending.isChecked() is False
        assert panel._table.current_path == "img"
        assert self._names(panel) == ["photo.jpg"]

    def test_double_click_reveals_the_file_in_its_folder(self, qtbot, monkeypatch, tmp_path):
        from hsync_desktop.file_panel import transfer_table as tt

        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_pending.setChecked(True)

        panel._table._on_cell_double_clicked(0, tt.COL_NAME)

        assert panel._btn_pending.isChecked() is False
        assert panel._table.current_path == "docs"
        assert [transfer.filepath for transfer in panel._table.selected_transfers()] == [
            "docs/report.pdf"
        ]

    def test_the_scope_disables_the_folder_chrome(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)

        panel._btn_pending.setChecked(True)

        assert not panel._btn_back.isEnabled()
        assert not panel._btn_forward.isEnabled()
        assert not panel._btn_up.isEnabled()

    def test_the_name_filter_composes_with_the_scope(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_pending.setChecked(True)
        panel._btn_search.setChecked(True)

        panel._search.setText("report")
        qtbot.wait(200)

        assert self._names(panel) == ["docs/report.pdf"]

    def test_an_empty_scope_says_nothing_is_pending(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        for transfer in panel._table._transfers.values():
            transfer.status = TransferStatus.SYNCED
        panel._table.refresh_view()

        panel._btn_pending.setChecked(True)

        assert panel._table.model().rowCount() == 0
        assert panel._empty_state_label.text() == tr("file.pending_empty")

    def test_a_language_change_relabels_the_scope(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, monkeypatch, tmp_path)

        panel.retranslate_view_filter()

        assert panel._btn_pending.toolTip() == tr("tip.pending_toggle")
        assert panel._btn_pending.text().startswith(tr("file.pending_toggle"))

    def test_the_scope_button_carries_a_filter_icon(self, qtbot, monkeypatch, tmp_path):
        """The funnel icon signals that pressing it filters the list."""
        from PySide6.QtCore import Qt

        panel = self._panel(qtbot, monkeypatch, tmp_path)

        assert not panel._btn_pending.icon().isNull()
        assert panel._btn_pending.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon

    def test_double_click_reveals_a_root_file_from_a_subfolder(self, qtbot, monkeypatch, tmp_path):
        """A root-level item must leave the subfolder the browser was showing."""
        from hsync_desktop.file_panel import transfer_table as tt

        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._table._transfers["notes.md"].status = TransferStatus.TO_UPLOAD
        panel._table.refresh_view()
        panel._table.navigate_to("docs")
        panel._btn_pending.setChecked(True)

        panel._table._on_cell_double_clicked(self._names(panel).index("notes.md"), tt.COL_NAME)

        assert panel._btn_pending.isChecked() is False
        assert panel._table.current_path == ""
        assert [transfer.filepath for transfer in panel._table.selected_transfers()] == ["notes.md"]

    def test_navigating_to_the_scope_return_path_restores_the_rows(
        self, qtbot, monkeypatch, tmp_path
    ):
        """Leaving the list refreshes even when the folder path does not move."""
        panel = self._panel(qtbot, monkeypatch, tmp_path)
        panel._btn_pending.setChecked(True)

        panel._table.navigate_to("")

        assert panel._btn_pending.isChecked() is False
        assert self._names(panel) == ["docs", "img", "notes.md"]


class TestEmptyFolderState:
    """A folder with no entries says so: a blank table reads as a broken view."""

    @staticmethod
    def _panel(qtbot, folder: str):
        """A panel whose share holds no row for ``folder`` (an empty folder)."""
        import hsync_desktop.file_panel.panel as panel_mod

        panel = panel_mod.FilePanel()
        qtbot.addWidget(panel)
        panel._table.set_base_directory("/base")
        panel._table.add_transfer(
            FileTransfer(filepath="a.txt", direction="—", size=1, status=TransferStatus.SYNCED)
        )
        panel._table.refresh_view()
        if folder:
            panel._table.navigate_to(folder)
        return panel

    def test_an_empty_folder_says_it_is_empty(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, "empty")

        assert panel._table.model().rowCount() == 0
        assert not panel._empty_state_label.isHidden()
        assert panel._empty_state_label.text() == tr("file.empty_folder")

    def test_a_folder_with_rows_says_nothing(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, "")

        assert panel._table.model().rowCount() == 1
        assert panel._empty_state_label.isHidden()

    def test_leaving_the_empty_folder_clears_the_message(self, qtbot, monkeypatch, tmp_path):
        panel = self._panel(qtbot, "empty")

        panel._table.navigate_to("")

        assert panel._table.model().rowCount() == 1
        assert panel._empty_state_label.isHidden()

    def test_no_share_means_no_message(self, qtbot, monkeypatch, tmp_path):
        """Without a share there is nothing to be empty: the panel is idle."""
        import hsync_desktop.file_panel.panel as panel_mod

        panel = panel_mod.FilePanel()
        qtbot.addWidget(panel)
        panel._table.set_base_directory("")
        panel._table.refresh_view()

        assert panel._table.model().rowCount() == 0
        assert panel._empty_state_label.isHidden()


class TestEngineOwnedSyncedAt:
    """Row dates come from the engine's state, never from this process's clock."""

    @staticmethod
    def _panel(qtbot):
        import hsync_desktop.file_panel.panel as panel_mod

        panel = panel_mod.FilePanel()
        qtbot.addWidget(panel)
        panel._table.set_base_directory("/base")
        return panel

    def test_the_row_takes_the_stamp_the_event_carried(self, qtbot):
        panel = self._panel(qtbot)

        panel.update_file_status("a.txt", "synced", 10, synced_at=1_700_000_000)

        assert panel._table._transfers["a.txt"].last_synced_at == 1_700_000_000

    def test_a_verdict_without_a_stamp_claims_none(self, qtbot):
        """0 means "no agreement recorded": the row must not invent a moment."""
        panel = self._panel(qtbot)

        panel.update_file_status("a.txt", "synced", 10)

        assert panel._table._transfers["a.txt"].last_synced_at == 0.0


class TestNameFidelity:
    """The table renders the filesystem name verbatim, never a normalised one."""

    def test_names_are_displayed_exactly_as_stored(self, qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        table.set_base_directory("/share")
        names = (
            "a_b c (d) Ë.txt",
            "i_o",
            "  leading and trailing.txt ",
            "cafe\u0301.txt",  # NFD: identity folds to NFC, the display must not
        )
        for name in names:
            table.add_transfer(
                FileTransfer(filepath=name, direction="—", size=1, status=TransferStatus.SYNCED)
            )
        table.refresh_view()

        model = table.model()
        displayed = {model.display_name(row) for row in range(model.rowCount())}

        assert displayed == set(names)


class TestBlockedRowLifecycle:
    """A "not applied" row is a per-comparison claim, never a permanent one."""

    @staticmethod
    def _table(qtbot):
        from hsync_desktop.file_panel import transfer_table as tt

        table = tt.FileTransferTable()
        qtbot.addWidget(table)
        return table

    def test_a_comparison_replaces_the_blocked_set(self, qtbot):
        table = self._table(qtbot)
        table.update_file_status("a", "to_download_blocked")
        table.update_file_status("b", "to_upload_blocked")

        table.retain_blocked({"a"})

        assert set(table._blocked) == {"a"}

    def test_an_empty_comparison_clears_every_blocked_row(self, qtbot):
        table = self._table(qtbot)
        table.update_file_status("a", "to_download_blocked")

        table.retain_blocked(set())

        assert table._blocked == {}

    def test_a_vanished_upload_blocked_claim_is_dropped(self, qtbot):
        table = self._table(qtbot)
        table.update_file_status("gone", "to_upload_blocked")
        table.update_file_status("kept", "to_upload_blocked")

        surviving = table.reconcile_blocked_with_disk({"kept"})

        assert surviving == {"kept"}
        assert set(table._blocked) == {"kept"}

    def test_a_download_blocked_path_that_appears_is_dropped(self, qtbot):
        table = self._table(qtbot)
        table.update_file_status("arrived", "to_download_blocked")

        surviving = table.reconcile_blocked_with_disk({"arrived"})

        assert surviving == set()
        assert table._blocked == {}

    def test_a_remote_deletion_keeps_the_delete_row(self, qtbot):
        table = self._table(qtbot)

        table.update_file_status("gone.bin", "to_delete_remote")

        transfer = table._transfers["gone.bin"]
        assert transfer.status is TransferStatus.TO_DELETE


class TestThreadRelease:
    """A reset never destroys a worker that is still settling."""

    def test_release_is_idempotent_while_a_thread_settles(self, qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel.load_local_files(os.getcwd())
        thread = panel._scan_thread
        assert thread is not None

        panel.release_threads()
        assert panel._scan_thread is None
        # A second release before the worker finished must not crash.
        panel.release_threads()
        if thread is not None:
            thread.wait(5000)

    def test_join_forgets_only_live_threads(self, qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)

        class _Thread:
            def __init__(self, running):
                self._running = running

            def isRunning(self):
                return self._running

        alive = _Thread(True)
        panel._detached_threads = []
        panel._released_threads = [alive]
        panel.join_released_threads()
        assert panel._released_threads == [alive]

        alive._running = False
        panel.join_released_threads()
        assert panel._released_threads == []


class TestPanelLayout:
    """The list owns its rows: an out-of-date notice lives in the status bar."""

    def test_the_path_bar_is_the_first_row(self, qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        layout = panel._table_container.layout()
        assert layout is not None
        assert layout.indexOf(panel._breadcrumb_label.parentWidget()) == 0

    def test_verifying_or_clearing_adds_no_row(self, qtbot):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        layout = panel._table_container.layout()
        assert layout is not None
        rows = layout.count()

        panel.mark_verified()
        assert layout.count() == rows

        panel.clear()
        assert layout.count() == rows
        assert panel.last_verified_at is None


class TestReloadResetsTheBreadcrumb:
    """A reload starts at the root, and the breadcrumb must say so."""

    def test_loading_another_folder_clears_the_old_breadcrumb(self, qtbot, tmp_path):
        from hsync_desktop.file_panel import FilePanel

        panel = FilePanel()
        qtbot.addWidget(panel)
        panel._table.set_base_directory(str(tmp_path))
        panel._table.add_transfer(FileTransfer(filepath="docs/report.pdf", direction="—", size=1))
        panel._table.refresh_view()
        panel._table.navigate_to("docs")
        assert "docs" in panel._breadcrumb_label.text()
        assert panel._btn_up.isEnabled()

        panel.load_local_files(str(tmp_path / "missing"))

        assert panel.current_path == ""
        assert "docs" not in panel._breadcrumb_label.text()
        assert not panel._btn_up.isEnabled()
        assert not panel._btn_back.isEnabled()


def test_the_file_table_draws_no_grid(qtbot):
    from hsync_desktop.file_panel import transfer_table as tt

    table = tt.FileTransferTable()
    qtbot.addWidget(table)
    assert not table.showGrid()
    assert table.alternatingRowColors()
