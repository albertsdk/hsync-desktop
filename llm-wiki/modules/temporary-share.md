# Temporary sharing (desktop)

A temporary share is an **ephemeral session**, not a saved profile. One creator
(`host`) owns the only eligible coordinator role; participants join with a
versioned invite. State is isolated and removed at End. A folder the user chose is
never deleted by the app.

## Map

| Component | Entry points | Role |
| --- | --- | --- |
| Plan / session | `hsync_desktop/temporary_share/model.py::TemporarySharePlan`, `::TemporaryShareSession` | intent (role, direction, generated key, reach) and runtime ownership flags; `engine_direction` maps a joiner to the complementary direction |
| Session lifecycle | `hsync_desktop/temporary_share/session.py::create_session_in_place`, `::create_receive_session`, `::create_file_session`, `::cleanup_session`, `::cleanup_orphan`, `::discover_orphans`, `::adopt_recovered_session` | create state + marker, cleanup, v3 recovery |
| Housekeeping | `hsync_desktop/temporary_share/session.py::sweep_empty_session_folders`, `::start_folder_sweep` | startup removal of leftover empty folders, off the UI thread through `hsync_desktop/engine/async_probe.py::AsyncCall` |
| Invite | `hsync_desktop/temporary_share/invite.py::encode_invite`, `::decode_invite` | canonical `hsync-share:v1:` codec |
| Capability probe | `hsync_desktop/temporary_share/capabilities.py::probe_temporary_capabilities` | affirmative, cached per binary |
| Launch | `hsync_desktop/temporary_share/args.py::build_temporary_share_args`, `::build_launch_profile` | argv and isolated `EngineLaunchProfile` |
| Wizards / dialogs | `hsync_desktop/temporary_share/wizard.py::CreateTemporaryShareWizard`, `::JoinTemporaryShareWizard`, `hsync_desktop/temporary_share/dialog.py` | create/join flows, invite/end/safety-code dialogs |
| Banner | `hsync_desktop/temporary_share/banner.py::TemporaryShareBanner` | the session's control surface |
| Window glue | `hsync_desktop/main_window/temporary_share.py::TemporaryShareMixin` | start, readiness, end/quit, recovery, UI lock, header identity |

## Directory & ownership model

- **Folder in place** (sender): the chosen folder, user-owned, never removed.
- **Receive/Exchange**: a new generated `HSYNC <date time>` folder inside the desktop's own Downloads (`session.py::default_downloads_dir`, Qt's localized location — not a hardcoded `~/Downloads`) or a user-picked one. End removes it only while the app *created* it (`folder_created`) and nothing was received into it.
- **Selected files** (sender only): an app-owned snapshot under `~/HSYNC Sessions/<date time>`; End removes it.
- Every session owns a private state root (identity, pins, sync DB, locks, trash) and a 0600 v3 recovery marker under `CacheLocation/temporary-shares/`. The marker never contains the session key or invite.
- `share_name` is a generated bucket independent of the folder name and never shown.

## Invariants & gotchas

### Cleanup safety
- **State root deletion is token-gated**: the root is stamped with an ownership token (`session.py::STATE_OWNER_FILENAME`) recorded in the marker; cleanup deletes a root only while the token matches, because inode numbers are reused and a recreated directory can present the same `(st_dev, st_ino)`.
- **One emptiness rule** (`session.py::has_user_content`): `True`/`False`/`None` ("anything besides the root sentinels"), shared by the warnings and cleanup. Only root-level sentinels are ignored (a nested `.hsynckeep` is a synchronized empty subdirectory = content); missing folder, symlink or unreadable entry = `None` = keep; a malformed root sentinel counts as content.
- **One removal path** for a created folder (`session.py::remove_created_receive_folder`): only while `has_user_content` is `False`, never raises; used by `cleanup_session` and `cleanup_orphan`.
- **Sweep is conservative**: real directories only (never symlinks), no entry besides sentinels, not claimed by a live marker, not inside a snapshot root; Downloads is swept only for exact generated names.
- **File snapshot**: marker written first, free-space preflight, rolled back on error.
- The app never deletes a user-picked folder nor a user file; cleanup removes only verified app-owned roots.

### Invite & reach
- The invite carries **no path or name** but does carry the session key, the only credential. Optional `bytes` (advisory free-space pre-check) and `endpoints` are validated strictly; endpoints re-run through `hsync_desktop/engine/endpoints.py::normalize_rendezvous_server_endpoints`, so a hand-edited list is rejected. Absent endpoints = mDNS-only. The marker stores endpoints too, so Continue keeps a cross-network session cross-network.
- With endpoints, `args.py::build_temporary_share_args` adds `--temporary-rendezvous` and the server flags; an interactive trust `ask` becomes `auto` because the subprocess has no terminal.
- **Typed reach lists are probed before Next** (`rendezvous_probe_outcome` on an `AsyncProbe`); nothing typed is persisted.
- **Safety code**: the join review never shows the digits; Join opens the code dialog and compares with `hmac.compare_digest` *before* the stop confirmation; mismatch or cancel keeps the review open.
- **Start gate**: `TemporaryShareMixin._temporary_start_problem`/`_temporary_preflight_problem` are authoritative (insufficient space for a downloading joiner, overlap with a persistent share root → `temporary.preflight.path_conflict`); wizard inline warnings are only the earlier notice. The last wizard page runs `preflight_start` then `confirm_start`; a refusal keeps the review open. A stop-running-sync prompt appears only while a sync runs; recovery calls `_confirm_stop_running_sync` directly.

