# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Documentation links: fixed HTTPS targets and safe external opening."""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import pytest

from hsync_desktop import docs_links


@pytest.mark.parametrize(
    "url",
    [
        docs_links.SETTINGS_SYNC_GUIDE,
        docs_links.SETTINGS_CONNECTION_GUIDE,
        docs_links.PREFERENCES_GUIDE,
        docs_links.SETTINGS_ADVANCED_GUIDE,
        docs_links.CONNECTION_MODES,
        docs_links.CONTRIBUTORS,
        docs_links.DOCS_INDEX,
        docs_links.GITHUB_REPO,
        docs_links.LATEST_RELEASE,
        docs_links.RELEASES,
        docs_links.TROUBLESHOOTING,
        docs_links.UPNP_PORT_MAPPING,
        docs_links.WATCHER_LIMITS,
    ],
)
def test_targets_are_fixed_https_github_links(url):
    assert url.startswith("https://github.com/albertsdk/hsync-")
    assert docs_links.is_allowed_docs_url(url)


def test_the_settings_guides_are_pages_of_this_repository():
    """The in-app help targets are the tab guides that ship with the app.

    They used to point at the ``hsync-server``/``hsync-rendezvous`` *installation*
    guides, which told a user looking at the Connection fields nothing about them.
    Every guide must therefore be a page of this repository, and exist here.
    """
    docs_dir = Path(__file__).resolve().parents[1] / "docs"
    prefix = "https://github.com/albertsdk/hsync-desktop/blob/main/docs/"

    for url in docs_links.SETTINGS_TAB_GUIDES:
        assert url.startswith(prefix), url
        assert (docs_dir / url.removeprefix(prefix)).is_file(), url


def test_one_guide_per_settings_tab():
    """The tuple is indexed by the tab position, so it needs one entry per tab."""
    from hsync_desktop.settings import tab_indices

    indices = {
        tab_indices._SYNC_TAB_INDEX,
        tab_indices._CONNECTION_TAB_INDEX,
        tab_indices._DELETED_FILES_TAB_INDEX,
        tab_indices._ADVANCED_TAB_INDEX,
    }

    assert indices == set(range(len(docs_links.SETTINGS_TAB_GUIDES)))
    assert len(docs_links.SETTINGS_TAB_GUIDES) == len(set(docs_links.SETTINGS_TAB_GUIDES))


def test_the_watcher_remedy_deep_links_into_the_client_guide():
    """The host remedy lives in the client guide, at a stable section anchor."""
    assert docs_links.WATCHER_LIMITS.startswith(
        "https://github.com/albertsdk/hsync-client/blob/main/docs/troubleshooting.md#"
    )
    assert docs_links.WATCHER_LIMITS != docs_links.TROUBLESHOOTING


def _github_anchor(heading: str) -> str:
    """The fragment GitHub derives from a heading (its slugger rules)."""
    slug = re.sub(r"[^a-z0-9 _-]", "", heading.strip().lower())
    return slug.replace(" ", "-")


def _headings(path: Path) -> list[str]:
    """Every Markdown heading of *path*, at any level."""
    lines = path.read_text(encoding="utf-8").splitlines()
    found: list[str] = []
    for line in lines:
        match = re.match(r"^#{1,6}\s+(.*\S)\s*$", line)
        if match:
            found.append(match.group(1))
    return found


def test_the_upnp_remedy_deep_links_into_the_port_mapping_section():
    """A refused mapping needs the router/host diagnosis, not the symptom list.

    The generic troubleshooting page explains no remedy for it, so the banner
    link would leave the user where they started. The section is a page of this
    repository and its anchor must still resolve to a heading.
    """
    page, _, fragment = docs_links.UPNP_PORT_MAPPING.partition("#")
    assert page.startswith("https://github.com/albertsdk/hsync-desktop/blob/main/docs/")
    assert fragment
    assert docs_links.UPNP_PORT_MAPPING != docs_links.TROUBLESHOOTING

    page_name = page.removeprefix("https://github.com/albertsdk/hsync-desktop/blob/main/docs/")
    doc = Path(__file__).resolve().parents[1] / "docs" / page_name
    assert doc.is_file(), page_name
    assert fragment in {_github_anchor(heading) for heading in _headings(doc)}


def test_docs_index_is_the_documentation_landing_page():
    """Help → Documentation must open the docs index, not a guide page."""
    assert docs_links.DOCS_INDEX.endswith("/docs/README.md")
    assert docs_links.DOCS_INDEX != docs_links.CONNECTION_MODES


def test_a_release_tag_page_is_built_from_the_version():
    """The tag page is the landing that lists every asset of one release.

    The releases index renders only the first ten assets behind a "Show all N
    assets" toggle, so a `.deb`/`.rpm`/`.snap` looks missing there.
    """
    url = docs_links.release_tag_url("1.1.0")

    assert url == "https://github.com/albertsdk/hsync-desktop/releases/tag/v1.1.0"
    assert docs_links.is_allowed_docs_url(url)


@pytest.mark.parametrize(
    "version", ["", "nightly", "1", "1.0", "v1.1.0", "1.1.0-rc1", "1.1.0+build", "1.1.0/../.."]
)
def test_an_unusable_version_falls_back_to_the_releases_index(version):
    """Nothing unvalidated reaches a URL: the index is the safe landing."""
    assert docs_links.release_tag_url(version) == docs_links.RELEASES
    assert (
        docs_links.release_download_url(version, "hsync-desktop-amd64.deb") == docs_links.RELEASES
    )


def test_a_direct_asset_url_is_built_from_the_alias():
    """The fixed-name alias keeps the file name stable while the version is pinned."""
    url = docs_links.release_download_url("1.1.0", "hsync-desktop-x86_64.rpm")

    assert url == (
        "https://github.com/albertsdk/hsync-desktop/releases/download/v1.1.0/"
        "hsync-desktop-x86_64.rpm"
    )
    assert docs_links.is_allowed_docs_url(url)


@pytest.mark.parametrize(
    "asset", ["", "..", "../../etc/passwd", "a b.deb", "sub/dir.deb", ".hidden"]
)
def test_an_asset_name_that_is_a_path_is_rejected(asset):
    """A file name, never a path: a traversal cannot leave the release."""
    assert docs_links.release_download_url("1.1.0", asset) == docs_links.RELEASES


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/albertsdk/hsync-server",
        "https://example.com/albertsdk/hsync-server",
        "https://github.com/other/hsync-server",
        "https://github.com/albertsdk/other",
        "not-a-url",
    ],
)
def test_off_allowlist_targets_are_rejected(url):
    with patch.object(docs_links.QDesktopServices, "openUrl") as open_url:
        assert docs_links.open_docs_link(url) is False
    open_url.assert_not_called()


def test_an_allowed_target_is_opened():
    with patch.object(docs_links.QDesktopServices, "openUrl") as open_url:
        assert docs_links.open_docs_link(docs_links.SETTINGS_SYNC_GUIDE) is True
    open_url.assert_called_once()
