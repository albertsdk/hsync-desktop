# HSYNC Desktop — Engine (subprocess bridge)

The `engine/` package is the only code that talks to the `hsync` binary:
`engine/cli.py` holds the synchronous helpers (binary rendezvous, version /
capabilities probe + cache, trust-store subcommands) and `engine/process.py`
owns the `QProcess`, the secret/event transport and the event→signal translation.
`engine/__init__.py` re-exports the former `engine.py` surface.

## Launch profiles (temporary sharing)

`HsyncEngine.start` (`hsync_desktop/engine/process.py::HsyncEngine.start`) accepts
an optional `EngineLaunchProfile` (`hsync_desktop/engine/launch.py::EngineLaunchProfile`).
With a profile it does not read `QSettings`: it removes every inherited
`HSYNC_*` variable, inserts the profile's environment, and sends the passphrase
through the pipe-fd transport (`--p2p-passphrase-fd`) or
`HSYNC_P2P_PASSPHRASE` on Windows. A `None` passphrase (a profile without a
secret) adds no keyless approval flag. `temporary_host_ready` is
bridged as `HsyncEngine.temporary_host_ready(cid, fingerprint)`.

## Command diagnostics (`Help → Engine command…`)

`HsyncEngine.start` captures `last_launch` after the final argv and child
environment are fixed and emits `command_prepared` with one redacted line, so
the Help view can show what actually ran instead of a reconstruction.

| Symbol | Location | Role |
| ------ | -------- | ---- |
| `LaunchSnapshot` | `hsync_desktop/engine/launch_snapshot.py::LaunchSnapshot` | `args` is the exact argv handed to `QProcess.start`; `visible_args` drops the app's transport options (`hsync_desktop/engine/transport.py::FD_VALUE_OPTIONS`) and is what every rendering uses; `env` holds the `HSYNC_*` environment of the run with secret names (`hsync_desktop/engine/secret_env.py::SECRET_ENV_NAMES`) replaced by `****`; `to_text` renders the command + environment, `one_line` escapes CR/LF for the log record |
| `transport.py` | `hsync_desktop/engine/transport.py` | registry of the descriptor options the desktop opens (`API_KEY_FD_OPTION`, `P2P_KEY_FD_OPTION`, `P2P_PASSPHRASE_FD_OPTION`, `EVENTS_JSON_FD_OPTION`) and their union `FD_VALUE_OPTIONS`; shared by the argv builder and the snapshot rendering so a new transport option cannot leak into the shown command |
| `SECRET_ENV_NAMES` / `SECRET_PLACEHOLDERS` | `hsync_desktop/engine/secret_env.py` | single registry of credential env names and their `YOUR_*` placeholders, shared by the transport, the snapshot redaction and the portable template |
| `last_launch` | `hsync_desktop/engine/process.py::HsyncEngine.last_launch` | snapshot of the last start, captured before the spawn so a failed launch is inspectable |
| `command_prepared` | `hsync_desktop/engine/process.py::HsyncEngine.command_prepared` | emits `LaunchSnapshot.one_line`; the window logs it at DEBUG as `[ENGINE COMMAND]` (`hsync_desktop/main_window/ui.py::UiBuildMixin._on_engine_command_prepared`) |
| `ManualCommand` | `hsync_desktop/engine/manual_command.py::ManualCommand` | portable template: command line, dotenv file text, keyless flag, placeholder variable |
| `build_manual_command` | `hsync_desktop/engine/manual_command.py::build_manual_command` | derives the template from `build_hsync_args` output + `apply_settings_env`; never carries `--events-json-fd`/`--*-fd`. The credential is resolved with the engine's own `load_secret` + `p2p_secret_mode` (so a legacy short raw key travels as a passphrase and an unreadable entry is keyless), used only to pick the variable and never rendered; an empty secret adds `--allow-unauthenticated-p2p` |
| `EngineCommandDialog` | `hsync_desktop/engine_command_dialog.py::EngineCommandDialog` | two read-only tabs (**Last run**, **Run it elsewhere**) with per-block Copy |
| `copy_with_feedback` | `hsync_desktop/widgets/clipboard.py::copy_with_feedback` | shared clipboard + "Copied" feedback used by the group-key and engine-command dialogs |

