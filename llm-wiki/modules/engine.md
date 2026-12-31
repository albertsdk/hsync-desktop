# HSYNC Desktop — Engine (subprocess bridge)

The `engine/` package is the only code that talks to the `hsync` binary.
`hsync_desktop/engine/cli.py` holds the synchronous helpers (binary discovery,
version/capability probes + cache, trust/state/trash subcommands);
`hsync_desktop/engine/process.py` owns the `QProcess`, the secret/event transport
and the event → signal translation.

## Map

| Component | Entry points | Role |
| --- | --- | --- |
| Process | `hsync_desktop/engine/process.py::HsyncEngine` | start/stop, stdin commands, event → Qt signals, startup/fatal-exit detection |
| Transport registry | `hsync_desktop/engine/transport.py::FD_VALUE_OPTIONS`, `hsync_desktop/engine/secret_env.py::SECRET_ENV_NAMES` | the descriptor options and credential env names the desktop owns; shared by argv building, snapshot redaction and the portable template so a new one cannot leak into a shown command |
| Launch profile | `hsync_desktop/engine/launch.py::EngineLaunchProfile` | start without QSettings (temporary sharing) |
| Diagnostics | `hsync_desktop/engine/launch_snapshot.py::LaunchSnapshot`, `hsync_desktop/engine/manual_command.py::build_manual_command`, `hsync_desktop/engine_command_dialog.py::EngineCommandDialog` | what actually ran / a portable template (Help → Engine command…) |
| Binary + probes | `hsync_desktop/engine/cli.py::find_hsync_binary`, `::get_binary_capabilities_cached`, `::BinaryVersionProbe` | discovery, cached version/capabilities, non-blocking startup version |
| Off-thread probes | `hsync_desktop/engine/async_probe.py::AsyncProbe`, `::AsyncCall` | one blocking call at a time on a daemon thread |
| Trust / state / trash | `hsync_desktop/engine/cli.py::_run_hsync_capture` and its wrappers (`list_server_trust`, `add_peer_pin`, `reset_sync_state`, `list_trash`, …) | `hsync trust|state|trash …` subprocess helpers |
| Device name | `hsync_desktop/engine/device.py::show_device`, `::rename_device` | `hsync device show --json` / `rename`; the client owns the file, the GUI keeps no copy |
| HTTP probes | `hsync_desktop/engine/probes.py::probe_server_bucket_access`, `hsync_desktop/engine/endpoints.py` | server health/bucket probes, endpoint normalization |

## Contract with the client binary

### Capabilities and version
- **Capability-gated**: the UI is gated by `--capabilities-json` parsed through the common `parse_capabilities`; an unknown/unreadable document is permissive for trust (`engine/cli.py::supports_peer_trust`) but unsupported for temporary sharing (affirmative probe, see [temporary-share.md](temporary-share.md)).
- **Cache freshness**: version/capabilities cache entries are valid only while the binary's `(path, size, mtime_ns)` match, so a replaced bundled binary invalidates them. The startup version resolves via `BinaryVersionProbe` (non-blocking, a hung binary is killed); compatibility is a major-version comparison.

### Secrets and the event channel (never argv)
- **POSIX**: secrets and events travel on inheritable pipe FDs (`--api-key-fd`, `--p2p-key-fd`/`--p2p-passphrase-fd`, `--events-json-fd`). The read end must be marked inheritable (`hsync_desktop/engine/process.py::write_secret_pipe`): Python fds are CLOEXEC, and the child would otherwise see a closed fd. All FDs close on start failure.
- **Windows**: FDs cannot cross `QProcess` + the PyInstaller bootloader (`CreateProcess` does not carry the C runtime fd table). Secrets go through the child environment (`HSYNC_API_KEY` or `HSYNC_P2P_PASSPHRASE`, names in `hsync_desktop/engine/secret_env.py`); events go on the child's **stderr** (`--events-json-fd 2`, `SeparateChannels`); stdout stays the log feed.
- **The p2p secret is always a passphrase** (`HsyncEngine._inject_secrets`): it travels as `--p2p-passphrase-fd` / `HSYNC_P2P_PASSPHRASE` and the client derives the group key; the desktop never sends a raw group key, and strips an exported `HSYNC_P2P_KEY` from the child environment.
- **An unreadable secret blocks the start** (`hsync_desktop/crypto.py::secret_unreadable`): a stored reference that does not resolve never becomes a run without it; only an entry that was never stored is keyless (same rule in `hsync_desktop/engine/manual_command.py`).
- **The client never outlives the app**: every launch passes `--exit-on-stdin-eof` (`hsync_desktop/engine/transport.py::EXIT_ON_STDIN_EOF_FLAG`), so the closing of the stdin pipe stops the run (`hsync-client/hsync_client/cli/stdin.py::exit_when_parent_is_gone`). The diagnostic command line omits it.
- **No console windows on Windows**: the frozen GUI has no console, so Qt would open one per child. `HsyncEngine._configure_no_console` adds `CREATE_NO_WINDOW` to the client spawn; every other host spawn uses `hsync_desktop/subprocess_utils.py::no_console_kwargs`.
- **Launch profile**: with an `EngineLaunchProfile` the engine reads no `QSettings`, removes every inherited `HSYNC_*` variable and inserts only the profile env; a profile without a secret adds no keyless-approval flag.

