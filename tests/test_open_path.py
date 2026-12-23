"""Tests for hsync_desktop.widgets.open_path."""

from __future__ import annotations

from unittest.mock import patch

from hsync_desktop.widgets import open_path


def _open(result=None, raises: Exception | None = None):
    def fake_open_url(_url):
        if raises is not None:
            raise raises
        return result

    return patch.object(open_path.QDesktopServices, "openUrl", side_effect=fake_open_url)


class TestOpenLocalPath:
    def test_success_does_not_warn(self, tmp_path):
        with _open(True), patch.object(open_path.QMessageBox, "warning") as warning:
            assert open_path.open_local_path(None, str(tmp_path)) is True
        warning.assert_not_called()

    def test_missing_handler_warns_with_the_path(self, tmp_path):
        with _open(False), patch.object(open_path.QMessageBox, "warning") as warning:
            assert open_path.open_local_path(None, str(tmp_path)) is False
        warning.assert_called_once()
        assert str(tmp_path) in warning.call_args.args[2]

    def test_exception_warns_with_the_error(self, tmp_path):
        with (
            _open(raises=RuntimeError("boom")),
            patch.object(open_path.QMessageBox, "warning") as warning,
        ):
            assert open_path.open_local_path(None, str(tmp_path)) is False
        assert "boom" in warning.call_args.args[2]