Rule: the actual tab renders the recorded argv without the app's transport
options (their values are descriptors of the desktop's own process, meaningless
elsewhere) and with secrets redacted; `args` keeps the exact argv for
diagnostics. The portable tab is a runnable template that uses the client's
`--env-file` and ALL-CAPS placeholders, so it never exposes a credential and
never pretends the internal transport is available elsewhere. Command lines use
`hsync_desktop/shell_command.py::quote_command`: POSIX `shlex.join`, Windows
PowerShell single-quote syntax (with `&` for a quoted program), never
`list2cmdline`, which is not shell-safe.

## Async probe runner (`engine/async_probe.py`)

| Symbol | Location | Role |
| ------ | -------- | ---- |
| `_ThreadedRunner` | `hsync_desktop/engine/async_probe.py::_ThreadedRunner` | the one-at-a-time lifecycle both runners share: generation counter (an abandoned job's result is never delivered), the `_PENDING` reference that keeps a cancelled thread alive, and `cancel` |
| `_JobWorker` | `hsync_desktop/engine/async_probe.py::_JobWorker` | the `QThread`-moved worker; a failed job yields the runner's `on_error` value |
| `AsyncProbe` | `hsync_desktop/engine/async_probe.py::AsyncProbe` | `_ThreadedRunner` whose failure value is `ProbeOutcome(False, reason="error")`: one blocking probe, a new `start` supersedes, `cancel` drops the result |
| `AsyncCall` | `hsync_desktop/engine/async_probe.py::AsyncCall` | `_ThreadedRunner` whose failure value is `None`: one arbitrary off-thread call (e.g. the trash count subprocess) |
| `ProbeOutcome` | `hsync_desktop/engine/async_probe.py::ProbeOutcome` | probe result (`ok`, `status`, `fingerprint`, `reason`) |
| `_PENDING` | `hsync_desktop/engine/async_probe.py::_PENDING` | registry keeping a cancelled probe's thread and worker alive until the blocking call returns |

Every blocking probe — the `engine/probes.py` HTTP calls and the
`engine/cli.py` fingerprint subprocesses — runs through `AsyncProbe`: on the UI
thread it freezes the window for the whole timeout (the desktop environment then
reports the app as unresponsive). Consumers: `settings/dialog.py` (both Test
Connection actions), `trusted_keys.py` (Read from server), `main_window/trust.py`
(start pre-flight), the wizard connection page and the temporary-share reach
step. `hsync_desktop/engine/probes.py::rendezvous_probe_outcome` is the one
rendezvous-list probe (one fingerprint line per server, ok when at least one
answered) shared by the Settings test and the reach step; each caller injects
`fetch_rendezvous_fingerprint`.

## Binary rendezvous & compatibility

| Symbol | Location | Role |
| ------ | -------- | ---- |
| `find_hsync_binary` | `hsync_desktop/engine/cli.py::find_hsync_binary` | locate bundled or sibling executable |
| `_parse_version` | `hsync_desktop/engine/cli.py::_parse_version` | extract `X.Y.Z` from `--version` output (shared by sync + async paths) |
| `get_binary_version` | `hsync_desktop/engine/cli.py::get_binary_version` | run `--version`, parse (pure, uncached) |
| `get_binary_capabilities` | `hsync_desktop/engine/cli.py::get_binary_capabilities` | run `--capabilities-json` → `parse_capabilities` (common SSOT); includes `delta` capability for rsync-style block sync |
| `is_binary_version_compatible` | `hsync_desktop/engine/cli.py::is_binary_version_compatible` | pure major-version comparison |
| `get_binary_version_cached` | `hsync_desktop/engine/cli.py::get_binary_version_cached` | `get_binary_version` + QSettings cache keyed by `(path, size, mtime_ns)` |
| `get_binary_capabilities_cached` | `hsync_desktop/engine/cli.py::get_binary_capabilities_cached` | `get_binary_capabilities` + QSettings cache (only parsed docs are stored) |
| `BinaryVersionProbe` | `hsync_desktop/engine/cli.py::BinaryVersionProbe` | async `QProcess` resolver for `--version` (cache hit emits synchronously; hung binary killed after 5 s) |
| `_probe_settings` | `hsync_desktop/engine/cli.py::_probe_settings` | QSettings accessor (patchable in tests) |
| `platform_tag` | `hsync-common/hsync_common/runtime.py::platform_tag` | OS/arch tag for the sibling `dist/` binary lookup |

The version/capabilities probes are cached in `QSettings(SETTINGS_ORG,
SETTINGS_APP)` under `binary/version_cache` / `binary/capabilities_cache`. An
entry is fresh only while the on-disk binary's `(size, mtime_ns)` match the
values captured at probe time, so a replaced bundled binary invalidates the
cache. `main.py` resolves the version via `BinaryVersionProbe` (non-blocking);
the settings dialog uses the synchronous cached `get_binary_capabilities_cached`
to gate controls at first paint.

## HsyncEngine lifecycle

| Symbol | Location | Role |
| ------ | -------- | ---- |
| `HsyncEngine` | `hsync_desktop/engine/process.py::HsyncEngine` | `QObject` wrapper around the process |
| `start` | `hsync_desktop/engine/process.py::HsyncEngine.start` | build the secret/event transport (pipe FDs, or env + stderr on Windows), launch `QProcess`, attach the events reader |
| `request_stop` | `hsync_desktop/engine/process.py::HsyncEngine.request_stop` | user-facing, **non-blocking** stop: `SIGTERM` to the **whole process tree** at once, `kill()` after the grace, `stop_timeout` if the child still never reports `finished`. The GUI never freezes on it |
| `stop_and_wait` | `hsync_desktop/engine/process.py::HsyncEngine.stop_and_wait` | blocking stop for the callers that need the child gone first (quit, restart after an auth error, setup wizard): `SIGTERM` to the tree, `kill()` to the tree after 5 s, bounded wait |
| `sync` / `preview` | `hsync_desktop/engine/process.py::HsyncEngine.sync` / `hsync_desktop/engine/process.py::HsyncEngine.preview` | trigger a cycle / dry-run via stdin command |
| `set_bandwidth` | `hsync_desktop/engine/process.py::HsyncEngine.set_bandwidth` | live runtime bandwidth command |
| `allow_empty_folder_deletion` | `hsync_desktop/engine/process.py::HsyncEngine.allow_empty_folder_deletion` | one-shot confirmation of a removal the emptied-folder guard stopped (stdin `ALLOW_EMPTY_FOLDER_DELETION`, ADR-0015); sent from the problems-badge action in `hsync_desktop/main_window/ui.py::UiBuildMixin._confirm_empty_folder_deletion` |
| `_send_command` | `hsync_desktop/engine/process.py::HsyncEngine._send_command` | write a JSON command to the process stdin |
| `_kill_process_tree` | `hsync_desktop/engine/process.py::HsyncEngine._kill_process_tree` | `SIGKILL` the QProcess child and every descendant (falls back to `QProcess.kill()` without a pid); used by the grace and safety timers and by `stop_and_wait` |
| `_on_stdout` | `hsync_desktop/engine/process.py::HsyncEngine._on_stdout` | forward raw log lines (`log_received`) and harvest the run's last `ERROR`/`CRITICAL` messages with the shared grammar (`hsync_common.logger.LOG_LINE_RE`) into `_recent_errors` |
| `_on_finished` / `_on_error` | `hsync_desktop/engine/process.py::HsyncEngine._on_finished` / `hsync_desktop/engine/process.py::HsyncEngine._on_error` | exit + QProcess error mapping; also clears the stop escalation timers. The `desc` passed to `process_finished` follows **operator intent** first: a run ended by `request_stop`/`stop_and_wait` reports `stopped` even when it exits `0` normally, and only an exit nobody asked for reports `normal`/`crashed` |
| `_set_status` | `hsync_desktop/engine/process.py::HsyncEngine._set_status` | debounced `status_changed` emit |

State accessors: `is_running` (`hsync_desktop/engine/process.py::HsyncEngine.is_running`), `is_master` (`hsync_desktop/engine/process.py::HsyncEngine.is_master`),
`status` (`hsync_desktop/engine/process.py::HsyncEngine.status`), `cid` (`hsync_desktop/engine/process.py::HsyncEngine.cid`), `server_ip` (`hsync_desktop/engine/process.py::HsyncEngine.server_ip`),
`binary_path` get/set (`hsync_desktop/engine/process.py::HsyncEngine.binary_path`).

Stop escalation: `request_stop` (`hsync_desktop/engine/process.py::HsyncEngine.request_stop`) sends
`SIGTERM` and returns immediately, so the window stays responsive; the client unwinds
on `SIGTERM` like `Ctrl+C` (stops its servers, flushes and closes the log sinks), so a
stop normally ends with a normal exit. The signal goes to the **whole process tree**
(`_signal_process_tree`, `hsync_desktop/engine/process.py::_signal_process_tree`), not
just the `QProcess` child: the bundled client is a PyInstaller one-file executable,
whose bootloader is what `QProcess` tracks while the forked payload under it owns the
instance lock, so a stop that touched only the bootloader would leave a live lock
holder and the next Start would be refused with "already syncing". `_read_process_parents`
(`hsync_desktop/engine/process.py::_read_process_parents`) reads the `pid → ppid` table
(`/proc` here, `ps` elsewhere). On Windows no console control event or
`WM_CLOSE` reaches the console-subsystem client, so the graceful step is the
built-in stdin `STOP` command (`hsync-client/hsync_client/cli/stdin.py::STOP_COMMAND`)
sent by `hsync_desktop/engine/process.py::HsyncEngine._send_stop_signal`, and the
grace escalation is `taskkill /T /F`
(`hsync_desktop/engine/process.py::_taskkill_tree`), and
`list_process_descendants`
(`hsync_desktop/engine/process.py::list_process_descendants`) returns the descendants
deepest-first so a leaf shuts down before its parent. `_stop_grace_timer` escalates to
`_kill_process_tree` and `_stop_safety_timer`
(`hsync_desktop/engine/process.py::HsyncEngine._on_stop_safety_elapsed`)
declares the run stopped and emits `stop_timeout`
(`hsync_desktop/engine/process.py::HsyncEngine.stop_timeout`) when the child never reports
`finished` — the only path that ends a run without it, and it repeats the tree kill so
a straggler cannot keep the instance lock. `_on_finished` clears both
timers; `stop_and_wait` is the blocking variant (same escalation, bounded wait).

## Secrets & event channel (never argv)

`start` (`hsync_desktop/engine/process.py::HsyncEngine.start`) delivers secrets and
events without putting their values on the command line. The transport is chosen
per platform by `hsync_desktop/engine/process.py::_IS_WINDOWS`.

**POSIX** — inheritable pipe FDs:

- `write_secret_pipe` (`hsync_desktop/engine/process.py::write_secret_pipe`): write secret, close write end, mark the
  read fd inheritable (`os.set_inheritable`). Python 3.4+ fds are CLOEXEC by
  default; without this the QProcess child would see a closed `--api-key-fd` /
  `--p2p-key-fd`.
- `--api-key-fd` / `--p2p-key-fd`: values from `load_secret` on
  `connection/api_key` and `p2p/key` (OS credential store, Fernet fallback).
- `p2p_secret_option` (`hsync_desktop/engine/process.py::p2p_secret_option`) turns the mode
  resolved by `p2p_secret_mode` (`hsync_desktop/engine/process.py::p2p_secret_mode`) into
  `--p2p-key-fd` or `--p2p-passphrase-fd`. A secret below
  `hsync_common.protocol.rdv_tokens::MIN_GROUP_KEY_CHARS` cannot be a raw group
  key (the client rejects it), so it always travels as a passphrase and the
  client derives the key. That keeps a legacy `p2p/key_mode=raw` install with a
  short secret working instead of aborting at startup.
- `--events-json-fd`: child writes JSON-Lines; the parent watches the read end
  with a `QSocketNotifier` (`_on_events_available`). On start failure all FDs
  are closed.

**Windows** — the pipe FDs cannot cross `QProcess` + the PyInstaller one-file
bootloader (`CreateProcess` copies handles but not the C runtime fd table, so
the child cannot reopen an inherited fd), so:

- Secrets travel through the process environment (`QProcessEnvironment`): the
  GUI value is inserted as `HSYNC_API_KEY` (server mode) or the variable from
  `p2p_secret_env_var` (`hsync_desktop/engine/process.py::p2p_secret_env_var`,
  the env counterpart of `p2p_secret_option`: `HSYNC_P2P_PASSPHRASE` /
  `HSYNC_P2P_KEY`), never on the command line.
- Events travel on the child's stderr: the process runs with
  `QProcess.ProcessChannelMode.SeparateChannels` and `--events-json-fd 2` (fd 2,
  an always-inherited standard handle), read by
  `hsync_desktop/engine/process.py::HsyncEngine._on_events_channel_stderr`; stdout
  stays the diagnostic log feed.

**No console windows (Windows)**: the frozen GUI is `--windowed` (GUI subsystem),
so it has no console — and Qt then gives every console child a *new* console
window. `hsync_desktop/engine/process.py::HsyncEngine._configure_no_console`
installs a `CreateProcess` modifier (`setCreateProcessArgumentsModifier`, a
Windows-only Qt API, probed with `getattr`) adding `CREATE_NO_WINDOW` to the
client spawn; the other spawn sites pass
`**hsync_desktop.subprocess_utils.no_console_kwargs()` (empty off Windows):
`hsync_desktop/engine/cli.py::_run_hsync_capture` (all probes),
`hsync_desktop/engine/process.py::_taskkill_tree`, and the `rundll32` /
`powershell` helpers in `hsync_desktop/file_panel/transfer_table.py`.

## Event → Signal bridge

`_on_events_available` (`hsync_desktop/engine/process.py::HsyncEngine._on_events_available`,
pipe transport) and `_on_events_channel_stderr`
(`hsync_desktop/engine/process.py::HsyncEngine._on_events_channel_stderr`, Windows
transport) both feed `_consume_event_lines`
(`hsync_desktop/engine/process.py::HsyncEngine._consume_event_lines`), which splits
ready lines; `parse_event_line` (common) yields a `UiEventDict`, and `_handle_event`
(`hsync_desktop/engine/process.py::HsyncEngine._handle_event`) maps each
`UiEventName` to a typed Qt `Signal`. A record with a different
`EVENTS_SCHEMA_VERSION` is reported once through `error_occurred`
(`HsyncEngine._report_schema_mismatch`) instead of being silently dropped. A
non-event stderr line is forwarded to the
log feed and to `_capture_output_line`
(`hsync_desktop/engine/process.py::HsyncEngine._capture_output_line`, shared with
`_on_stdout`) so level-bearing and pre-ready lines still reach the fatal-error
detail and the startup tail:

| `UiEventName` | Signal |
| ------------- | ------ |
| `status` / `peers` / `role` | `status_changed` / `peers_changed(connected, total)` / `master_changed` |
| `activity` | `activity_changed(state)` — the data-movement phase (`syncing`/`idle`), never the link state |
| `bucket` / `group` / `session` / `server` | `bucket_detected` / `group_detected` / … / `server` ip |
| `rendezvous` | `rendezvous_changed(plan, rendezvous)` — the active plan (mdns/rendezvous) at startup |
| `transfer` / `rename` / `dir_created` | `file_transferred(direction, file, size)` / `file_renamed(old, new)` / `directory_created(path)` — every path is bucket-relative via `HsyncEngine._relative_key`, so it lands on the same key as the `dir_status`/`file_status` verdicts |
| `dir_status` | `directory_status(path, state)` — an empty directory’s own verdict; its `.hsynckeep` sentinel never becomes a file row |
| `progress` | `file_progress(file, transferred, total, op)` — `op` gives the direction of a file that has no local row yet; `file` is bucket-relative (same `_relative_key`)
| `sync_complete` / `transfer_failed` / `transfer_deferred` / `sync_paused` | `sync_completed(dict)` (the cycle counters) / `transfer_failed` / `transfer_deferred(op, file, attempts, retry_in)` / `sync_paused` |
| `security_rejected` | `security_rejected(op, path, message)` — unsafe remote path refused by the inbound guards |
| `error` / `auth_error` / `auth_required` / `path_not_found` | `error_occurred` / `auth_error_occurred` / `auth_required_occurred` / `path_not_found` |
| `warning` | `warning_occurred(message, source, transient, details)` — a non-fatal condition the run continues through (degraded watcher, unreachable rendezvous, low disk space, a vanished shared folder); `source` is the client's `WarningSource`, `transient` is the event's explicit flag (a condition that heals itself gets an auto-hiding toast instead of a persistent banner), and `details` carries `reason` (a `WarningReason`) plus the facts the localized sentence interpolates (`needed`/`limit`, `path`, `count`, `port`, `url`, `fingerprint`, `peer_cid`). `message` is the client's English diagnostic: it is logged, never shown |
| `ready` | *(no signal)* — ends the startup phase; see the startup-failure note below |
| `master_conflict` / `no_master` / `no_peers` | `master_conflict` / `no_master_warning` / `no_peers_warning` |
| `comparison_end` | the `status_pass_ended`/`preview_ended` payload (`outcome`, `published`, `expected`, `missing_cids`, `authority_instance`, `group_generation`) — the desktop reads `awaiting_inventory` counts and the serving stint from it |
| `duplicate_identity` | `duplicate_identity(peer_cid, peer_address)` |
| `pairing_needed` / `fingerprint_changed` | `pairing_needed(scope, peer_cid, peer_address, fingerprint)` / `fingerprint_changed(scope, peer_cid, peer_address, fingerprint)` |
| `comparison_start` / `comparison_end` | `preview_started` / `preview_ended` — the comparison this window requested |
| `comparison_start` / `comparison_end` | `status_pass_started` / `status_pass_ended` — the classification pass of a serving device |
| `sync_plan_start` / `sync_plan_end` | `sync_plan_started(plan_id)` / `sync_plan_ended(plan_id)` — the transfer queue of an applied cycle (periodic resync, reconnect catch-up, one-shot); a third bracket pair that is not a comparison and never confirms a sync (ADR-0061) |
| `device_status` | `device_status(cid, pending_here, pending_there, held, comparison_id)` — one row per live device inside a serving pass, tagged with its producing comparison |
| `preview_skipped` / `preview_warning` | `preview_skipped(reason, count, size, comparison_id)` — deletions the policy dropped — / `preview_warning(reason, deletes, local, side, comparison_id)` — a plan the mass-deletion guard will pause |
| `file_status` / `rename_status` | `file_status(status, filepath, size, holders, devices, synced_at, comparison_id, plan_id)` / `file_rename_status(old, new, size, comparison_id, plan_id)` — `synced_at` is the engine's record of when this device last agreed on the path (epoch s, 0 = none); the row is dated with it, never with this process's clock (ADR-0060). The scope ids let the window attribute or discard the row. |

Mappings live in `_handle_event` (`hsync_desktop/engine/process.py::HsyncEngine._handle_event`). Full signal list: `HsyncEngine`
Signal declarations (`hsync_desktop/engine/process.py::HsyncEngine`). Event names + payload shape are SSOT in
`hsync_common.protocol.events`
([common data-models](../../../hsync-common/llm-wiki/data-models.md)).

`error_occurred` carries a second `reason` argument so the UI can name the cause:
`""` (generic, from the client's `error` event), `"connection"` (a
`NetworkError` that is not a `ServerError`, tagged by the client's preview/sync),
`"process"` (a `QProcess` read/write/crash error), `"start"` (the engine could
not be launched) and `"startup"` (a fatal startup error the client reported just
before exiting). The fourth argument is the event's `comparison_id` (`""` when
unscoped); `_on_engine_error` discards a scoped error whose comparison no longer
owns the UI instead of surfacing it as the current outcome.

**Startup failures** (`hsync_desktop/engine/process.py::HsyncEngine.startup_failed`): a config
error exits *normally* with a non-zero code, which `process_finished` alone cannot
tell apart from a clean stop. The engine therefore tracks a startup phase —
`_ready` is set by the client's `ready` event (or by any `status` event, the
fallback for older clients) and the captured client output tail (merged
stdout/stderr on POSIX, stdout on Windows) is buffered until
then. If the process exits while still in that phase (and not because of an
operator stop), it emits `startup_failed(exit_code, tail)`. A received
`error(reason="startup")` suppresses that safety net so the failure is reported
exactly once. The window presents a **manual** start with a modal dialog and an
**automatic** start (`_on_auto_start`, OS autostart in the tray) with the
persistent error banner + tray notification
(`hsync_desktop/main_window/events.py::EventsMixin._present_startup_failure`).

