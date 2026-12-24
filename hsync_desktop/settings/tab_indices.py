# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""ShareEditor tab indices (sync=0, connection=1, deleted files=2, advanced=3).

The connection tab owns both ways of reaching the other devices: its mode
selection decides which half of the page is shown. The live prefer-primary-role
warnings jump to the tab owning the fix on "Yes".
"""

_SYNC_TAB_INDEX = 0
_CONNECTION_TAB_INDEX = 1
_DELETED_FILES_TAB_INDEX = 2
_ADVANCED_TAB_INDEX = 3
