# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Brand assets shared by the welcome splash and the About window.

Consumers: ``hsync_desktop/splash_screen.py`` and ``hsync_desktop/about_dialog.py``
"""

from __future__ import annotations

from pathlib import Path

_ICONS = Path(__file__).parent / "resources" / "icons"

# Horizontal logo (green mark, dark wordmark) for light themes; the same file
# as branding/hsync-logo-horizontal.svg in the monorepo.
LOGO_PATH = _ICONS / "hsync-logo-horizontal.svg"
# Variant for dark themes (light mark and wordmark): the dark wordmark of
# LOGO_PATH would vanish on a dark background.
LOGO_DARK_PATH = _ICONS / "hsync-logo-horizontal-dark.svg"
LOGO_WIDTH = 240


def logo_path(*, dark: bool) -> Path:
    """The horizontal logo that stays legible on a light or dark background."""
    return LOGO_DARK_PATH if dark else LOGO_PATH
