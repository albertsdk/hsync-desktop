# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
File panel module for HSYNC Desktop.

This module provides the file transfer panel functionality, split into:
- models: Data structures (TransferStatus, FileTransfer)
- panel: Top-level FilePanel (navigation bar, table, detail panel)
- transfer_table: FileTransferTable (hierarchical transfer view)
- detail_panel: FileDetailPanel
- overlay: LoadingOverlay (busy indicator for scans and imports)
- delegates: ProgressBarDelegate
- dialogs: shared confirmation dialog
- filter: engine-aligned scan predicate and hidden-name view helper
- exclusions: the walk that reports what the ignore rules keep out, per rule
- exclusions_dialog: the "What is excluded" report, and its rule labels
- import_ops: drag & drop import helpers (source validation, plan, tree count/copy)
- workers: Background workers (DirectoryScanWorker, ImportWorker)
- utils: Utility functions (formatting, classification)
"""

from hsync_desktop.file_panel.models import FileTransfer, TransferStatus
from hsync_desktop.file_panel.panel import FilePanel

__all__ = ["FilePanel", "FileTransfer", "TransferStatus"]