**Fatal exits after readiness** (`hsync_desktop/engine/process.py::HsyncEngine.fatal_exit`): the
client can still refuse once the startup phase is over — the per-directory
instance lock is taken just before the run loop, and a trust/connectivity gate or
an unexpected exception can also end the process — always with exit code `1`
(`hsync-common/hsync_common/exit_codes.py::ExitCode.FATAL`; `2..6` are verdicts of a completed
cycle, never a failure).
Since the startup tail is discarded at readiness, `_on_stdout` keeps the run's
last `ERROR`/`CRITICAL` messages (SGR stripped, level parsed from the documented
log format) and `_on_finished` emits `fatal_exit(exit_code, last_error)` for that
code when no `error(reason="startup")` was reported. The window presents it once
(`hsync_desktop/main_window/events.py::EventsMixin._on_fatal_exit` → `_report_engine_stop_failure`)
unless the run was a user stop, a scoped Send/Receive, or the client already
explained itself through `error_occurred`. `no_peers_warning` is emitted when a p2p one-shot aborts because
no peer was discovered.

Both `auth_error` (invalid/missing key) and `auth_required` (a shared key is
required but missing) drive the same credential re-prompt
(`hsync_desktop/main_window/trust.py::TrustMixin._on_auth_error`): the engine is stopped, the p2p-password
or API-key dialog opens (pre-filled with the current value) and a retry follows
on accept; events arriving while the prompt is open are ignored.

