# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The brand block shared by the About window and the welcome splash.

Both surfaces render the same six ``.ui`` labels (logo, app name, version,
tagline, copyright, author), translate them the same way and resolve the bundled
engine version with the same off-thread probe. One implementation, so the splash
and the About window cannot drift on a string or on the version line; each keeps
its own layout and window behaviour.

Consumers: ``hsync_desktop/about_dialog.py`` and ``hsync_desktop/splash_screen.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from PySide6.QtCore import QObject, QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QLabel, QWidget

from hsync_desktop import __version__
from hsync_desktop.about_text import version_text
from hsync_desktop.branding import LOGO_WIDTH, logo_path
from hsync_desktop.engine import BinaryVersionProbe
from hsync_desktop.i18n import tr
from hsync_desktop.icons import is_dark_theme

__all__ = [
    "BrandLabels",
    "EngineVersionProbeMixin",
    "apply_brand_translations",
    "bind_brand_labels",
    "set_brand_logo",
]


@dataclass(slots=True)
class BrandLabels:
    """The six brand widgets both surfaces resolve by ``.ui`` object name."""

    logo: QLabel
    app_name: QLabel
    version: QLabel
    tagline: QLabel
    copyright: QLabel
    author: QLabel


def _label(widget: QWidget, object_name: str) -> QLabel:
    """Return one ``.ui`` label, failing loudly when the object is missing.

    A missing label means the ``.ui`` file and this module disagree, which is a
    packaging defect: rendering a half-filled window would hide it.
    """
    label = widget.findChild(QLabel, object_name)
    if label is None:
        raise RuntimeError(f"{type(widget).__name__}: missing {object_name} label")
    return label


def bind_brand_labels(widget: QWidget) -> BrandLabels:
    """Resolve the six brand labels of a loaded ``.ui`` file."""
    return BrandLabels(
        logo=_label(widget, "lblLogo"),
        app_name=_label(widget, "lblAppName"),
        version=_label(widget, "lblVersion"),
        tagline=_label(widget, "lblTagline"),
        copyright=_label(widget, "lblCopyright"),
        author=_label(widget, "lblAuthor"),
    )


def set_brand_logo(labels: BrandLabels) -> None:
    """Show the bundled logo for the current theme, when this installation ships one."""
    logo = logo_path(dark=is_dark_theme())
    if logo.is_file():
        labels.logo.setPixmap(QIcon(str(logo)).pixmap(QSize(LOGO_WIDTH, LOGO_WIDTH)))


def apply_brand_translations(labels: BrandLabels) -> None:
    """Fill the five text labels; the version keeps a placeholder until resolved."""
    labels.app_name.setText(tr("app.name"))
    labels.version.setText(version_text(__version__, "…"))
    labels.tagline.setText(tr("app.tagline"))
    labels.copyright.setText(tr("about.copyright"))
    labels.author.setText(tr("about.author"))


class EngineVersionProbeMixin:
    """Resolves the bundled engine version into ``self._brand.version``.

    The probe emits immediately on a cache hit and otherwise runs ``hsync
    --version`` through a ``QProcess``, so neither surface delays its window while
    the binary is queried. A plain class (not ``QObject``) so it can be mixed into
    an existing widget, which also parents the probe.

    The concrete class must call :func:`bind_brand_labels` first.
    """

    _brand: BrandLabels
    _engine_probe: BinaryVersionProbe

    def _start_engine_version_probe(self) -> None:
        """Resolve the bundled engine's version off the UI thread."""
        self._engine_probe = BinaryVersionProbe(None, cast(QObject, self))
        self._engine_probe.finished.connect(self._apply_engine_version)
        self._engine_probe.start()

    def _apply_engine_version(self, version: str) -> None:
        """Fill the engine part of the version line, or an em dash when unknown."""
        self._brand.version.setText(version_text(__version__, version or "—"))
