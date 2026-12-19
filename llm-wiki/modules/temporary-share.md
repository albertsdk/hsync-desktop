# Temporary sharing (desktop)

A temporary share is an **ephemeral session**, not a saved profile. One creator
(`host`) owns the only eligible coordinator role; participants join with a
versioned invite. The session state is isolated and removed at End, and a
folder the user chose is never deleted by the app; a receive/exchange folder the
app itself created goes away with the session while nothing was received into it.

## Directory model

| Mode | Engine root | Ownership |
| --- | --- | --- |
| Folder in place (sender) | the chosen folder | user-owned; never removed by End |
| Receive/Exchange folder | a new `HSYNC <date time>` inside `session.py::default_downloads_dir` by default, or the folder the user picked (created on request) | user-owned; End removes it only while the app created it and nothing was received into it |
| Selected files (sender only) | `~/HSYNC Sessions/<date time>` | app-owned snapshot with the shared files directly in it; End removes the `<date time>` directory |

Every session also owns `.hsync-desktop-share-<id>` under the user's home (state:
identity, pins, sync DB, locks, trash) and a v3 marker under
`CacheLocation/temporary-shares/<session_id>.json`. The state root is stamped
with an ownership token (`session.py::STATE_OWNER_FILENAME`, 0600) that the
marker records, and cleanup/recovery delete a state root only while that token
still matches: inode numbers are reused, so a directory recreated at the same
path can present the same `(st_dev, st_ino)` as the original. The marker carries
`folder_owned`, `owned_root`, `folder_created`, `display_label`,
`selection_mode`, direction, role, creator coordinates, `endpoints` (the
discovery-server reach the session used, normalized on read through
`engine/endpoints.py::normalize_rendezvous_server_endpoints`; absent or invalid =
mDNS-only) and `launch_phase`; it never contains the session key or invite.

`share_name` is always a generated `hsync_<32 hex>` bucket independent of the
folder basename; the UI never shows it.

## Components