`TransferStats` (`hsync_desktop/engine/process.py::TransferStats`) accumulates per-session counters (`hsync_desktop/engine/process.py::TransferStats.reset`).
`files_sent` / `files_received` are the size of the distinct-path sets
(`TransferStats.record_content` adds a path on a completed content upload/download,
`TransferStats.follow_rename` moves identity on a rename so a moved file is not
counted twice — an untracked source is a no-op); `bytes_sent` / `bytes_received`
sum every content transfer, repeats included. The identity key is bucket-relative
via `HsyncEngine._relative_key`, using `HsyncEngine.local_root` fed from the
selected path. The same normalizer runs on **every path-bearing UI signal**
(`file_transferred`, `file_progress`, `transfer_failed`, `transfer_deferred`,
`file_renamed`, `directory_created`) before it is emitted: the client may report an absolute
path whose separator/case differs from `local_root` (the Windows form), and
without this the panel would open a second row keyed by the absolute path — the
consistency pass then reconciled that stray row as a deleted file.

## Trust (known-hosts / known-peers) helpers

The GUI edits the client's three SSH-style trust stores through subprocess helpers
(one `hsync trust …` namespace) so it never touches the store files directly:

| Symbol | Location | Role |
| ------ | -------- | ---- |
| `_run_hsync_success` / `_run_hsync_json` / `_run_hsync_line` | `hsync_desktop/engine/cli.py::_run_hsync_success` / `hsync_desktop/engine/cli.py::_run_hsync_json` / `hsync_desktop/engine/cli.py::_run_hsync_line` | run `<binary> <args>`; return exit-0 flag / parsed JSON / last stdout line (None on any failure) |
| `fetch_rendezvous_fingerprint` / `fetch_server_fingerprint` | `hsync_desktop/engine/cli.py::fetch_rendezvous_fingerprint` / `hsync_desktop/engine/cli.py::fetch_server_fingerprint` | `hsync trust {rendezvous,server} fingerprint` (raw probe) |
| `list_rendezvous_trust` / `add_rendezvous_trust` / `remove_rendezvous_trust` | `hsync_desktop/engine/cli.py::list_rendezvous_trust` / `hsync_desktop/engine/cli.py::add_rendezvous_trust` / `hsync_desktop/engine/cli.py::remove_rendezvous_trust` | `hsync trust rendezvous-server {list --json,add,remove}` |
| `list_server_trust` / `add_server_trust` / `remove_server_trust` | `hsync_desktop/engine/cli.py::list_server_trust` / `hsync_desktop/engine/cli.py::add_server_trust` / `hsync_desktop/engine/cli.py::remove_server_trust` | `hsync trust server {list --json,add,remove}` |
| `list_peer_pins` / `add_peer_pin` / `remove_peer_pin` | `hsync_desktop/engine/cli.py::list_peer_pins` / `hsync_desktop/engine/cli.py::add_peer_pin` / `hsync_desktop/engine/cli.py::remove_peer_pin` | `hsync trust peer {list --json,add,remove}` |
| `supports_peer_trust` | `hsync_desktop/engine/cli.py::supports_peer_trust` | True when the binary advertises the `trust` subcommand; permissive (True) on an unknown `CapabilitiesDoc` |
| `_run_hsync_capture` | `hsync_desktop/engine/cli.py::_run_hsync_capture` | the single `subprocess.run` entry point; returns the `CompletedProcess` (stdout/stderr/exit code) or None when the binary cannot run. The three helpers above are thin wrappers |
| `reset_sync_state` | `hsync_desktop/engine/cli.py::reset_sync_state` | `hsync state reset --folder DIR --quarantine --json` → `ResetStateResult` (`ok`, `found`, `versions`, `tombstones`, `quarantined`, `message`); the payload is parsed by `hsync-common/hsync_common/protocol/cli_report.py::ResetReport.from_payload`, so the desktop never re-declares the client's fields; an unreadable DB is moved aside (`--quarantine`) so `quarantined` carries the new path; a non-zero exit carries the client's own text (e.g. the instance-lock holder). 60 s timeout: the command takes the folder lock and rewrites a SQLite file |