### Stdin commands
Live commands (sync, preview, bandwidth, `ALLOW_EMPTY_FOLDER_DELETION`) are JSON lines written by `HsyncEngine._send_command`. `ALLOW_EMPTY_FOLDER_DELETION` is a one-shot confirmation of a removal the emptied-folder guard stopped (ADR-0015). `hsync-client/hsync_client/cli/stdin.py::STOP_COMMAND` is the graceful stop on Windows.

### Events → signals
`HsyncEngine._on_events_available` (pipe) and `::_on_events_channel_stderr` (Windows) feed `::_consume_event_lines`; `parse_event_line` yields a `UiEventDict` and `HsyncEngine._handle_event` maps each `UiEventName` to a typed `Signal` (full list: the `Signal` declarations on `HsyncEngine`). Rules:

- **Schema mismatch is reported, not dropped**: a record with another `EVENTS_SCHEMA_VERSION` surfaces once through `error_occurred` (`HsyncEngine._report_schema_mismatch`).
- **Paths are normalised to bucket-relative on every path-bearing signal** (`HsyncEngine._relative_key` against `local_root`). The client may report an absolute path in the Windows form; without this the panel opens a second row keyed by the absolute path, which the consistency pass then reconciles as a deleted file.
- **Scoped events**: comparison/plan brackets and status events carry `comparison_id`/`plan_id`; the window attributes or discards by scope (`_on_engine_error` drops a scoped error whose comparison no longer owns the UI). `sync_plan_*` is a third bracket that is not a comparison and never confirms a sync (ADR-0041). `file_status.synced_at` dates a row; the desktop never uses its own clock (ADR-0060).
- **`activity` is data movement, never link state.**
- **`warning` carries a machine reason + facts**; the English `message` is logged, never shown — the UI localises from `reason`. `transient` selects an auto-hiding toast over a persistent banner.
- **`error_occurred(reason)`** distinguishes `""` (client `error`), `connection`, `process`, `start`, `startup`.
- **Auth**: `auth_error` and `auth_required` both stop the engine and reopen the credential prompt (`hsync_desktop/main_window/trust.py::TrustMixin._on_auth_error`); events arriving while the prompt is open are ignored.
- **Output capture**: non-event stderr and stdout lines feed the log and `_capture_output_line` (level parsed with `hsync-common/hsync_common/logger.py::LOG_LINE_RE`), so level-bearing and pre-ready lines still reach the fatal-error detail.

### Exit codes and failure detection
- **Startup failure** (`HsyncEngine.startup_failed`): a config error exits non-zero *normally*, indistinguishable from a clean stop by `process_finished`. So the engine tracks a startup phase: `_ready` is set by the `ready` event (or any `status`); output is buffered until then; exiting while still in that phase and not by operator stop emits `startup_failed(exit_code, tail)`. A received `error(reason="startup")` suppresses it so the failure is reported once. A manual start gets a modal dialog; an automatic one (`_on_auto_start`) a persistent banner + tray notification.
- **Fatal exit after readiness** (`HsyncEngine.fatal_exit`): the instance lock, trust gate or an exception can end the run after `ready`, always with `hsync-common/hsync_common/exit_codes.py::ExitCode.FATAL` (1); codes 2–6 are verdicts of a completed cycle, never failures. `_on_stdout` keeps the last `ERROR`/`CRITICAL` lines and `_on_finished` emits `fatal_exit(exit_code, last_error)`; the window shows it once, unless the run was a user stop, a scoped Send/Receive, or `error_occurred` already explained it.
- **`process_finished` follows operator intent first**: a run ended by `request_stop`/`stop_and_wait` reports `stopped` even on a normal exit; only an unrequested exit reports `normal`/`crashed`.