| File | Responsibility |
| --- | --- |
| `hsync_desktop/temporary_share/model.py::TemporarySharePlan` | role, direction, generated session key (non-empty, repr-hidden), optional 5-digit code, selection mode/files, chosen/receive folder, creator coordinates, local, creator-owned `auto_end_after_sync` and advisory `required_bytes` |
| `hsync_desktop/temporary_share/model.py::TemporaryShareSession` | plan, bucket, engine root, state, marker, creator identity, `folder_owned`, `owned_root`, `display_label`, `folder_created`; `engine_direction` maps a joiner |
| `session.py::create_session_in_place` | validate a user folder and create state + marker; no copy |
| `session.py::create_receive_session` | validate/create the user receive folder and state + marker; a folder it had to create is recorded as `folder_created` |
| `session.py::create_file_session` | create `~/HSYNC Sessions/<date time>` (the session folder is also the copy destination), write the marker first, snapshot-copy files (`copy2`, case-insensitive suffix, free-space preflight) and roll back on error |
| `session.py::default_downloads_dir` | the desktop's own Downloads folder: `QStandardPaths::DownloadLocation`, i.e. the XDG user dir on Linux (`~/Scaricati` on an Italian system, not a hardcoded `~/Downloads`), the system folder on macOS/Windows; `~/Downloads` is only the fallback when Qt cannot answer |
| `session.py::suggested_receive_folder` | `<default_downloads_dir()>/HSYNC YYYY-MM-DD HH-MM` with collision suffix; proposes, never creates |
| `session.py::has_user_content` | `True`/`False`/`None` for "anything besides the engine root sentinels" (`.hsyncfolder` + `.hsynckeep`): the single emptiness rule shared by the Exchange/Receive warnings and the cleanup below. Only root-level files are ignored; a nested `.hsynckeep` (a synchronized empty subdirectory) counts as content. A missing folder, symlink or unreadable entry is `None` = keep; a malformed root sentinel counts as content |
| `session.py::remove_created_receive_folder` | the single removal of a `folder_created` receive/exchange folder: only while `has_user_content` is `False`, unlinking valid root sentinels (`.hsyncfolder` via `hsync_common/models/folder.py::is_folder_id`; `.hsynckeep` any regular file) and then `rmdir`; never raises. Called at the end of `cleanup_session` and, through `_remove_created_folder`, by `cleanup_orphan` |
| `session.py::cleanup_session` / `cleanup_orphan` | remove state, marker, the app-owned snapshot and a receive/exchange folder the session created left empty; a folder the user picked is never deleted |
| `session.py::discover_orphans` / `adopt_recovered_session` | v3 recovery; Continue reuses a host folder/state with a fresh invite and a new session key |
| `session.py::sweep_empty_session_folders` / `session.py::start_folder_sweep` | startup housekeeping: removes a real (never a symlink) directory with no entry besides root sentinels under `~/HSYNC Sessions` unless a live marker claims it or the folder sits inside a snapshot root; it also sweeps the localized Downloads folder for exact generated `HSYNC <date time>` names with no live marker and no user content. A folder with a nested empty directory or any other content is kept. `start_folder_sweep` runs it on a short-lived `QThread` so the walk never blocks the UI. A folder claimed by a marker and an empty directory that *is* a snapshot root are kept |
| `invite.py::encode_invite/decode_invite` | canonical `hsync-share:v1:` codec; no path, strict CID/fingerprint/name/direction/password, optional `bytes` (`required_bytes`, bounded non-negative int) and optional `endpoints` (up to `_MAX_ENDPOINTS` `host[:port]` entries re-joined through `hsync_desktop.engine.endpoints::normalize_rendezvous_server_endpoints`, so a hand-edited list is rejected). Absent `endpoints` = mDNS-only |
| `session.py::measure_share_bytes` | host-only lower-bound size (`_sum_tree`/`_sum_selected_files`): symlink-free, sentinel-free, abandoned past `_SIZE_SCAN_BUDGET_S`; computed on every host session and on Continue |
| `session.py::SESSIONS_SENTINEL` | the engine `.hsyncfolder` marker name (alias of `hsync_common.constants::HSYNCFOLDER_FILENAME`); the root cleanup rule ignores both `.hsyncfolder` and `hsync_common.constants::HSYNCKEEP_FILENAME`, while the size scan ignores only `.hsyncfolder` |
| `hsync_desktop/temporary_share/capabilities.py::probe_temporary_capabilities` | affirmative probe, cached per binary path: the document comes from `hsync_desktop/engine/cli.py::get_binary_capabilities` (shared `parse_capabilities`), every `_REQUIRED_P2P_OPTIONS` flag is checked with `supports_cli_option(..., "p2p")` and `events_schema_version` against `_MIN_EVENTS_SCHEMA`; a missing binary or unreadable document is unsupported. `reason` is `missing_binary`, `probe_failed`, `missing_option` (with `missing_options`) or `events_contract`, shown raw by `TemporaryShareMixin._temporary_capability_problem` |
| `args.py::build_temporary_share_args` | `p2p -p <root> --group <bucket>`, direction mapping, no mesh/delta, `--deletion-policy keep` in every mode; when `plan.endpoints` is non-empty it adds `--temporary-rendezvous`, one `--rendezvous-server` per endpoint and `--rendezvous-server-trust` from `args.py::temporary_rendezvous_trust` (an interactive `ask` becomes `auto` because the subprocess has no terminal) |
| `args.py::build_launch_profile` | isolated `HSYNC_STATE_DIR`/locks and the secret; no QSettings |
| `hsync_desktop/temporary_share/dialog.py::FolderSelectionControls` | shared folder/files selector; files only for sending roles; invite/end dialogs remain here |
| `wizard.py::CreateTemporaryShareWizard` / `JoinTemporaryShareWizard` | step-by-step create/join flows with the shared numbered `StepIndicator`, `wizard.subtitle` and direction `RadioCard`s; only a sender shows the folder/files choice row and content hint. Exchange and Receive open on a new `HSYNC <date time>` folder inside `session.py::default_downloads_dir` (the localized system Downloads folder; create and join, via `wizard.py::default_target_folder`) unless the user picks an existing one, which then shows `temporary.select.exchange_existing_warning` for Exchange or `temporary.summary.non_empty` for Receive when it holds files; only a sender starts on the folder in place, and the generated folder is minted once so flipping cards never changes it. Create options are safety code **off** and auto-end **on** by default. A step-2 `inlineWarning` label shows `temporary.select.saved_share_warning` when the selected folder overlaps a persistent root (`persistent_folder_probe`). The join review never shows the safety-code digits (only `temporary.summary.code_on` / `code_off`); pressing Join runs `JoinTemporaryShareWizard._verify_start_code`, which opens `temporary_share/dialog.py::SafetyCodeDialog` with the five `widgets/digit_code.py::DigitCodeInput` boxes, compares with `hmac.compare_digest` and keeps the review open on a mismatch or cancel. The check runs before the stop confirmation. When the invite carries a size, the review shows `temporary.summary.space_needed` via `hsync_common.format.format_bytes`. Neither review prints the free space: the space check belongs to the start gate (`insufficient_space`/`_temporary_start_problem`). A downloading joiner whose destination cannot hold `required_bytes` sees `temporary.join.insufficient_space` on the content step and cannot leave it; `TemporaryShareMixin._temporary_start_problem` re-checks it. The last page runs `preflight_start`/`confirm_start`, so a refusal keeps the review open. A setup-launched create flow keeps Back on page 1 (`back_to_setup`). A folder that overlaps a persistent root is refused by `_temporary_preflight_problem` (`temporary.preflight.path_conflict`); the inline `temporary.select.saved_share_warning` remains the earlier notice, and `_temporary_initial_folder` stops pre-filling such a root. The create flow has a **reach** step (page 4 of 5) with radio cards LAN only (default), a saved server (shown only when `configured_endpoints` is non-empty: every server the saved configurations use, from `hsync_desktop/shares/store.py::ShareStore.rendezvous_endpoints` via `TemporaryShareMixin._configured_rendezvous_endpoints`, picked in the `_reach_saved` combo; the plan carries the one chosen) and a per-session typed list validated on Next with the shared endpoint grammar. A typed list must also answer: `CreateTemporaryShareWizard._on_next` runs the injected `probe_rendezvous` (`TemporaryShareMixin._probe_temporary_rendezvous` → `hsync_desktop/engine/probes.py::rendezvous_probe_outcome`) on an `AsyncProbe`, shows `common.checking` with the step's controls disabled, advances on success and otherwise shows `temporary.reach.endpoints_unreachable`; the last confirmed list (`_reach_verified`) is not probed again, and closing the wizard cancels a running probe. Nothing typed is persisted. The join review shows `temporary.summary.reach_invite` when the invite carries endpoints and `temporary.summary.reach_lan` otherwise; it has no auto-end control (the creator owns auto-end) |
| `banner.py::TemporaryShareBanner` | generic label, direction, path, participants, Invite/Open folder/End |
| `main_window/temporary_share.py::TemporaryShareMixin` | create/join wizards, start, readiness/invite, completion/auto-end, typed end/quit, recovery, UI lock, header identity |

