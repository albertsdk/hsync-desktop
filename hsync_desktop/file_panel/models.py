# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Data models for file panel.

Contains TransferStatus enum, FileTransfer dataclass, and related constants.
"""

from __future__ import annotations

import posixpath
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from time import time

from hsync_common.ignore import ExclusionReason
from PySide6.QtGui import QColor


class TransferStatus(Enum):
    """Status of a file transfer."""

    LOCAL = "local"  # File exists locally, status unknown
    SYNCED = "synced"  # File is in sync (no action needed)
    TO_DOWNLOAD = "to_download"  # File needs to be downloaded
    TO_UPLOAD = "to_upload"  # File needs to be uploaded
    TO_DELETE = "to_delete"  # File will be deleted
    DOWNLOADING = "downloading"  # File is being downloaded
    UPLOADING = "uploading"  # File is being uploaded
    TO_RENAME = "to_rename"  # File will be renamed (same content, different path)
    DELETED = "deleted"  # File was deleted (shown briefly before removal)
    QUEUED = "queued"  # File is queued for transfer
    TRANSFERRING = "transferring"  # File is being transferred
    COMPLETED = "completed"  # File transfer completed
    ERROR = "error"
    # An attempt that ended because the source no longer holds the version the
    # listing described: the path is retried once the writer settles. It is a
    # wait, not an outcome, so it never reads as a failure.
    DEFERRED = "deferred"
    # The ignore rules keep this entry out of the sync. It is not a transfer
    # state: these rows only appear when the "show excluded items" view option
    # is on, and they are never selectable (an exclusion is a diagnostic, not an
    # actionable row).
    EXCLUDED = "excluded"
    # A transfer the active one-way direction refuses: a peer-only item under
    # upload-only, or a local-only item under download-only. Like EXCLUDED it is
    # a diagnostic, never planned or counted as pending, shown only behind the
    # "show not applied" view option and never selectable.
    TO_DOWNLOAD_BLOCKED = "to_download_blocked"
    TO_UPLOAD_BLOCKED = "to_upload_blocked"


# Per-file status label i18n keys, resolved with ``tr()`` per row so a live
# language change is reflected without rebuilding the table or detail view.
STATUS_TEXT_KEYS: dict[TransferStatus, str] = {
    TransferStatus.LOCAL: "detail.local",
    TransferStatus.SYNCED: "detail.synced",
    TransferStatus.TO_DOWNLOAD: "detail.to_download",
    TransferStatus.TO_UPLOAD: "detail.to_upload",
    TransferStatus.TO_DELETE: "detail.to_delete",
    TransferStatus.TO_RENAME: "detail.to_rename",
    TransferStatus.DOWNLOADING: "detail.downloading",
    TransferStatus.UPLOADING: "detail.uploading",
    TransferStatus.DELETED: "detail.deleted",
    TransferStatus.QUEUED: "detail.pending",
    TransferStatus.TRANSFERRING: "detail.transferring",
    TransferStatus.COMPLETED: "detail.completed",
    TransferStatus.ERROR: "status.error",
    TransferStatus.DEFERRED: "detail.deferred",
    TransferStatus.EXCLUDED: "detail.excluded",
    TransferStatus.TO_DOWNLOAD_BLOCKED: "detail.blocked_download",
    TransferStatus.TO_UPLOAD_BLOCKED: "detail.blocked_upload",
}


def status_text_key(status: TransferStatus) -> str:
    """The i18n key for one per-file status, with a localized unknown fallback."""
    return STATUS_TEXT_KEYS.get(status, "status.unknown")


# A transfer that is under way (or queued to start): the row's direction is the
# activity happening now, not a plan. One definition shared by the folder
# aggregation (direction glyph and status) and the window's link-state guard.
IN_FLIGHT_STATUSES = frozenset(
    {
        TransferStatus.DOWNLOADING,
        TransferStatus.UPLOADING,
        TransferStatus.QUEUED,
        TransferStatus.TRANSFERRING,
    }
)

# Rows whose bytes still have to move: planned transfers and those under way.
# The share-wide "left" total and its arrival estimate sum over these.
TRANSFER_WORK_STATUSES = IN_FLIGHT_STATUSES | {
    TransferStatus.TO_DOWNLOAD,
    TransferStatus.TO_UPLOAD,
}

# Statuses that mean "nothing pending": the row is not a change the user still
# has to see. LOCAL is the pre-comparison state (exists here, not classified
# yet), so it is not pending work either; DELETED only lives for a moment.
RESTING_STATUSES = frozenset(
    {
        TransferStatus.LOCAL,
        TransferStatus.SYNCED,
        TransferStatus.COMPLETED,
        TransferStatus.DELETED,
        TransferStatus.TO_DOWNLOAD_BLOCKED,
        TransferStatus.TO_UPLOAD_BLOCKED,
    }
)


# Status colors for the file table. The light-theme palette is deliberately
# darker than the material 400 shades: on a white background the green, amber
# and blue were hard to read. The dark-theme palette keeps the brighter shades.
STATUS_COLORS = {
    TransferStatus.LOCAL: QColor(97, 97, 97),  # Gray 700
    TransferStatus.SYNCED: QColor(46, 125, 50),  # Green 800 (#2e7d32)
    TransferStatus.TO_DOWNLOAD: QColor(0, 131, 143),  # Cyan 800 (#00838f)
    TransferStatus.TO_UPLOAD: QColor(239, 108, 0),  # Orange 800 (#ef6c00)
    TransferStatus.TO_DELETE: QColor(198, 40, 40),  # Red 800 (#c62828)
    TransferStatus.TO_RENAME: QColor(106, 27, 154),  # Purple 800 (#6a1b9a)
    TransferStatus.DOWNLOADING: QColor(21, 101, 192),  # Blue 800 (#1565c0)
    TransferStatus.UPLOADING: QColor(166, 124, 0),  # Dark amber (#a67c00)
    TransferStatus.DELETED: QColor(198, 40, 40),  # Red 800
    TransferStatus.QUEUED: QColor(97, 97, 97),  # Gray 700
    TransferStatus.TRANSFERRING: QColor(21, 101, 192),  # Blue 800
    TransferStatus.COMPLETED: QColor(46, 125, 50),  # Green 800
    TransferStatus.ERROR: QColor(198, 40, 40),  # Red 800
    # A wait like QUEUED: the engine owns the path and will retry it.
    TransferStatus.DEFERRED: QColor(97, 97, 97),  # Gray 700
    # Information, not an outcome: an excluded row reads as muted.
    TransferStatus.EXCLUDED: QColor(130, 130, 130),  # Gray 500
    # A direction-blocked row is likewise information, muted like excluded.
    TransferStatus.TO_DOWNLOAD_BLOCKED: QColor(130, 130, 130),  # Gray 500
    TransferStatus.TO_UPLOAD_BLOCKED: QColor(130, 130, 130),  # Gray 500
}

# Brighter variants for the dark theme (material 400 shades).
STATUS_COLORS_DARK = {
    TransferStatus.LOCAL: QColor(158, 158, 158),  # Gray 400
    TransferStatus.SYNCED: QColor(102, 187, 106),  # Green 400 (#66bb6a)
    TransferStatus.TO_DOWNLOAD: QColor(38, 198, 218),  # Cyan 400 (#26c6da)
    TransferStatus.TO_UPLOAD: QColor(255, 167, 38),  # Orange 400 (#ffa726)
    TransferStatus.TO_DELETE: QColor(239, 83, 80),  # Red 400 (#ef5350)
    TransferStatus.TO_RENAME: QColor(171, 71, 188),  # Purple 400 (#ab47bc)
    TransferStatus.DOWNLOADING: QColor(66, 165, 245),  # Blue 400 (#42a5f5)
    TransferStatus.UPLOADING: QColor(255, 202, 40),  # Amber 400 (#ffca28)
    TransferStatus.DELETED: QColor(239, 83, 80),  # Red 400
    TransferStatus.QUEUED: QColor(158, 158, 158),  # Gray 400
    TransferStatus.TRANSFERRING: QColor(66, 165, 245),  # Blue 400
    TransferStatus.COMPLETED: QColor(102, 187, 106),  # Green 400
    TransferStatus.ERROR: QColor(239, 83, 80),  # Red 400
    TransferStatus.DEFERRED: QColor(158, 158, 158),  # Gray 400
    TransferStatus.EXCLUDED: QColor(158, 158, 158),  # Gray 400
    TransferStatus.TO_DOWNLOAD_BLOCKED: QColor(158, 158, 158),  # Gray 400
    TransferStatus.TO_UPLOAD_BLOCKED: QColor(158, 158, 158),  # Gray 400
}


# Statuses where no progress bar should be shown
_NO_PROGRESS_STATUSES = {
    TransferStatus.LOCAL,
    TransferStatus.SYNCED,
    TransferStatus.COMPLETED,
    TransferStatus.TO_DELETE,
    TransferStatus.TO_RENAME,
    TransferStatus.DELETED,
    TransferStatus.ERROR,
    TransferStatus.DEFERRED,
    TransferStatus.EXCLUDED,
    TransferStatus.TO_DOWNLOAD_BLOCKED,
    TransferStatus.TO_UPLOAD_BLOCKED,
}

# An upload's progress counts the bytes handed to the transport, not the bytes
# the peer has received: while the row is in flight the bar never reads as
# finished, or a burst absorbed by the socket/relay buffers would look complete
# long before the receiver commits the file. Downloads are unaffected — there
# the bytes really arrived.
_UPLOAD_MAX_PROGRESS = 99

# Idle time after which an in-flight row's last progress sample counts as stale:
# the engine's terminal event was lost or delayed, so a later status answer (even
# a dry-run one) may resolve the row instead of leaving a frozen bar. Shared by
# the stalled-row re-ask and the status-update guard.
IN_FLIGHT_STALE_SECONDS = 60.0
# An upload whose wire total is fully handed over is waiting for the receiver's
# commit, which the terminal event confirms. If that event is lost, waiting the
# normal stale timeout leaves the row at the 99% cap and its folder showing a
# stale speed; this shorter grace lets the consistency refresh resolve it.
UPLOAD_COMMIT_GRACE_SECONDS = 3.0


def clamp_upload_progress(percent: int, *, uploading: bool) -> int:
    """Cap *percent* so an in-flight upload never claims a finished file.

    ``percent`` is -1 when there is nothing measurable to show, which passes
    through unchanged.
    """
    if uploading and percent > _UPLOAD_MAX_PROGRESS:
        return _UPLOAD_MAX_PROGRESS
    return percent


# Transfer-rate window. Progress samples arrive every 0.25 s (the client's
# PROGRESS_MIN_INTERVAL), so the displayed rate is the bytes moved over the last
# ~1 s of samples: unbiased (no ramp like an EMA), reacts within a second and
# still hides the per-chunk staircase of the limiter.
SPEED_WINDOW_SECONDS = 1.0
_SAMPLE_HISTORY = 64
# A progress gap longer than this re-anchors the rate calculation. Progress
# samples arrive every 0.25 s while bytes move, so a gap of a few seconds means
# a pause/resume (or a resumed upload whose first sample jumps to the
# resumption offset): the measurement restarts at the fresh sample instead of
# folding the idle time into the window.
_SAMPLE_GAP_RESET_SECONDS = SPEED_WINDOW_SECONDS * 4
# Shortest interval a rate may be measured over. The client ticks every 0.25 s
# but flushes its final sample as soon as ``transferred >= total``, so the last
# two samples of a burst can be milliseconds apart — dividing by such an
# interval reported a transport burst at hundreds of MB/s. Below this the
# previous measurement stands (and none is shown when there never was one).
_RATE_MIN_INTERVAL = 0.1


@dataclass(slots=True)
class FileTransfer:
    """Represents a file transfer (download or upload).

    ``slots=True`` drops the per-instance ``__dict__`` (the panel can hold one
    row per scanned file), and ``_samples`` is allocated lazily so a resting or
    never-transferred row does not carry a 64-slot deque.
    """

    filepath: str
    direction: str  # "↓" or "↑"
    size: int = 0
    bytes_transferred: int = 0
    start_time: float = field(default_factory=time)
    # Wall clock of the last progress sample (0 = none yet). A row in flight
    # whose engine stopped reporting on it is stale: the panel asks for a status
    # refresh instead of leaving a frozen bar forever.
    last_progress_at: float = 0.0
    status: TransferStatus = TransferStatus.QUEUED
    mtime: float = 0.0  # Last modification time (epoch seconds)
    # Why the ignore rules skip this entry. Set only on ``EXCLUDED`` rows, which
    # the panel fills when the "show excluded items" view option is on.
    exclusion: ExclusionReason | None = None
    # Device coverage of a serving classification: how many live devices hold
    # this identity out of how many were compared (-1 = unknown).
    holders: int = -1
    devices: int = -1
    # Wall clock of the last SYNCED verdict (0 = none this session): the detail
    # pane's Last synced row reads it.
    last_synced_at: float = 0.0
    # Bytes actually crossing the wire (compressed upload size, delta payload
    # size) driving the progress bar; ``size`` keeps the on-disk size for the
    # Size column. 0 means "same as size".
    progress_total: int = 0
    _speed_bps: float = field(default=0.0, repr=False, compare=False)
    # Rate-sampling history, created on the first ``note_progress`` of a real
    # transfer only; ``None`` means "never transferred".
    _samples: deque[tuple[float, int]] | None = field(default=None, repr=False, compare=False)

    @property
    def filename(self) -> str:
        # Directory rows carry a trailing "/": strip it so the name is the
        # entry itself, not an empty basename.
        return posixpath.basename(self.filepath.rstrip("/"))

    @property
    def path(self) -> str:
        return posixpath.dirname(self.filepath.rstrip("/"))

    @property
    def total_bytes(self) -> int:
        """Transfer total used by the progress bar and the ETA."""
        return self.progress_total or self.size

    @property
    def remaining(self) -> int:
        return max(0, self.total_bytes - self.bytes_transferred)

    def _ensure_samples(self) -> deque[tuple[float, int]]:
        """Allocate (once) the rate-sampling deque for a transferring row."""
        samples = self._samples
        if samples is None:
            samples = self._samples = deque(maxlen=_SAMPLE_HISTORY)
        return samples

    def start_transfer(self, direction: str, now: float | None = None) -> None:
        """Mark a (re)started transfer and restart rate sampling."""
        ts = time() if now is None else now
        self.direction = direction
        self.status = TransferStatus.UPLOADING if direction == "↑" else TransferStatus.DOWNLOADING
        self.bytes_transferred = 0
        self.progress_total = 0
        self.start_time = ts
        self.last_progress_at = ts
        self._speed_bps = 0.0
        if self._samples is not None:
            self._samples.clear()

    def stop_transfer(self) -> None:
        """Return an interrupted row to its resting state."""
        self.status = TransferStatus.LOCAL
        self.direction = "—"
        self.bytes_transferred = 0
        self.progress_total = 0
        self.last_progress_at = 0.0
        self._speed_bps = 0.0
        if self._samples is not None:
            self._samples.clear()

    def note_progress(self, transferred: int, now: float | None = None) -> None:
        """Record a progress sample and refresh the transfer rate.

        The rate is ``bytes moved / time elapsed`` across the samples of the
        last ``SPEED_WINDOW_SECONDS``: a since-start average would stay low
        after an idle pause and overshoot on a burst, and a per-sample rate
        would flicker with the chunk granularity of the limiter. A sample that
        goes backwards (restart) or arrives after a gap longer than the window
        (pause/resume) clears the history and anchors the measurement at the
        new sample, so a resumed upload never folds its idle time into the rate.
        """
        ts = time() if now is None else now
        self.bytes_transferred = transferred
        self.last_progress_at = ts
        samples = self._ensure_samples()
        if samples and (
            transferred < samples[-1][1] or ts - samples[-1][0] > _SAMPLE_GAP_RESET_SECONDS
        ):
            # Progress went backwards (restart/resume) or the gap since the
            # last sample is longer than the rate window: drop the history and
            # anchor the measurement at this sample.
            samples.clear()
            self._speed_bps = 0.0
        samples.append((ts, transferred))
        if len(samples) < 2:
            return
        # Keep one anchor sample at (or just before) the window edge, so the
        # measured interval is the window itself, not the whole transfer.
        edge = ts - SPEED_WINDOW_SECONDS
        while len(samples) > 2 and samples[1][0] <= edge:
            samples.popleft()
        t0, b0 = samples[0]
        dt = ts - t0
        if dt < _RATE_MIN_INTERVAL:
            # Too short an interval to be a measurement (the engine's final
            # flush can land milliseconds after the previous sample): keep the
            # last real rate instead of dividing a burst by a millisecond.
            return
        self._speed_bps = max(0.0, (transferred - b0) / dt)

    def upload_completion_pending(
        self, now: float, grace: float = UPLOAD_COMMIT_GRACE_SECONDS
    ) -> bool:
        """Whether an upload handed over every wire byte and awaits its commit."""
        return (
            self.status is TransferStatus.UPLOADING
            and self.total_bytes > 0
            and self.bytes_transferred >= self.total_bytes
            and self.last_progress_at > 0
            and now - self.last_progress_at >= grace
        )

    @property
    def speed_bps(self) -> float | None:
        """Current transfer rate in bytes/second, or None when not transferring."""
        if self.status not in (TransferStatus.DOWNLOADING, TransferStatus.UPLOADING):
            return None
        return self._speed_bps if self._speed_bps > 0 else None

    @property
    def eta_seconds(self) -> float | None:
        """Remaining time, or ``None`` when no honest estimate exists."""
        rate = self.speed_bps
        # ``total_bytes <= 0`` means the transfer reports an unknown total (a
        # peer that cannot map its wire bytes onto the file): there is nothing to
        # project an arrival from. A ``remaining`` of zero means the receiver
        # already holds every byte but the row is still in flight: the bar waits
        # for the terminal event, so a ``0s`` ETA would be a claim the row cannot
        # keep.
        if rate is None or self.total_bytes <= 0 or self.remaining <= 0:
            return None
        return self.remaining / rate