## Trash helpers (`hsync trash …`)

The trash view in `hsync_desktop/trash_dialog.py` consumes the client's JSON
reports through the shared models (`hsync-common/hsync_common/protocol/cli_report.py`),
which the client also serialises, so a renamed field fails the parity tests in
`tests/test_engine_cli.py` instead of drifting.

| Symbol | Location | Role |
| ------ | -------- | ---- |
| `list_trash` | `hsync_desktop/engine/cli.py::list_trash` | `hsync trash list --json` → `TrashListResult.entries`, each row a `hsync-common/hsync_common/protocol/cli_report.py::TrashListRow` (`from_payload`); a row without a path is dropped |
| `trash_add` | `hsync_desktop/engine/cli.py::trash_add` | `hsync trash add PATH… --json` (one subprocess per batch) → `TrashAddResult` from `hsync-common/hsync_common/protocol/cli_report.py::TrashAddReport`, so the caller drops exactly the rows that moved |
| `restore_from_trash` | `hsync_desktop/engine/cli.py::restore_from_trash` | `hsync trash restore PATH` (no `--json`: the UI shows the client's own text) |
| `restore_all_from_trash` | `hsync_desktop/engine/cli.py::restore_all_from_trash` | `hsync trash restore --all|--prefix --json` → `TrashRestoreAllResult` from `hsync-common/hsync_common/protocol/cli_report.py::RestoreAllReport` (counts survive a non-zero exit) |
| `empty_trash` | `hsync_desktop/engine/cli.py::empty_trash` | `hsync trash empty --yes --json` → counts from `hsync-common/hsync_common/protocol/cli_report.py::EmptyReport` |

## Delta transfer compatibility

The desktop GUI is **compatible with delta transfer** (rsync-style block sync).
Delta transfer is transparent by default: when both
the client and server/master support the `delta` capability, large files with small
changes are transferred more efficiently by sending only changed blocks. The
capability is negotiated automatically via `--capabilities-json`. The Advanced tab
adds optional overrides (enable/disable and the per-mode minimum sizes), emitted by
`hsync_desktop/settings/cli_args.py::build_hsync_args` as `--no-delta`, `--delta-min-file-size`
and `--delta-min-file-size-p2p`; defaults keep the engine behaviour. Falls back to
full transfer if delta is not supported or fails.

> Contract rule (ADR 0004): never bypass this bridge by importing client code —
> see [decisions.md](../decisions.md).