### Engine launch
- **App-owned roots on Windows** (`hsync_desktop/temporary_share/session.py::_restrict_windows_acl`): `icacls` drops inheritance and grants the domain-qualified current user (`USERDOMAIN\user`; a bare name can resolve to another authority's account and lock the user out); it runs with `no_console_kwargs` (the windowed build otherwise flashes a console) and its output is decoded from the OEM code page (`_console_text`), so a failure stays an `OSError`. `Path.home()` is `USERPROFILE` there: tests that move the home set both `HOME` and `USERPROFILE`.
- **Isolated profile**: no `QSettings`, inherited `HSYNC_*` removed, session key sent as the p2p passphrase over the pipe-fd transport (env on Windows) — see [engine.md](engine.md).
- **The device name is passed explicitly** (`args.py::build_temporary_share_args`, `--device-name`): the isolated state holds no saved name, so the client would fall back to the host name.
- **Joiner is pinned, not trusted on first use**: `trust peer add` in the isolated state, then `--p2p-trust strict`.
- **The invite is published only after `temporary_host_ready`**, which carries the live CID and serving fingerprint.
- **Capability probe is affirmative**: a missing binary or unreadable document is unsupported; the reason is shown raw.
- `--sync-direction` selects only the transfer direction; the no-destructive policy (`--deletion-policy keep`, mDNS-only unless endpoints) belongs to the temporary session, not the direction.

### UI & lifecycle
- **One active session per window**; Start/Stop/Preview, scoped Send/Receive, trash, the Shares window, the wizard and the share selector are locked (Preferences stays available; starting a session closes Shares); the banner is the control. No delete/trash/rename/permission action exists in a session.
- **States**: `idle` → `starting` → `running`; unexpected exit → `client_exited` (Start restarts, End finishes); auth/trust → `blocked` (End only); `ending`/`cleanup_failed` gate deletion. Stop, End and Quit share one typed dialog (Cancel or End) with **no delete option for user folders**.
- **Header identity is overridden, not derived**: the session bucket is never shown; `_apply_temporary_identity` sets the label from the session, and the group glyph comes from `hsync_desktop/icons.py::TEMPORARY_SHARE_ICON` via the single `UiBuildMixin._endpoint_icon_name` (the connection badge rebuilds its pixmap on every state change and would otherwise restore the LAN glyph). `EventsMixin._on_group_detected` ignores the engine group while a session is active.
- **Banner state**: a creator leaves `starting` on `temporary_host_ready`; a participant on the first roster including another device. The roster is the creator's broadcast, so a participant whose link drops resets its count to itself (`EventsMixin._mark_group_roster_stale`).
- **The snapshot copy and the session removal run on a worker** (`hsync_desktop/widgets/blocking.py::run_in_worker`); the copy is cancellable and `_temporary_copying` refuses a second start meanwhile. An unattended shutdown removes the session synchronously.
- **Start/End block the event loop** (pin subprocess, launch, bounded stop), so a progress toast is painted first; it is re-shown after `_prepare_engine_run` (whose run boundary clears every toast) and withdrawn when the session leaves `starting`.
- **Recovery is offered at launch, never automatic**; a kept record blocks overlapping persistent starts; Continue reuses the host folder/state with a fresh invite and a **new session key**.

## Direction & mutation policy

| Creator choice | Creator engine | Participant engine | Serving policy |
| --- | --- | --- | --- |
| Send only | `upload-only` | `download-only` | downloads + metadata; no mutations |
| Receive only | `download-only` | `upload-only` | new files/dirs, idempotent same bytes, conflict on different bytes; no downloads |
| Exchange | `bidirectional` | `bidirectional` | additions, directory creation, content modifications only |

Deletions stay local in every mode. Enforcement is client-side: the temporary host denies DELETE, rename, permission-only changes and tombstone merge in every direction (`hsync-client/hsync_client/sync/temporary.py::temporary_operation_allowed`); receive-only stages uploads and publishes with `hsync-client/hsync_client/utils/fs_ops.py::publish_without_replace` (same bytes idempotent, different bytes `409 conflict_lost`). The client's file watcher suppresses local delete/rename/permission propagation in a temporary session.

## Cross-repo contracts

`hsync-client` owns the direction enforcement, the `temporary_host_ready` event, `--temporary-rendezvous` and the election filter (only the creator CID is eligible; creator absent ⇒ no master) — see `hsync-common/docs/p2p-protocol.md` before touching election. Flag changes here must match the client; the capability probe's required options live in `capabilities.py::_REQUIRED_P2P_OPTIONS`.

## See also

[engine.md](engine.md), [wizard.md](wizard.md), [ui.md](ui.md), [decisions.md](../decisions.md)
