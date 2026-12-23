# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Settings module for HSYNC Desktop.

Provides the share editor, validators, and CLI argument builder.
"""

from hsync_desktop.settings.cli_args import (
    SETTINGS_APP,
    SETTINGS_ORG,
    InvalidSubdirFilter,
    are_notifications_enabled,
    build_hsync_args,
    build_selection_args,
    get_bandwidth_limits,
    get_deletion_policy,
    get_enabled_notification_categories,
    get_saved_font_scale,
    get_saved_theme,
    get_sync_direction,
    get_theme_setting,
    get_trash_max_size_gb,
    get_trash_retention_days,
    has_seen_plan_confirmation,
    is_auto_apply_enabled,
    is_auto_sync_enabled,
    is_log_panel_visible,
    is_simulation_mode,
    mark_plan_confirmation_seen,
    save_bandwidth_limits,
    secure_config_file,
    set_log_panel_visible,
    trash_retention_days,
)
from hsync_desktop.settings.credential_dialogs import ApiKeyDialog, P2PKeyDialog
from hsync_desktop.settings.share_editor import ShareEditor

__all__ = [
    "SETTINGS_APP",
    "SETTINGS_ORG",
    "ApiKeyDialog",
    "InvalidSubdirFilter",
    "P2PKeyDialog",
    "ShareEditor",
    "are_notifications_enabled",
    "build_hsync_args",
    "build_selection_args",
    "get_bandwidth_limits",
    "get_deletion_policy",
    "get_enabled_notification_categories",
    "get_saved_font_scale",
    "get_saved_theme",
    "get_sync_direction",
    "get_theme_setting",
    "get_trash_max_size_gb",
    "get_trash_retention_days",
    "has_seen_plan_confirmation",
    "is_auto_apply_enabled",
    "is_auto_sync_enabled",
    "is_log_panel_visible",
    "is_simulation_mode",
    "mark_plan_confirmation_seen",
    "save_bandwidth_limits",
    "secure_config_file",
    "set_log_panel_visible",
    "trash_retention_days",
]
