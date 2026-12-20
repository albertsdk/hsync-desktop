# HSYNC Desktop — Data models & state

The desktop holds only **view-state**: it has no wire/sync models. Protocol types
it reads are imported from `hsync-common`; the rest are local UI dataclasses/enums.

## Reused common types (parsed, not redefined)

| Type | Source | Used by |
| ---- | ------ | ------- |
| `UiEventName` / `UiEventDict` / `parse_event_line` | `hsync_common.protocol.events` | `engine._handle_event` (`hsync_desktop/engine/process.py::HsyncEngine._handle_event`) |
| `CapabilitiesDoc` / `parse_capabilities` | `hsync_common.protocol.capabilities` | `engine.get_binary_capabilities` (`hsync_desktop/engine/cli.py::get_binary_capabilities`); UI gating |

Event payload shape + capability schema are SSOT in
[common data-models](../../hsync-common/llm-wiki/data-models.md). The desktop
must not assume fields beyond that schema.

## Local view-state

### FileTransfer (`hsync_desktop/file_panel/models.py::FileTransfer`)

Dataclass for one row in the transfer table.

It is a `slots=True` dataclass (the panel can hold one row per scanned file, so
no per-instance `__dict__`), and its `RateMeter` (backing `speed_bps` /
`eta_seconds`) is allocated lazily on the first `note_progress` of a real
transfer — a resting or never-transferred row carries none. The meter
re-anchors the measurement when a sample goes backwards (restart) or arrives
after a gap longer than four rate windows (pause/resume or a resumed upload
whose first sample jumps to the resumption offset): the fresh sample alone
yields no speed until a second one exists, so a resumed transfer never shows a
burst nor folds its idle time into the window.

| Field | Notes |
| ----- | ----- |
| `filepath` / `direction` | bucket-relative path with POSIX `/` separators on every host, plus `"↓"`/`"↑"` |
| `size` / `bytes_transferred` | progress inputs |
| `holders` / `devices` | device coverage of the last serving pass: how many live devices hold the identity out of how many were compared (`-1` = unknown, e.g. a requester-side preview); drives the `Synced · 2/3` suffix and the detail-pane Devices row |
| `start_time` | for ETA |
| `status` | a `TransferStatus` |
| `mtime` | last-modified time for the detail pane |
| `progress_total` | wire total of the transfer (compressed/delta size; `-1` = unknown, `0` = use `size`) |
| `plan_bytes` | the row's weight in its folder's progress, pinned from the plan's on-disk size (0 = not pinned); see *Folder progress, speed and time left* in [modules/ui.md](modules/ui.md) |
| `last_synced_at` | the engine's moment of the last agreement on the row (epoch s from `file_status.synced_at`; 0 = the causal store holds no agreement); feeds the detail-pane Last synced row, never dated by this process (ADR-0060) |

