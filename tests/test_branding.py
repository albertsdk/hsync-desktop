# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Tests for hsync_desktop.branding: the bundled logo variants."""

from xml.etree import ElementTree

import pytest

from hsync_desktop import branding


@pytest.mark.parametrize("path", [branding.LOGO_PATH, branding.LOGO_DARK_PATH])
def test_logo_variant_is_bundled_svg(path):
    root = ElementTree.parse(path).getroot()
    assert root.tag == "{http://www.w3.org/2000/svg}svg"


def test_logo_path_picks_the_variant_for_the_background():
    assert branding.logo_path(dark=False) == branding.LOGO_PATH
    assert branding.logo_path(dark=True) == branding.LOGO_DARK_PATH
    assert branding.LOGO_PATH != branding.LOGO_DARK_PATH