## Process lifecycle (stop)

- **`request_stop` is non-blocking** (the GUI never freezes): SIGTERM to the **whole process tree**, `kill` after a grace, `stop_timeout` if the child still never reports `finished`. **`stop_and_wait`** is the bounded blocking variant for quit, restart after an auth error and the wizard.
- **Why the whole tree**: the bundled client is a PyInstaller onefile — `QProcess` tracks the bootloader while the forked payload owns the instance lock. Signalling only the bootloader would leave a live lock holder and the next Start would be refused as "already syncing" (`process.py::_signal_process_tree`; descendants are signalled deepest-first, `list_process_descendants`).
- **Windows**: no console event or `WM_CLOSE` reaches the console client, so the graceful step is the stdin `STOP` command, escalated by `taskkill /T /F` (`process.py::_taskkill_tree`).
- **Termination signals and session end** take `MainWindow.shutdown_unattended` (`hsync_desktop/main.py::_install_shutdown_handlers`): the same graceful stop as Quit, with no prompt or message box.
- **Safety timer** (`HsyncEngine._on_stop_safety_elapsed`) is the only path that ends a run without `finished`; it repeats the tree kill so a straggler cannot keep the lock. `_on_finished` clears both timers.

## Off-thread probes

Every blocking probe (HTTP in `engine/probes.py`, fingerprint subprocesses in `engine/cli.py`) runs through `AsyncProbe`/`AsyncCall`: on the UI thread it would freeze the window for the whole timeout and the desktop environment would flag the app as unresponsive.

- One job at a time; a new `start` supersedes and a **generation counter** guarantees an abandoned job's result is never delivered.
- Jobs run on daemon Python threads, never a `QThread`: a job blocked on the network cannot be stopped, and destroying its running `QThread` at quit aborts the process. `async_probe.py::_PENDING` keeps the signal source of each job alive until the blocking call returns.
- `probes.py::rendezvous_probe_outcome` is the single rendezvous-list probe (ok when at least one server answered), shared by the Settings test and the temporary-share reach step.

## Trust, state and trash helpers

The GUI edits the client's trust stores and sync state only through `hsync trust|state|trash …` subprocesses (`engine/cli.py::_run_hsync_capture` is the single `subprocess.run` entry), never the store files. JSON payloads are parsed with the shared `hsync-common/hsync_common/protocol/cli_report.py` models (also serialised by the client), so the desktop never re-declares client fields.

- **Failures return `None`/empty**, never raise; a non-zero exit of `reset_sync_state` carries the client's own text (e.g. the instance-lock holder). It takes the folder lock and rewrites a SQLite file, hence a long timeout; an unreadable DB is moved aside (`--quarantine`).
- `trash_add` runs one subprocess per batch so the caller drops exactly the rows that moved.

## Diagnostics (Help → Engine command…)

- `HsyncEngine.last_launch` is captured after the final argv/env are fixed and **before** the spawn, so a failed launch is inspectable; `command_prepared` emits one redacted line.
- **Actual tab** renders the recorded argv without the app's transport options (their values are descriptors of this process, meaningless elsewhere) and with secrets replaced; `args` keeps the exact argv. **Portable tab** is a runnable template using the client's `--env-file` and ALL-CAPS `YOUR_*` placeholders, so it never exposes a credential nor pretends the internal transport exists elsewhere. The credential is resolved only to pick the variable/mode and is never rendered.
- Command lines use `hsync_desktop/shell_command.py::quote_command` (POSIX `shlex.join`; PowerShell single-quote syntax on Windows) — never `list2cmdline`, which is not shell-safe.

## Cross-repo contracts

- `hsync-client` owns flags, events, stdin commands and exit codes; `hsync-common` owns event/capability schemas and `ExitCode`. A change there is implemented in the owner and consumed here (ADR 0004).
- Delta transfer is negotiated by the binary (`delta` capability); the desktop only emits the Advanced-tab overrides through `hsync_desktop/settings/cli_args.py::build_hsync_args`.

## See also

[architecture.md](../architecture.md), [settings.md](settings.md), [temporary-share.md](temporary-share.md), [decisions.md](../decisions.md)