The temporary header never shows the session bucket (`hsync_<id>`):
`TemporaryShareMixin._apply_temporary_identity` keeps the generic folder label,
renders the arrow from `TemporaryShareSession.engine_direction` (the host's chosen
direction, the joiner's mapped local direction) and identifies the group by its
users: `temporary.window.users` (short, e.g. "HSYNC users") plus the reach it
actually uses in the tooltips — `temporary.window.reach_lan` /
`temporary.window.reach_rendezvous` on the share label and
`temporary.window.users_tip` / `temporary.window.users_tip_rendezvous` (with
`{endpoints}`) on the group, filled by `main_window/temporary_share.py::_reach_text`
from `plan.endpoints`. The group glyph is
`icons.py::TEMPORARY_SHARE_ICON` (the session's users on a clock), never the
persistent LAN/server one: `UiBuildMixin._endpoint_icon_name` is its single
source and `_render_connection_badge` derives its base from it, because the badge
rebuilds that pixmap on every state change and would otherwise restore the LAN
glyph. `EventsMixin._on_group_detected` ignores the engine group while a temporary
session is active, and the same badging treats the session as p2p, so later
group/status events cannot replace the label or icon.
`TemporaryShareMixin._apply_temporary_header` hides the persistent menu bar but
leaves the log pane at whatever visibility the user chose before the session;
`_restore_temporary_header` restores the header and never has to re-show the
logs.

The banner's state text is shown only outside `running`. A creator leaves
`starting` on `temporary_host_ready` (`TemporaryShareMixin._on_temporary_host_ready`),
a participant on the first roster that includes another device
(`_on_temporary_peers`). The participant count is the roster's connected devices,
self included; it follows joins and leaves because the creator broadcasts a
roster on every session change. A participant's roster is the creator's
broadcast, so when its link drops (`EventsMixin._mark_group_roster_stale`)
`TemporaryShareMixin._on_temporary_roster_lost` sets the count back to itself;
the creator's count stays roster-driven.

Starting and ending block the event loop (the pin subprocess, the client
launch, the bounded stop wait), so `TemporaryShareMixin._show_temporary_progress`
paints a progress toast (`temporary.toast.starting` / `temporary.toast.ending`)
before that work. The starting toast is shown again after
`_prepare_engine_run`, whose run boundary clears every toast, and
`_hide_temporary_progress` withdraws it when the session leaves `starting` or
the start fails (discard, client exit, block) — never a toast shown since. A
completed End replaces the ending toast with a success toast carrying
`temporary.log.ended` / `temporary.log.auto_ended`.

`InviteDialog` shows the copyable invite text only (the QR code is hidden for
now); **Copy invite** writes the clipboard and briefly renames the button to
`temporary.invite.copied`. `EndShareDialog` shows `temporary.end.summary_*`
without the cached-files/in-flight detail block, and its title is
`temporary.end.title`.

## Engine/profile

`EngineLaunchProfile` starts the client without QSettings: inherited `HSYNC_*`
are removed, only the profile env is inserted, and the generated session key is
sent as `p2p_passphrase` through the pipe-fd transport (Windows env). A joiner is
pinned through the public
`trust peer add` in the isolated state and runs `--p2p-trust strict`; no TOFU.
The creator publishes an invite only after `temporary_host_ready`, which carries
the live CID and serving fingerprint.

## Direction and mutation policy

| Creator choice | Creator engine | Participant engine | Serving policy |
| --- | --- | --- | --- |
| Send only | `upload-only` | `download-only` | downloads + metadata; no mutations |
| Receive only | `download-only` | `upload-only` | new files/dirs, idempotent same bytes, conflict on different bytes; no downloads |
| Exchange | `bidirectional` | `bidirectional` | additions, directory creation and content modifications only |

All modes keep deletions local (`--deletion-policy keep`, no
`--allow-deletions`). The temporary host denies DELETE, rename, permission-only
changes and tombstone merge in every direction (`hsync-client/hsync_client/temporary.py::temporary_operation_allowed`);
receive-only still stages uploads per submission and publishes with
`hsync-client/hsync_client/utils/fs_ops.py::publish_without_replace` (same bytes idempotent, different
bytes `409 conflict_lost`).

`--sync-direction` selects only the transfer direction; the no-destructive
policy and mDNS-only discovery are properties of the temporary session, not of
the direction. Normal P2P keeps rendezvous and mDNS support.

`file_event_handler.py` suppresses local delete/rename/permission propagation in
a temporary session (editor safe-save hidden-temp renames remain content
modifications). Imports are staged on the destination filesystem
(`<root>/.hsync-import-<id>` or the state `imports/`) and published by rename.

## Lifecycle and cleanup

States: `idle` → `starting` → `running`; unexpected exit → `client_exited`
(Start restarts, End finishes); auth/trust → `blocked` (End only);
`ending`/`cleanup_failed` gate deletion. Stop, End and Quit use the same typed
dialog: Cancel or End; **no delete option for user folders**. End removes
temporary state, the marker, an app-owned selected-files snapshot and — only
while it is still empty — a receive/exchange folder the session created, then
restores the previous UI/path.

The create/join wizard confirms the start inside its last page
(`_TemporaryWizard._on_next`): `preflight_start` (`TemporaryShareMixin._temporary_start_problem`)
shows any blocking problem inline, then `confirm_start`
(`TemporaryShareMixin._confirm_stop_running_sync`) asks - only while a sync is
running - whether to stop it (`temporary.create.stop_current`, Yes/No with the
app's own button icons). A refusal keeps the wizard on the review page; with an
idle engine no `temporary.create.stop_current` prompt is shown. Recovery has no
wizard and calls `_confirm_stop_running_sync` directly.

Recovery is offered at launch and never automatic: a kept record blocks
overlapping persistent starts; Delete cleans state, marker, the app-owned
snapshot and a created receive/exchange folder left empty. A host can Continue
with the same folder/state and a new invite.

## Invariants

- One active session per window; Start/Stop/Preview, scoped Send/Receive, trash,
  settings and the share selector are locked; the banner remains the control.
- The app never deletes a folder the user picked, nor a user file; cleanup
  removes verified app-owned roots and a receive/exchange folder the session
  created while it holds nothing.
- No delete/trash/rename/permission action is available in a temporary session;
  Exchange permits additions/content edits only.
- Paths are shown locally with Open folder; the invite carries no path or name
  but it does carry the session key, which is the only credential.
- No session key in argv, logs, marker, `repr` or message boxes; it exists only
  in the plan and the invite.
