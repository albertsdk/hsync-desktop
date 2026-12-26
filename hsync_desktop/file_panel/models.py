# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""
Data models for file panel.

Contains TransferStatus enum, FileTransfer dataclass, and related constants.
"""

from __future__ import annotations

import posixpath
from collections import deque
from collections.abc import Collection
from dataclasses import dataclass, field
from enum import Enum
from math import inf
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

    # ``Enum.__hash__`` is Python code (``hash(self._name_)``) and every
    # status-keyed dict/set lookup of the folder aggregation pays it per row.
    # Members are singletons compared by identity, so the C identity hash is
    # consistent with equality (the old value was a per-process salted str hash).
    __hash__ = object.__hash__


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


# Status colors for the file table. Every non-muted status reaches 4.5:1 (WCAG
# AA text) on both row backgrounds of its theme (Base and AlternateBase):
# ``tests/test_file_panel.py::TestStatusColors``. Excluded and direction-blocked
# rows are deliberately greyed like inactive controls.
STATUS_COLORS = {
    TransferStatus.LOCAL: QColor(97, 97, 97),  # Gray 700
    TransferStatus.SYNCED: QColor(45, 123, 49),  # Green 800, darkened (#2d7b31)
    TransferStatus.TO_DOWNLOAD: QColor(0, 119, 130),  # Cyan 800, darkened (#007782)
    TransferStatus.TO_UPLOAD: QColor(176, 79, 0),  # Orange 800, darkened (#b04f00)
    TransferStatus.TO_DELETE: QColor(198, 40, 40),  # Red 800 (#c62828)
    TransferStatus.TO_RENAME: QColor(106, 27, 154),  # Purple 800 (#6a1b9a)
    TransferStatus.DOWNLOADING: QColor(21, 101, 192),  # Blue 800 (#1565c0)
    TransferStatus.UPLOADING: QColor(138, 101, 0),  # Dark amber (#8a6500)
    TransferStatus.DELETED: QColor(198, 40, 40),  # Red 800
    TransferStatus.QUEUED: QColor(97, 97, 97),  # Gray 700
    TransferStatus.TRANSFERRING: QColor(21, 101, 192),  # Blue 800
    TransferStatus.COMPLETED: QColor(45, 123, 49),  # Green 800, darkened
    TransferStatus.ERROR: QColor(198, 40, 40),  # Red 800
    # A wait like QUEUED: the engine owns the path and will retry it.
    TransferStatus.DEFERRED: QColor(97, 97, 97),  # Gray 700
    # Information, not an outcome: an excluded row reads as muted.
    TransferStatus.EXCLUDED: QColor(130, 130, 130),  # Gray 500
    # A direction-blocked row is likewise information, muted like excluded.
    TransferStatus.TO_DOWNLOAD_BLOCKED: QColor(130, 130, 130),  # Gray 500
    TransferStatus.TO_UPLOAD_BLOCKED: QColor(130, 130, 130),  # Gray 500
}

# Brighter variants for the dark theme (material 400 shades; red and purple
# one or two steps lighter, the 400 shades fell below 4.5:1 on #2d2d2d).
STATUS_COLORS_DARK = {
    TransferStatus.LOCAL: QColor(158, 158, 158),  # Gray 400
    TransferStatus.SYNCED: QColor(102, 187, 106),  # Green 400 (#66bb6a)
    TransferStatus.TO_DOWNLOAD: QColor(38, 198, 218),  # Cyan 400 (#26c6da)
    TransferStatus.TO_UPLOAD: QColor(255, 167, 38),  # Orange 400 (#ffa726)
    TransferStatus.TO_DELETE: QColor(229, 115, 115),  # Red 300 (#e57373)
    TransferStatus.TO_RENAME: QColor(206, 147, 216),  # Purple 200 (#ce93d8)
    TransferStatus.DOWNLOADING: QColor(66, 165, 245),  # Blue 400 (#42a5f5)
    TransferStatus.UPLOADING: QColor(255, 202, 40),  # Amber 400 (#ffca28)
    TransferStatus.DELETED: QColor(229, 115, 115),  # Red 300
    TransferStatus.QUEUED: QColor(158, 158, 158),  # Gray 400
    TransferStatus.TRANSFERRING: QColor(66, 165, 245),  # Blue 400
    TransferStatus.COMPLETED: QColor(102, 187, 106),  # Green 400
    TransferStatus.ERROR: QColor(229, 115, 115),  # Red 300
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
# commit, which only the terminal event confirms. Past this grace the row says it
# awaits confirmation and stops claiming a speed.
UPLOAD_COMMIT_GRACE_SECONDS = 3.0
# A device that receives nothing for this long has no arrival time. Longer than the
# rate window: over a slow link one chunk can take several seconds.
STALLED_SECONDS = 10.0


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
# ~3 s of samples: unbiased (no ramp like an EMA), and long enough to hide the
# per-chunk staircase of the limiter and the jitter between several peers.
SPEED_WINDOW_SECONDS = 3.0
# A folder's counter advances in steps (one per child sample, one per child that
# starts or ends), so its window spans several steps; shorter, a file boundary
# would still read as a dip.
FOLDER_SPEED_WINDOW_SECONDS = 3.0
_SAMPLE_HISTORY = 64
# A sample gap longer than this re-anchors the rate calculation. Samples arrive
# every 0.25 s while bytes move, so such a gap means a pause/resume (or a resumed
# upload whose first sample jumps to the resumption offset): the measurement
# restarts at the fresh sample instead of folding the idle time into the window.
_SAMPLE_GAP_RESET_SECONDS = 4.0
# Shortest interval a rate may be measured over. The client ticks every 0.25 s
# but flushes its final sample as soon as ``transferred >= total``, so the last
# two samples of a burst can be milliseconds apart — dividing by such an
# interval reported a transport burst at hundreds of MB/s. Below this the
# previous measurement stands (and none is shown when there never was one).
_RATE_MIN_INTERVAL = 0.1

# Settled outcomes of a transfer: a planned row that reached one of these moved
# all of its bytes.
_DONE_STATUSES = frozenset({TransferStatus.SYNCED, TransferStatus.COMPLETED})
# Statuses in which bytes are moving now (a rate and a fraction exist).
MOVING_STATUSES = frozenset({TransferStatus.DOWNLOADING, TransferStatus.UPLOADING})


class RateMeter:
    """Rate of a cumulative counter, measured over a sliding time window.

    The rate is ``advance / elapsed`` across the samples of the last ``window``
    seconds: a since-start average would stay low after an idle pause and
    overshoot on a burst, and a per-sample rate would flicker with the sample
    granularity. A sample that goes backwards or arrives after a long gap
    clears the history and anchors the measurement at the new sample.

    ``monotonic`` counters (a folder's sum over its children) instead absorb a
    decrease — a child restarting or leaving the sum — as "no advance", so one
    retry does not discard the whole window.
    """

    __slots__ = ("_last_raw", "_monotonic", "_offset", "_samples", "_window", "rate")

    def __init__(self, window: float = SPEED_WINDOW_SECONDS, *, monotonic: bool = False) -> None:
        self._window = window
        self._monotonic = monotonic
        self._samples: deque[tuple[float, float]] = deque(maxlen=_SAMPLE_HISTORY)
        self._offset = 0.0
        self._last_raw: float | None = None
        # ``None`` until a first interval was measured.
        self.rate: float | None = None

    def reset(self) -> None:
        self._samples.clear()
        self._offset = 0.0
        self._last_raw = None
        self.rate = None

    def note(self, value: float, now: float) -> None:
        """Record the counter's *value* at *now* and refresh ``rate``."""
        if self._monotonic:
            if self._last_raw is not None and value < self._last_raw:
                self._offset += self._last_raw - value
            self._last_raw = value
            value += self._offset
        samples = self._samples
        if samples and (value < samples[-1][1] or now - samples[-1][0] > _SAMPLE_GAP_RESET_SECONDS):
            samples.clear()
            self.rate = None
        samples.append((now, value))
        if len(samples) < 2:
            return
        # Keep one anchor sample at (or just before) the window edge, so the
        # measured interval is the window itself, not the whole history.
        edge = now - self._window
        while len(samples) > 2 and samples[1][0] <= edge:
            samples.popleft()
        t0, v0 = samples[0]
        dt = now - t0
        if dt < _RATE_MIN_INTERVAL:
            return
        self.rate = max(0.0, (value - v0) / dt)


class FolderRateMeter:
    """A folder's transfer rate and its progress rate, sampled per view refresh.

    A folder's rate is measured on its own cumulative counters, not summed from
    its children's rates: a child that finishes keeps its bytes in the counter
    and a child too small to produce a rate of its own still advances it, so the
    folder speed does not drop at every file boundary. ``wire`` counts the bytes
    crossing the network (the Speed column); ``work`` counts the plan units
    completed (``FileTransfer.work_done``), the scale of the bar and the time left.
    """

    __slots__ = ("wire", "work")

    def __init__(self) -> None:
        self.wire = RateMeter(FOLDER_SPEED_WINDOW_SECONDS, monotonic=True)
        self.work = RateMeter(FOLDER_SPEED_WINDOW_SECONDS, monotonic=True)

    def note(self, wire_moved: float, work_done: float, now: float) -> None:
        self.wire.note(wire_moved, now)
        self.work.note(work_done, now)


class DeviceRates:
    """How fast each device receives, in plan units, over everything it is sent.

    A device's bandwidth is shared by all the files it fetches at once, so its
    rate says when its whole backlog ends; the rate of one file does not.
    """

    # Samples of parallel files come in bursts; spacing them keeps the meter's
    # bounded history longer than its window.
    _MIN_SPACING = 0.1

    __slots__ = ("_counters", "_meters", "_noted_at")

    def __init__(self) -> None:
        self._counters: dict[str, float] = {}
        self._meters: dict[str, RateMeter] = {}
        self._noted_at: dict[str, float] = {}

    def note(self, device: str, advance: float, now: float) -> None:
        """Add *advance* plan units delivered to *device*."""
        total = self._counters[device] = self._counters.get(device, 0.0) + max(0.0, advance)
        if device in self._noted_at and now - self._noted_at[device] < self._MIN_SPACING:
            return
        self._noted_at[device] = now
        if device not in self._meters:
            self._meters[device] = RateMeter(FOLDER_SPEED_WINDOW_SECONDS)
        self._meters[device].note(total, now)

    def current(self, now: float) -> dict[str, float]:
        """The measured rate of every device that received something just now."""
        return {
            device: meter.rate
            for device, meter in self._meters.items()
            if meter.rate and now - self._noted_at[device] <= FOLDER_SPEED_WINDOW_SECONDS
        }


# Direction glyphs a row carries (main-window code and tests compare the literals).
DIR_DOWN = "↓"
DIR_UP = "↑"
DIR_BOTH = "↕"  # a folder moving data both ways
DIR_DELETE = "✕"
DIR_RENAME = "⇄"
DIR_NONE = "—"


class AttemptState(Enum):
    """Where one device's copy of a file stands."""

    ACTIVE = "active"
    DONE = "done"
    # Gave up: its bytes stay counted until the retry takes its place, so the
    # row's percentage does not drop at every retry.
    FAILED = "failed"


@dataclass(slots=True)
class TransferAttempt:
    """One attempt (``transfer_id``) feeding a row.

    A serving device sends the same file to several devices at once; each serve
    is an attempt with its own counter, total and rate.
    """

    transferred: int = 0
    # As reported: < 0 unknown, 0 "use the row's own size".
    total: int = 0
    last_at: float = 0.0
    state: AttemptState = AttemptState.ACTIVE
    # The device being served ("" = unknown) and the content it gets, as the
    # file's (mtime, size) on disk when the attempt started (None = unknown).
    device: str = ""
    version: tuple[int, int] | None = None
    # Fraction of the file already reported to ``DeviceRates``.
    counted: float = 0.0
    # Dropped with the attempt's end: a finished copy has no rate.
    meter: RateMeter | None = field(default_factory=RateMeter, repr=False, compare=False)


@dataclass(slots=True)
class FileTransfer:
    """Represents a file transfer (download or upload).

    ``slots=True`` drops the per-instance ``__dict__`` (the panel can hold one
    row per scanned file), and ``attempts`` is allocated lazily so a resting or
    never-transferred row does not carry a 64-slot deque.

    ``bytes_transferred`` and ``progress_total`` describe the row as a whole: the
    sums over its ``attempts``, plus the copies that have not started yet.
    """

    filepath: str
    direction: str  # DIR_DOWN or DIR_UP
    size: int = 0
    bytes_transferred: int = 0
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
    # The row's weight in its folder's progress, pinned from the plan (on-disk
    # size) when the row becomes transfer work, so a wire total that differs
    # (compression, delta) or turns out unknown never rescales the folder bar.
    # 0 = not pinned (see ``work_bytes``).
    plan_bytes: int = 0
    # Attempt the last tagged progress sample belonged to ("" = none yet).
    transfer_id: str = ""
    # An upload that handed over every byte a while ago and still has no
    # terminal event (``UPLOAD_COMMIT_GRACE_SECONDS``).
    awaiting_commit: bool = False
    # Attempts of the current run by ``transfer_id``; ``None`` outside a run.
    attempts: dict[str, TransferAttempt] | None = field(default=None, repr=False, compare=False)
    # Devices still missing the file that have not started fetching it. Counting
    # them from the start keeps the bar from dropping when a later one joins.
    unstarted: int = 0
    # Content the current run delivers (see ``TransferAttempt.version``).
    version: tuple[int, int] | None = field(default=None, repr=False, compare=False)

    @property
    def filename(self) -> str:
        # Directory rows carry a trailing "/": strip it so the name is the
        # entry itself, not an empty basename.
        return posixpath.basename(self.filepath.rstrip("/"))

    @property
    def path(self) -> str:
        return posixpath.dirname(self.filepath.rstrip("/"))

    @property
    def status_key(self) -> str:
        """The i18n key of the row's status wording."""
        if self.awaiting_commit and self.status is TransferStatus.UPLOADING:
            return "detail.awaiting_confirmation"
        return status_text_key(self.status)

    @property
    def total_bytes(self) -> int:
        """Transfer total used by the progress bar and the ETA."""
        return self.progress_total or self.size

    @property
    def remaining(self) -> int:
        return max(0, self.total_bytes - self.bytes_transferred)

    @property
    def work_bytes(self) -> int:
        """Weight of this file in its folder's progress, in plan units.

        The pinned plan size, or — for a row that is transfer work but was never
        pinned — its on-disk size. A row that is neither (resting before the
        cycle) is not part of the folder's work, nor is a failed one: nothing
        will move it in this cycle, so it is not left to do (a retry's progress
        makes it work again).
        """
        if self.status is TransferStatus.ERROR:
            return 0
        if self.plan_bytes > 0:
            return self.plan_bytes
        if self.status in TRANSFER_WORK_STATUSES and not self.filepath.endswith("/"):
            return max(0, self.size)
        return 0

    @property
    def work_done(self) -> float:
        """Plan units of ``work_bytes`` already moved.

        The wire fraction scaled onto the plan size; a settled row moved all of
        it. A transfer with an unknown wire total has no measurable fraction.
        """
        return self._work_done_of(self.work_bytes)

    def _work_done_of(self, weight: int) -> float:
        """``work_done`` for an already computed ``work_bytes`` (*weight*)."""
        if weight <= 0:
            return 0.0
        status = self.status
        if status in _DONE_STATUSES and not self.unstarted:
            return float(weight)
        if status in MOVING_STATUSES or self.attempts:
            total = self.progress_total or self.size
            if total > 0:
                return weight * min(1.0, self.bytes_transferred / total)
        return 0.0

    def pin_plan(self) -> None:
        """Pin the row's weight in its folder's progress, unless already pinned."""
        if self.plan_bytes <= 0 and not self.filepath.endswith("/"):
            self.plan_bytes = max(0, self.size)

    def start_transfer(self, direction: str, now: float | None = None) -> None:
        """Mark a (re)started transfer and restart rate sampling."""
        ts = time() if now is None else now
        self.direction = direction
        self.status = (
            TransferStatus.UPLOADING if direction == DIR_UP else TransferStatus.DOWNLOADING
        )
        self.reset_run()
        self.awaiting_commit = False
        self.last_progress_at = ts

    def stop_transfer(self) -> None:
        """Return an interrupted row to its resting state."""
        self.status = TransferStatus.LOCAL
        self.direction = "—"
        self.reset_run()
        self.last_progress_at = 0.0

    def end_run(self) -> None:
        """Forget the attempts of a finished run (the row keeps its counters)."""
        self.attempts = None
        self.unstarted = 0
        self.version = None

    def reset_run(self) -> None:
        """Start counting from nothing: no attempt and no byte moved."""
        self.end_run()
        self.bytes_transferred = 0
        self.progress_total = 0

    def devices_to_reach(self, group: int = 0) -> int:
        """How many devices a new outgoing run has to reach (0 = unknown).

        ``group`` counts the other devices connected now: all there is to go by
        for a file no verdict covers yet. Otherwise the verdict names the devices
        missing the file, and any device it did not compare lacks it too. A device
        fetching a file they all hold means the content changed since, so every
        one of them needs it again.
        """
        if self.devices <= 0 or not 0 <= self.holders <= self.devices:
            return group
        missing = self.devices - self.holders + max(0, group - self.devices)
        return missing or self.devices

    def resume_run(self) -> bool:
        """Continue an outgoing run some device has yet to complete, if any."""
        if self.direction != DIR_UP or not self.is_run_open:
            return False
        self.status = TransferStatus.UPLOADING
        self.awaiting_commit = False
        return True

    def note_coverage(self, holders: int, devices: int) -> None:
        """Drop the devices a newer verdict no longer reports as missing the file.

        They got it from another device or left. The count only shrinks: a device
        that joins mid-run is counted when its attempt starts.
        """
        if self.unstarted and devices >= 0 and holders >= 0:
            missing = devices - holders - len(self._active_attempts())
            self.unstarted = min(self.unstarted, max(0, missing))
            self._sum_attempts()

    def _active_attempts(self) -> list[TransferAttempt]:
        return [a for a in (self.attempts or {}).values() if a.state is AttemptState.ACTIVE]

    @property
    def is_run_open(self) -> bool:
        """Whether some device has yet to get the file, by a retry or a first try."""
        return self.unstarted > 0 or self.has_failed_attempt

    @property
    def has_failed_attempt(self) -> bool:
        return any(a.state is AttemptState.FAILED for a in (self.attempts or {}).values())

    @property
    def device_progress(self) -> tuple[int, int]:
        """Devices served and devices to serve in the current run."""
        attempts = (self.attempts or {}).values()
        done = sum(a.state is AttemptState.DONE for a in attempts)
        return done, len(attempts) + self.unstarted

    def _attempt(
        self,
        transfer_id: str,
        now: float,
        device: str = "",
        version: tuple[int, int] | None = None,
    ) -> TransferAttempt | None:
        """The attempt a sample belongs to, registering a new one.

        ``None`` for an untagged sample several attempts could claim.
        """
        attempts = self.attempts
        if attempts is None:
            attempts = self.attempts = {}
        if transfer_id in attempts:
            return attempts[transfer_id]
        if not transfer_id and attempts:
            active = self._active_attempts()
            return active[0] if len(active) == 1 else None
        if self.direction != DIR_UP:
            # A device receives a file once: another attempt replaces the first.
            attempts.clear()
        if version is not None:
            if self.version not in (None, version):
                self._expire_delivered()
            self.version = version
        self._claim_place(now, device)
        attempt = attempts[transfer_id] = TransferAttempt(
            last_at=now, device=device, version=version
        )
        return attempt

    def _expire_delivered(self) -> None:
        """The file changed: the devices already served need it again."""
        attempts = self.attempts or {}
        for key in [k for k, a in attempts.items() if a.state is AttemptState.DONE]:
            del attempts[key]
            self.unstarted += 1

    def _claim_place(self, now: float, device: str) -> None:
        """Take the place of the device's own earlier copy, or of an open one.

        An open place is a copy that failed or went silent, unless it is known to
        belong to another device, or one that never started.
        """
        attempts = self.attempts or {}
        for key, attempt in attempts.items():
            if device and attempt.device == device:
                del attempts[key]
                return
        for key, attempt in attempts.items():
            if device and attempt.device:
                continue
            if attempt.state is AttemptState.FAILED or (
                attempt.state is AttemptState.ACTIVE
                and now - attempt.last_at >= IN_FLIGHT_STALE_SECONDS
            ):
                del attempts[key]
                return
        self.unstarted = max(0, self.unstarted - 1)

    def _fraction(self, attempt: TransferAttempt) -> float:
        """How much of the file one attempt delivered (0..1)."""
        total = attempt.total or self.size
        return min(1.0, attempt.transferred / total) if total > 0 else 0.0

    def take_advance(self, transfer_id: str) -> tuple[str, float]:
        """The device of an attempt and the plan units it got since the last call."""
        attempt = (self.attempts or {}).get(transfer_id)
        if attempt is None:
            return "", 0.0
        fraction = self._fraction(attempt)
        advance = fraction - attempt.counted
        attempt.counted = fraction
        return attempt.device, max(0.0, advance) * self.plan_bytes

    def is_covered_by(self, devices: Collection[str]) -> bool:
        """Whether every attempt under way goes to a device of *devices*."""
        active = self._active_attempts()
        return bool(active) and all(a.device in devices for a in active)

    def left_for(self, devices: Collection[str], weight: int, group: int) -> dict[str, float]:
        """Plan units each of *devices* still has to get of this outgoing file.

        A copy that has not started names no device: it is shared out among the
        ones that may be missing it.
        """
        if self.direction != DIR_UP or (self.status in _DONE_STATUSES and not self.unstarted):
            return {}
        served = {a.device: a for a in (self.attempts or {}).values()}
        waiting = self.unstarted if served else self.devices_to_reach(group) or 1
        absent = [device for device in devices if device not in served]
        share = min(1.0, waiting / len(absent)) if absent else 0.0
        left = dict.fromkeys(absent, weight * share)
        for device, attempt in served.items():
            if device in devices:
                left[device] = weight * (1.0 - self._fraction(attempt))
        return left

    def postpone_attempt(self, transfer_id: str, version: tuple[int, int] | None) -> None:
        """End an attempt overtaken by *version*, which its device will fetch.

        The copies delivered of any other version are missing again too.
        """
        attempts = self.attempts or {}
        outdated = [
            key
            for key, attempt in attempts.items()
            if key == transfer_id
            or (
                attempt.state is AttemptState.DONE
                and None not in (version, attempt.version)
                and attempt.version != version
            )
        ]
        for key in outdated:
            del attempts[key]
            self.unstarted += 1
        self._sum_attempts()
        if not self._active_attempts():
            self.status = TransferStatus.TO_UPLOAD

    def _sum_attempts(self) -> None:
        """Derive the row's counters from its attempts."""
        attempts = list((self.attempts or {}).values())
        self.bytes_transferred = sum(a.transferred for a in attempts)
        if not attempts:
            self.progress_total = 0
        elif len(attempts) == 1 and not self.unstarted:
            self.progress_total = attempts[0].total or self.progress_total
        elif any(a.total < 0 for a in attempts):
            self.progress_total = -1
        else:
            pending = self.unstarted * self.size
            self.progress_total = pending + sum(a.total or self.size for a in attempts)

    def note_progress(
        self,
        transferred: int,
        now: float | None = None,
        *,
        transfer_id: str = "",
        total: int = 0,
        device: str = "",
        version: tuple[int, int] | None = None,
    ) -> None:
        """Record a progress sample of one attempt and refresh the row's sums."""
        ts = time() if now is None else now
        attempt = self._attempt(transfer_id, ts, device, version)
        if attempt is None:
            return
        attempt.state = AttemptState.ACTIVE
        attempt.transferred = transferred
        attempt.total = total or attempt.total
        attempt.last_at = ts
        if attempt.meter is None:
            attempt.meter = RateMeter()
        attempt.meter.note(transferred, ts)
        self.last_progress_at = ts
        self._sum_attempts()
        if not self.handed_over:
            self.awaiting_commit = False

    def finish_attempt(self, transfer_id: str, state: AttemptState, now: float) -> bool:
        """End one attempt; return whether another one is still moving bytes.

        A completion that never produced a sample is registered here, so its
        device still counts. A failure without samples has nothing to hold.
        """
        known = transfer_id in (self.attempts or {})
        if known or state is AttemptState.DONE:
            attempt = self._attempt(transfer_id, now)
            if attempt is not None:
                attempt.state = state
                attempt.meter = None
                if state is AttemptState.DONE:
                    self._settle_delivered(transfer_id, attempt)
                self._sum_attempts()
        return any(now - a.last_at < IN_FLIGHT_STALE_SECONDS for a in self._active_attempts())

    def _settle_delivered(self, transfer_id: str, attempt: TransferAttempt) -> None:
        """Count a delivery, unless the file changed while it was under way."""
        outdated = attempt.version is not None and attempt.version != self.version
        if self.attempts and outdated:
            del self.attempts[transfer_id]
            self.unstarted += 1
            return
        attempt.total = attempt.total if attempt.total > 0 else self.size
        attempt.transferred = attempt.total

    @property
    def handed_over(self) -> bool:
        """Whether every attempt under way has sent all of its wire bytes."""
        if self.attempts is None:
            return 0 < self.total_bytes <= self.bytes_transferred
        active = self._active_attempts()
        return bool(active) and all(0 < (a.total or self.size) <= a.transferred for a in active)

    def upload_completion_pending(
        self, now: float, grace: float = UPLOAD_COMMIT_GRACE_SECONDS
    ) -> bool:
        """Whether an upload handed over every wire byte and awaits its commit."""
        return (
            self.status is TransferStatus.UPLOADING
            and self.last_progress_at > 0
            and now - self.last_progress_at >= grace
            and self.handed_over
        )

    def _time_left(self, attempt: TransferAttempt) -> float | None:
        """Seconds one attempt still needs; ``inf`` when stalled, None unmeasured."""
        left = (attempt.total or self.size) - attempt.transferred
        if left <= 0:
            return 0.0
        rate = attempt.meter.rate if attempt.meter is not None else None
        if rate == 0 or self.last_progress_at - attempt.last_at >= STALLED_SECONDS:
            return inf
        return left / rate if rate else None

    @property
    def speed_bps(self) -> float | None:
        """Bytes per second towards (or from) every device, None when not moving."""
        if self.status not in MOVING_STATUSES or self.awaiting_commit:
            return None
        # One that went silent while the others report keeps its last rate, which
        # no longer describes anything.
        oldest = self.last_progress_at - SPEED_WINDOW_SECONDS
        return (
            sum(
                a.meter.rate or 0.0
                for a in self._active_attempts()
                if a.meter is not None and a.last_at >= oldest
            )
            or None
        )

    @property
    def is_stalled(self) -> bool:
        """Whether a device under way receives nothing, so no end can be told."""
        return any(self._time_left(a) == inf for a in self._active_attempts())

    @property
    def eta_seconds(self) -> float | None:
        """Time until the last device is done, ``None`` without an honest estimate."""
        rate = self.speed_bps
        # ``total_bytes <= 0`` means the transfer reports an unknown total (a
        # peer that cannot map its wire bytes onto the file): there is nothing to
        # project an arrival from. A ``remaining`` of zero means the receiver
        # already holds every byte but the row is still in flight: the bar waits
        # for the terminal event, so a ``0s`` ETA would be a claim the row cannot
        # keep.
        if rate is None or self.total_bytes <= 0 or self.remaining <= 0:
            return None
        # The slowest device decides, not the average: the shared rate only bounds
        # the devices that have not started.
        slowest = max((self._time_left(a) or 0.0 for a in self._active_attempts()), default=0.0)
        return None if slowest == inf else max(self.remaining / rate, slowest)


class FolderWork:
    """Running totals of a folder's transfer work, fed one child at a time.

    ``total``/``done`` are in plan units (``FileTransfer.work_bytes`` /
    ``work_done``), the scale of the folder bar and its time left;
    ``wire_moved`` counts the bytes the children put on the wire, the counter
    behind the folder speed.

    With ``device_rates`` the time left follows the device that ends last: each
    one's own backlog at its own rate. ``group`` is the number of devices a file
    without a verdict has to reach.
    """

    __slots__ = (
        "_device_rates",
        "_group",
        "_left",
        "awaiting",
        "children_speed",
        "done",
        "errors",
        "moving",
        "slowest_eta",
        "stalled",
        "total",
        "unmeasured",
        "wire_moved",
    )

    def __init__(self, device_rates: dict[str, float] | None = None, group: int = 0) -> None:
        self._device_rates = device_rates or {}
        self._group = group
        self._left = dict.fromkeys(self._device_rates, 0.0)
        self.total = 0
        self.done = 0.0
        self.wire_moved = 0
        # Work in flight with an unknown wire total: no fraction to measure.
        self.unmeasured = 0
        self.children_speed = 0.0
        # Whether some child is moving bytes / only awaits the peer's commit.
        self.moving = False
        self.awaiting = False
        self.errors = 0
        # The slowest file whose devices have no rate of their own yet.
        self.slowest_eta = 0.0
        self.stalled = False

    def add(self, transfer: FileTransfer) -> None:
        weight = transfer.work_bytes
        if weight > 0:
            self.total += weight
            # ``work_done`` without recomputing ``work_bytes``.
            self.done += transfer._work_done_of(weight)
            self.wire_moved += max(0, transfer.bytes_transferred)
            if transfer.status in MOVING_STATUSES and transfer.total_bytes <= 0:
                self.unmeasured += weight
            if self._left:
                for device, left in transfer.left_for(self._left, weight, self._group).items():
                    self._left[device] += left
        if transfer.status in MOVING_STATUSES:
            if transfer.awaiting_commit:
                self.awaiting = True
            else:
                self.moving = True
            self.children_speed += transfer.speed_bps or 0.0
            if not (self._left and transfer.is_covered_by(self._left)):
                self.slowest_eta = max(self.slowest_eta, transfer.eta_seconds or 0.0)
            self.stalled = self.stalled or transfer.is_stalled
        if transfer.status is TransferStatus.ERROR or (
            transfer.attempts and transfer.has_failed_attempt
        ):
            self.errors += 1

    @property
    def progress(self) -> int:
        """Percentage of the work done, -1 when nothing is measurable.

        Work made only of unknown-total transfers gets an indeterminate bar, not
        a 0% that would read as stalled.
        """
        if self.total <= 0 or self.unmeasured >= self.total:
            return -1
        return int(self.done / self.total * 100)

    @property
    def remaining(self) -> float:
        """Plan units of work still to move."""
        return max(0.0, self.total - self.done)

    def rates(self, meter: FolderRateMeter | None, now: float) -> tuple[float, float | None]:
        """The folder speed and its time left (``None`` without an estimate).

        With a ``meter`` both are sampled from the folder's own counters; without
        one, or before it has measured, the children's summed rates stand in.
        """
        speed = work_rate = self.children_speed
        if meter is not None and self.total > 0:
            meter.note(self.wire_moved, self.done, now)
            if meter.wire.rate is not None:
                speed = meter.wire.rate
            if meter.work.rate is not None:
                work_rate = meter.work.rate
        if self.awaiting and not self.moving:
            # Nothing refreshes the view while a commit is awaited, so the meter
            # would freeze on the rate of the last burst.
            return 0.0, None
        remaining = self.remaining
        eta = (
            max(
                remaining / work_rate,
                self.slowest_eta,
                *(left / self._device_rates[device] for device, left in self._left.items()),
            )
            if work_rate > 0 and remaining > 0 and not self.stalled
            else None
        )
        return speed, eta