Derived: `filename` (`hsync_desktop/file_panel/models.py::FileTransfer.filename`), `path` (`hsync_desktop/file_panel/models.py::FileTransfer.path`),
`remaining` (`hsync_desktop/file_panel/models.py::FileTransfer.remaining`), `eta_seconds`
(`hsync_desktop/file_panel/models.py::FileTransfer.eta_seconds`, computed from the elapsed rate only while `DOWNLOADING`/`UPLOADING`),
`work_bytes` / `work_done` (`hsync_desktop/file_panel/models.py::FileTransfer.work_bytes` /
`hsync_desktop/file_panel/models.py::FileTransfer.work_done`, the row's folder-progress weight and the plan units it has moved).

### RateMeter / FolderRateMeter / FolderWork (`hsync_desktop/file_panel/models.py`)

- `hsync_desktop/file_panel/models.py::RateMeter` — windowed rate of a cumulative
  counter (re-anchors on a long gap; a `monotonic` meter absorbs a decrease as no
  advance, a plain one restarts). Shared by a file row and a folder.
- `hsync_desktop/file_panel/models.py::FolderRateMeter` — a folder's `wire` and
  `work` meters, owned by `FileTransferTable._folder_meters`.
- `hsync_desktop/file_panel/models.py::FolderWork` — per-aggregation accumulator
  of a folder's work (`total`/`done` in plan units, `wire_moved`), giving its
  `progress` and `rates` (speed, time left).

### ImportPhase / CopyProgress (`hsync_desktop/file_panel/import_ops.py::ImportPhase` / `hsync_desktop/file_panel/import_ops.py::CopyProgress`)

What the drag & drop import is doing, reported by
`hsync_desktop/file_panel/workers.py::ImportWorker` and rendered by
`hsync_desktop/file_panel/overlay.py::LoadingOverlay`. `ImportPhase` is the state of the item in
flight (`scan`, `copy`, `move`); `CopyProgress` carries the batch position
(`items_done`/`items_total`), the cumulative counters (`files_done`/`bytes_done`)
and the totals of the current item (`files_total`/`bytes_total`). Those two totals
are `None` while unknown — the item is still being counted, or the bounded count
gave up — which is what keeps the bar indeterminate instead of showing a
percentage that cannot be kept. `ImportItem` (`hsync_desktop/file_panel/import_ops.py::ImportItem`)
is the resolved plan: one source copied or moved to an absolute destination.

### PreviewStats / PreviewItem (`hsync_desktop/preview_summary_dialog.py::PreviewStats`)

The plan one comparison produced, as the confirmation renders it: counters and
sizes per action (`to_download`/`to_upload`/`to_delete`/`to_rename`/`synced`,
`download_size`/`upload_size`/`delete_size`), with `to_delete_remote` the subset
of `to_delete` removed on the other devices (a `PreviewItem` whose `action` is
`delete_remote`), the engine-reported facts
(`skipped_deletes`, `blocked_download`/`blocked_upload`, `guard_deletes`/`guard_local` and the
`guard_side` that says whether they were held here or would have been sent) and the
bounded detail rows (`deletes`, `renames`, `largest` of `PreviewItem`, capped by
`DETAIL_CAP`/`LARGEST_CAP`). `record_*` are the only writers, `reset` clears the
comparison and `has_work`/`action_count`/`transfer_size` are the derived values
the dialog and `_show_preview_summary` share.

### TransferStatus (`hsync_desktop/file_panel/models.py::TransferStatus`)

Enum of row states: `LOCAL`, `SYNCED`, `TO_DOWNLOAD`/`TO_UPLOAD`/`TO_DELETE`/
`TO_RENAME`, `DOWNLOADING`/`UPLOADING`, `DELETED`, `COMPLETED`, `ERROR`, plus
`QUEUED`/`TRANSFERRING`. Render maps: `STATUS_COLORS` (`hsync_desktop/file_panel/models.py::STATUS_COLORS`),
`_NO_PROGRESS_STATUSES` (`hsync_desktop/file_panel/models.py::_NO_PROGRESS_STATUSES`).

`EXCLUDED` (`hsync_desktop/file_panel/models.py::TransferStatus.EXCLUDED`) is **not
a transfer state**: it marks a row the ignore rules skip, which exists only while
`ui/show_excluded_items` is on. Those rows live in
`hsync_desktop/file_panel/transfer_table.py::FileTransferTable._excluded` (never in
`_transfers`), are non-selectable (`FileTransferModel.flags`), carry their
`ExclusionReason` in `FileTransfer.exclusion`
(`hsync_desktop/file_panel/models.py::FileTransfer.exclusion`) and are kept out of
every aggregate, so they cannot influence a size, count, verdict or action.

### ExcludedEntry / ExclusionGroup / ExclusionsReport (`hsync_desktop/file_panel/exclusions.py`)

The exclusion report, as one walk produces it. `ExcludedEntry` is one skipped
path (`path` bucket-relative POSIX, a directory ending with `/`, `is_dir`,
`size`/`mtime` — 0 for a directory, whose subtree is never walked — and the
`hsync_common.ignore.ExclusionReason`). `ExclusionGroup` collects the entries one
rule removed (`count` derived from its entries, plus `file_bytes`), and
`ExclusionsReport` holds the groups in report order (user rules first, then
built-in patterns, then engine-owned names), with `entry_count`/`file_bytes`
totals, `is_empty` and the `cancelled` flag of a walk stopped early.

### TransferStats (`hsync_desktop/engine/process.py::TransferStats`)

Per-session counters accumulated by the engine; `reset` (`hsync_desktop/engine/process.py::TransferStats.reset`)
clears them and the path sets. `files_sent` / `files_received` are the size of
`sent_paths` / `received_paths`, the distinct bucket-relative paths moved this
session (a repeated transfer stays one; `record_content` adds a path,
`follow_rename` moves identity on a rename — including `src/` descendants for a
directory — and a rename of an untracked path is a no-op). `bytes_sent` /
`bytes_received` sum every content transfer, repeats included. Keys come from
`hsync_desktop/engine/process.py::HsyncEngine._relative_key` against `HsyncEngine.local_root`.

### LaunchSnapshot / ManualCommand (`hsync_desktop/engine/`)

`LaunchSnapshot` (`hsync_desktop/engine/launch_snapshot.py::LaunchSnapshot`) is
the display record of a run the engine actually started: `program`, `args`
(final argv, transport `-fd` options included — the `visible_args` property
returns it without them, and that is what the rendering uses), `env` (only
`HSYNC_*`, sorted, secret names replaced by `REDACTED`) and `started_at`.
`capture` filters and redacts; `command_line`, `environment_block`, `to_text` and
`one_line` render it.

`ManualCommand` (`hsync_desktop/engine/manual_command.py::ManualCommand`) is the
portable counterpart built from current settings: `command_line` (no pipe-fd
options, `--env-file hsync.env`), `env_file` (dotenv text with a `YOUR_*`
credential placeholder from `hsync_desktop/engine/secret_env.py::SECRET_PLACEHOLDERS`),
`keyless` and `secret_var`. Both are transient view models; neither is persisted,
and neither ever holds a real credential value.

## Persisted configuration

Not a model — `QSettings` keyed by `config.py` `DEFAULT_*` constants. Secrets are
held by the OS credential store and referenced from `QSettings`
(`crypto.py::load_secret` / `::store_secret`, `keyring::` marker), with the
`_ENC_PREFIX` Fernet fallback for a host without a store. See
[settings.md](modules/settings.md) for keys, storage and the
config→CLI-args mapping.

## Setup wizard models

| Type | Location | Role |
| ---- | -------- | ---- |
| `WizardMode` | `hsync_desktop/wizard/model.py::WizardMode` | StrEnum of the four use cases |
| `WizardProfile` | `hsync_desktop/wizard/model.py::WizardProfile` | derived defaults per mode |
| `WizardDraft` | `hsync_desktop/wizard/model.py::WizardDraft` | editable wizard state (secrets in clear in memory, OS credential store at rest) |
| `Issue` | `hsync_desktop/wizard/validation.py::Issue` | `(level, code, field)` validation issue |
| `ProbeOutcome` | `hsync_desktop/engine/async_probe.py::ProbeOutcome` | async probe result (wizard, Settings probes, trust pre-flight) |
| `ServerProbeResult` | `hsync_desktop/engine/probes.py::ServerProbeResult` | HTTP probe result (status/latency/auth) |
| `_TrustCheck` | `hsync_desktop/main_window/trust.py::_TrustCheck` | one unpinned `host:port` the trust pre-flight must authenticate |
| `FolderCheck` | `hsync_desktop/settings/validators.py::FolderCheck` | sync-folder validation outcome |
| `ApplyResult` | `hsync_desktop/wizard/apply.py::ApplyResult` | trust-pin result (`""`/`no_binary`/`failed`) |

The draft is persisted under `wizard/*`; see [wizard.md](modules/wizard.md).


## Temporary-sharing models

- `hsync_desktop/temporary_share/model.py::TemporarySharePlan`: role
  (`host`/`joiner`), creator direction, generated session key (non-empty,
  repr-hidden), optional 5-digit verification code (digit-free labels), optional
  invite coordinates, a creator-owned `auto_end_after_sync` option, `endpoints`
  (rendezvous servers carried by the invite; empty = mDNS-only) and
  `required_bytes`: the host's best-effort byte estimate
  (`session.py::measure_share_bytes`), carried by the invite as `bytes` so a
  joiner can pre-check free space. It is advisory and `None` when unmeasured.
- `hsync_desktop/temporary_share/model.py::TemporaryShareSession`: session id,
  plan, generated bucket/share name, engine root, state directory, marker path,
  creator CID/fingerprint, `folder_owned`, `owned_root`, `display_label` and
  `folder_created` (the app created the receive/exchange folder, so cleanup may
  remove it while it is still empty); `engine_direction` maps a joiner to the
  complementary direction.
- Recovery marker v3 (`temporary-shares/<session_id>.json`, 0600): version,
  session id, bucket, engine root, owned snapshot, state, created_at, display
  label, selection mode, role/direction, creator coordinates, launch phase,
  `folder_created`, `endpoints` (the discovery-server reach, so Continue keeps a
  cross-network session cross-network), folder/owned/state identities. It never
  contains the session key or invite.
