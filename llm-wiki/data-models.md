# HSYNC Desktop — Data models & state

The desktop holds only **view-state**: no wire/sync models. Protocol types are
imported from `hsync-common`; the rest are local UI dataclasses/enums.

## Reused from hsync-common (parsed, not redefined)

- `hsync-common/hsync_common/protocol/events.py` — `UiEventName`, `UiEventDict`, `parse_event_line`; consumed by `hsync_desktop/engine/process.py::HsyncEngine._handle_event`.
- `hsync-common/hsync_common/protocol/capabilities.py` — `CapabilitiesDoc`, `parse_capabilities`; consumed by `hsync_desktop/engine/cli.py::get_binary_capabilities` and the UI gating.
- `hsync-common/hsync_common/protocol/cli_report.py` — the JSON reports of `hsync state/trash …`, so a renamed client field fails a parity test instead of drifting.

Payload shapes are SSOT in [common data-models](../../hsync-common/llm-wiki/data-models.md); the desktop must not assume fields beyond that schema.

## File panel (`hsync_desktop/file_panel/`)

- `models.py::FileTransfer` — one table row. `slots=True` (one row per scanned file). Rows carry bucket-relative POSIX paths on every host. `last_synced_at` is the engine's own record (`file_status.synced_at`) and is never dated by this process (ADR-0060). `holders`/`devices` `-1` = unknown.
- `models.py::TransferStatus` — row states. `EXCLUDED` is **not a transfer state**: those rows live only in `FileTransferTable._excluded` (never `_transfers`), are non-selectable and are kept out of every aggregate, so they cannot influence a size, count, verdict or action.
- `models.py::RateMeter` / `FolderRateMeter` / `FolderWork` — windowed rate and folder progress. A meter re-anchors on a backwards sample or a long gap (pause/resume, resumed upload) so a resumed transfer never shows a burst nor folds idle time in; the meter is allocated lazily on first progress. Folder weights: see [ui.md](modules/ui.md).
- `import_ops.py::ImportPhase` / `CopyProgress` / `ImportItem` — drag-and-drop import state. Totals are `None` while unknown, which keeps the bar indeterminate rather than showing a percentage that cannot be kept.
- `exclusions.py::ExclusionsReport` (+ `ExclusionGroup`, `ExcludedEntry`) — one walk's report of ignored paths, grouped by the `hsync-common/hsync_common/ignore.py::ExclusionReason` that removed them.
- `hsync_desktop/preview_summary_dialog.py::PreviewStats` — the plan one comparison produced; `record_*` are the only writers, `reset` clears per comparison; bounded detail rows (`DETAIL_CAP`).

## Engine (`hsync_desktop/engine/`)

- `process.py::TransferStats` — per-session counters. `files_sent`/`files_received` count *distinct* bucket-relative paths (a repeat stays one; `follow_rename` moves identity so a rename is not counted twice); byte counters sum every transfer, repeats included. Keys come from `HsyncEngine._relative_key`.
- `launch_snapshot.py::LaunchSnapshot` — display record of the run actually started (redacted); `manual_command.py::ManualCommand` — portable template from current settings. Both are transient and never hold a real credential. See [engine.md](modules/engine.md).
- `async_probe.py::ProbeOutcome`, `probes.py::ServerProbeResult` — probe results.
- `hsync_desktop/main_window/trust.py::_TrustCheck`, `hsync_desktop/settings/validators.py::FolderCheck` — trust pre-flight item, folder validation outcome.

## Persisted configuration

Not a model: `QSettings` keyed by `hsync_desktop/config.py` `DEFAULT_*` constants; secrets are referenced from `QSettings` and held in the OS credential store. See [settings.md](modules/settings.md).

## Setup wizard

`hsync_desktop/wizard/model.py::WizardMode`, `WizardProfile`, `WizardDraft` (secrets in clear in memory only; persisted under `wizard/*`), `hsync_desktop/wizard/validation.py::Issue`, `hsync_desktop/wizard/apply.py::ApplyResult`. See [wizard.md](modules/wizard.md).

## Temporary sharing

`hsync_desktop/temporary_share/model.py::TemporarySharePlan` (creator-side intent: role, direction, generated session key — non-empty and repr-hidden, optional invite coordinates, `endpoints`, advisory `required_bytes`) and `TemporaryShareSession` (runtime identity and ownership flags). The recovery marker (`temporary-shares/<session_id>.json`, 0600, version 3) records ownership and reach but **never the session key or invite**. See [temporary-share.md](modules/temporary-share.md).
