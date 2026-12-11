# Temporary sharing (desktop)

A temporary share is an **ephemeral session**, not a saved profile. One creator
(`host`) owns the only eligible coordinator role; any number of participants
join with a versioned invite. The engine runs on an isolated state directory and
a generated folder, and both are removed when the session ends.

## Components

| File | Responsibility |
| --- | --- |
| `hsync_desktop/temporary_share/model.py::TemporarySharePlan` | what the user chose: role, creator direction, generated passphrase (hidden from `repr`), optional safety code and creator coordinates |
| `hsync_desktop/temporary_share/model.py::TemporaryShareSession` | the plan plus the resolved folder, state directory, marker path and creator identity; `engine_direction` maps a joiner to the complementary direction |
| `hsync_desktop/temporary_share/invite.py::encode_invite` | canonical `hsync-share:v1:` text (unpadded URL-safe base64 of key-sorted JSON); creator sessions only; an open share encodes an empty password (the invite still carries the coordinates) |
| `hsync_desktop/temporary_share/invite.py::decode_invite` | strict decoder: bounded length, canonical base64, no duplicate/unknown fields, validated CID, fingerprint, name, direction and passphrase; never echoes the secret |
| `hsync_desktop/temporary_share/session.py::create_session` | exclusive `0700` folder + state directory under the user's home, non-secret `0600` marker in the cache directory |
| `hsync_desktop/temporary_share/session.py::cleanup_session` | fail-closed deletion: symlink, mount, non-direct-child and changed-identity checks; `keep_folder` removes only the state; deletes folder, state, then marker |
| `hsync_desktop/temporary_share/session.py::update_marker_phase` | records `allocated`/`prepared`/`client_started`/`stopped`; recovery only deletes `allocated`/`stopped` records whose existing client lock is free |
| `hsync_desktop/temporary_share/capabilities.py::probe_temporary_capabilities` | affirmative `--capabilities-json` probe: required p2p options + `events_schema_version`; a missing document/binary is unsupported, never permissive |
| `hsync_desktop/temporary_share/session.py::discover_orphans` | recovery scan (read-only) of previous markers; `cleanup_orphan` deletes only roots that pass the identity checks; `adopt_recovered_session` continues a host with a fresh invite (same folder/state, new password for protected shares) |
| `hsync_desktop/temporary_share/args.py::build_temporary_share_args` | engine argv: `--temporary-host` or `--temporary-creator-cid` + `--never-master`/`--p2p-trust strict`, mapped direction, no delta/mesh, deletion policy, keyless opt-in only when permitted writes exist |
| `hsync_desktop/temporary_share/args.py::build_launch_profile` | `HSYNC_STATE_DIR`/`HSYNC_LOCKS_DIR` in the ephemeral state and the session passphrase (or `None` for an open share) |
| `hsync_desktop/temporary_share/dialog.py` | create, summary, invite (QR via the `segno` dependency with a text fallback), join and typed end dialogs |
| `hsync_desktop/temporary_share/banner.py::TemporaryShareBanner` | persistent session banner: direction, participants, remaining time, Invite/End |
| `hsync_desktop/main_window/temporary_share.py::TemporaryShareMixin` | state machine: create/join → start → readiness/invite → completion prompt → typed end/cleanup; recovery offer; ordinary-control lock |

## Engine contract

`hsync_desktop/engine/launch.py::EngineLaunchProfile` carries the isolated
environment and secret for one run. `hsync_desktop/engine/process.py::HsyncEngine.start`
with a profile **does not read QSettings**: it starts from the system environment,
removes every inherited `HSYNC_*` key, inserts only the profile values, and sends
the passphrase through the pipe-fd transport (or `HSYNC_P2P_PASSPHRASE` on
Windows). A `None` passphrase is an open share; the profile path never injects a
keyless approval flag — `args.py` chooses the exact acknowledgement.

A joining participant starts its engine with `--p2p-trust strict`, so the
window pins the invite's CID + fingerprint into the session's isolated state
before spawning it, using the client's public ``trust peer add`` subcommand
(`_pin_temporary_creator`). A failed pin aborts the start; there is no TOFU
fallback.

The creator never publishes an invite before the engine reports
`temporary_host_ready` (`hsync-common/hsync_common/protocol/events.py::UiEventName`,
emitted by `hsync-client/hsync_client/p2p_handler.py::_run_as_master`). The event
carries the live CID and serving certificate fingerprint; the window replaces
the placeholder coordinates with those values and only then encodes the invite.

## Direction and enforcement

| Creator choice | Creator engine | Participant engine | Serving policy |
| --- | --- | --- | --- |
| Send only | `upload-only` | `download-only` | downloads + metadata, no mutations |
| Receive only | `download-only` | `upload-only` | new regular files/folders, idempotent same bytes, conflict on different bytes, no downloads; read-only tombstone metadata is served for the participant's initial pass but never applied |
| Exchange | `bidirectional` | `bidirectional` | the guarded ordinary operations |

The creator's data plane enforces the table (`hsync-client/hsync_client/temporary.py::temporary_operation_allowed`);
the invite configures, it never authorizes. A receive-only host stages each
submission in its own `.part` file with resume disabled and publishes with
`hsync-client/hsync_client/utils/fs_ops.py::publish_without_replace`, so a
concurrent or different version is a `409` conflict, not a replacement.

## Lifecycle

States: `idle` → `starting` → `running`; an unexpected client exit becomes
`client_exited` (Start restarts the same session/identity, End finishes), an
auth/trust failure becomes `blocked` (End only), and `ending`/`cleanup_failed`
correctly gate deletion. Stop routes to the typed end flow; a stop that cannot
prove exit enters `cleanup_failed` and keeps the data/marker. `sync_complete` +
`status_pass_ended` are required evidence for completion: current roster, zero
per-device backlog, non-empty content and a connected remote CID not already
prompted; a new CID re-arms, the same one does not.

Quitting the app while a session is active goes through the same typed end
choice: Keep stops the client and leaves folder/state/marker for recovery,
Delete removes them, and cancelling cancels the quit. No quit path deletes
without a verified client/worker exit.

`hsync-desktop/hsync_desktop/file_panel/workers.py::ImportWorker` stages a
temporary import in `<state>/imports` and publishes by rename (directory replace
keeps a backup until the new tree is in place); receiving roles (engine
`download-only`) forbid drops and mutations. The create flow has a second
summary step and the optional 6-digit code is off by default; an open share
requires an explicit destructive confirmation. The create/join actions are
disabled with a capability reason, and a persistent share rooted at home (or
above it) blocks a temporary share.

## Invariants

- One active session per window; Start/Stop/Preview, scoped Send/Receive, trash
  recovery and settings are locked while it runs (`_apply_temporary_lock`).
- Session folders are never written to `path/local` (`_prepare_engine_run(...,
  persist_path=False)`), so the next launch does not point at a deleted folder.
- Ending stops the engine before deleting anything; the typed dialog defaults to
  **Keep files** and only the explicit **Delete files** removes the folder.
- Cleanup never runs automatically; recovery is offered at launch and only safe
  roots are removed. A host record with a free client lock can be continued
  (new invite, same folder/state); a participant record cannot.
- Windows roots get an owner-only ACL (``icacls``) because the POSIX mode is not
  an ACL; a failure rolls the allocation back.
- No passphrase in argv, logs, the marker, `repr`, or a message box.
- The banner never shows the passphrase; the invite carries it.
