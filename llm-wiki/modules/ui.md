# HSYNC Desktop — UI (window, panels, presentation)

Qt widgets that render engine state. All UI mutation stays on the main thread,
driven by `HsyncEngine` signals ([engine.md](engine.md)). The temporary-share
surface is in [temporary-share.md](temporary-share.md), the wizard in
[wizard.md](wizard.md), settings and named shares in [settings.md](settings.md).

## Map

`MainWindow` is composed from responsibility mixins that all share `self`
(mypy `attr-defined` is suppressed for them).

| Component | Entry points | Role |
| --- | --- | --- |
| Window shell | `hsync_desktop/main_window/window.py::MainWindow`, `hsync_desktop/main_window/window.py::MainWindow._connect_signals`, `hsync_desktop/main_window/window.py::MainWindow.attach_notifier` | owns engine + tray; binds every engine `Signal` to a slot; holds the single Shares and Preferences windows |
| UI build | `hsync_desktop/main_window/ui.py::UiBuildMixin._load_ui`, `::UiBuildMixin._create_menu_bar`, `::UiBuildMixin._apply_translations`, `::UiBuildMixin._update_menu_state`, `::UiBuildMixin._set_run_controls` | central UI, menus, retranslation, action enablement by run state; Start and Stop share one slot (`::UiBuildMixin._apply_button_styles`) |
| Engine-signal slots | `hsync_desktop/main_window/events.py::EventsMixin` | status/link/sync-state, verdict buffering, problems, notifications |
| Start/stop/compare | `hsync_desktop/main_window/start.py::StartMixin._begin_start`, `::StartMixin._on_preview_changes`, `::StartMixin._on_stop`, `::StartMixin._continue_start_after_disclaimer` | pre-flight gates, dry-run, stop flow |
| Actions | `hsync_desktop/main_window/actions.py::ActionsMixin._show_preview_summary`, `::ActionsMixin._sync_selection`, `::ActionsMixin._prepare_engine_run` | plan confirmation, scoped Send/Receive, update check, file actions |
| Shared state | `hsync_desktop/main_window/_state.py::MainWindowState`, `hsync_desktop/main_window/events.py::EventsMixin._reset_run_state` | annotations of the attributes several mixins touch, and the single owner of the per-run/comparison defaults |
| Trust | `hsync_desktop/main_window/trust.py::TrustMixin._ensure_trust`, `::TrustMixin._trust_prompt` | SSH-style trust dialogs and the start pre-flight |
| Lifecycle | `hsync_desktop/main_window/lifecycle.py::LifecycleMixin` | tray, quit/shutdown, `eventFilter` clicks, notification click |
| Shares | `hsync_desktop/main_window/shares.py::SharesMixin`, `hsync_desktop/shares/dialog.py::SharesDialog` | header selector, switch flow, the modeless Shares window (list + `ShareEditor` of the selected share) |
| Configuration windows | `hsync_desktop/widgets/config_window.py::ConfigurationWindow`, `hsync_desktop/preferences/dialog.py::PreferencesDialog`, `hsync_desktop/main_window/start.py::StartMixin._open_preferences`, `hsync_desktop/main_window/shares.py::SharesMixin._open_shares` | the two modeless, instant-apply windows (below) |
| File panel | `hsync_desktop/file_panel/panel.py::FilePanel`, `hsync_desktop/file_panel/transfer_table.py::FileTransferTable`, `::FileTransferModel`, `hsync_desktop/file_panel/models.py::FileTransfer` | live per-file view (models in [data-models.md](../data-models.md)) |
| Workers | `hsync_desktop/file_panel/workers.py::DirectoryScanWorker`, `::ImportWorker`, `::ExclusionScanWorker` | off-thread scan / drag-drop import / exclusion walk |
| Dialogs | `hsync_desktop/preview_summary_dialog.py::PreviewSummaryDialog`, `hsync_desktop/trash_dialog.py::TrashDialog`, `hsync_desktop/trusted_keys.py::TrustedKeysDialog`, `hsync_desktop/engine_command_dialog.py::EngineCommandDialog`, `hsync_desktop/about_dialog.py::AboutDialog`, `hsync_desktop/splash_screen.py::SplashScreen` | modal/secondary surfaces |
| Problems & warnings | `hsync_desktop/problems.py::ProblemRegistry`, `hsync_desktop/warnings.py::warning_text`, `hsync_desktop/warnings.py::remedy_text` | what still holds (badge) and its localized wording |
| Notifications | `hsync_desktop/notifications.py::NotificationManager`, `hsync_desktop/notification_batch.py::SyncNotificationBatch`, `hsync_desktop/foreground.py::app_in_foreground`, `hsync_desktop/system_tray.py::SystemTray`, `hsync_desktop/portal_notifications.py::PortalNotifier` | OS notifications (portal first on Linux/BSD), coalescing, pause, tray menu |
| Updates | `hsync_desktop/updates.py::should_check`, `hsync_desktop/release_assets.py::package_url` | release check (ADR-0048) |
| Presentation | `hsync_desktop/themes.py`, `hsync_desktop/icons.py`, `hsync_desktop/fonts.py`, `hsync_desktop/i18n.py`, `hsync_desktop/log_style.py`, `hsync_desktop/ansi.py`, `hsync_desktop/widgets/dialogs.py`, `hsync_desktop/widgets/links.py` | themes, icons, fonts, locale, log colours, shared dialog/link builders |

## Invariants & gotchas

### Threading and subprocesses

- **Qt main thread only.** UI changes come from engine signals; every blocking
  call (trust probe, update check, trash list/restore/empty/add, fingerprint read,
  version probe) runs on `hsync_desktop/engine/async_probe.py::AsyncProbe` /
  `::AsyncCall` and its result is rendered back on the UI thread. A probe never
  runs on the UI thread; a progress toast (`common.checking`) covers the wait.
- Dialogs own no store: trust, trash and ignore data go through the `hsync`
  subprocess helpers (`hsync_desktop/engine/cli.py`), never the store files. Each
  path travels as its own argv element, so names with spaces/quotes/non-ASCII need
  no escaping and one code path serves every platform.
- Scan/import workers: teardown parks (never destroys) a still-running thread
  (`FilePanel._join_thread`) and a worker emits `finished` exactly once. Sizes cross
  Qt as `Signal(object)` (Python `int`) so shares above 2 GiB survive marshalling.
- The tray `QMenu` is parented to the main window (or retained by the tray):
  `setContextMenu` does not take ownership, and an unparented menu outliving the
  window aborts PySide6 at shutdown. Language callbacks are weak references
  (`hsync_desktop/i18n.py::register_language_callback`) for the same reason.
- `MainWindow.attach_notifier` is the single wiring point, called from
  `hsync_desktop/main.py::main` once the tray exists: a notifier built in the
  constructor is replaced later and its connections would point at nothing.
- Time-bounded UI state uses one owner: one `_info_timer` for the toast auto-hide
  (a newer message is never hidden by an older timeout); `_on_auto_start` passes
  the origin via `_pending_start_automatic` because `_on_start` defers the run by
  half a second and the flag must be live in the deferred continuation.

### Engine events → UI

- **Producer attribution.** Rows carry `comparison_id` (or `plan_id`), so a verdict
  is attributed to its producer and generation, never inferred from the current
  mode (`EventsMixin._row_belongs_to_active_scope`). Two marker pairs exist and
  share one window (`EventsMixin._begin_comparison` … `::_end_comparison`): the
  `preview` pair this window requested, and the `serving` pass of a device that
  serves the share. Only a preview end may confirm a pending sync
  (`_on_preview_ended`, then `ActionsMixin._show_preview_summary`); a serving pass
  (`_on_status_pass_ended`) renders rows and state and never opens a summary or
  sends `SYNC`. A serving pass starting during a preview is discarded; a preview
  starting during a pass abandons its buffer.
- **A failed/cancelled preview or non-complete pass abandons its rows** without
  `mark_verified`/`stamp_last_check`/`record_cycle_outcome`, and keeps the
  out-of-date notice (`EventsMixin._stale_notice`, rendered by `_render_sync_state`
  on `_sync_state_label`; only `failed` is tinted). A superseded authority
  instance/generation or membership change invalidates the previous rows at once
  (`EventsMixin._pass_from_superseded_stint`); `_mark_files_verified` and
  `SharesMixin._reset_for_share_switch` drop the notice so it never sits over an
  empty list. `no_comparable_devices` makes no notice (the `no_devices` state says it).
- **Verdicts land at the end of a comparison, not per event**
  (`EventsMixin._pending_verdicts` → `_flush_verdicts` from `_end_comparison`; last
  verdict per path wins): a folder keeps its settled state while classification is
  computing and the tree rebuilds once. Plan counters are recorded immediately (they
  feed the summary, not rows); a verdict outside a comparison applies at once; a
  process that dies mid-comparison drops its buffer. The applied-cycle transfer queue
  (`sync_plan_start`…`sync_plan_end`, ADR-0041) is *not* a comparison: rows apply at
  once and never feed the summary counters.
- **Plan dialog open ⇒ no automatic previews** (`_plan_dialog_open` around `exec()`);
  after the modal the plan applies only if `_comparison_seq` is unchanged. The
  client's role-transition barrier (ADR-0062) is the transport-level backstop.
- **The client's English sentence never reaches the user.** `message` of a structured
  warning goes to the log only; the toast, OS notification and badge are built by
  `hsync_desktop/warnings.py::warning_text` / `::remedy_text` from the published
  vocabulary (`hsync-common/hsync_common/protocol/events.py::WarningSource` +
  `::WarningReason`) so no surface mixes languages. The remedy names only the action,
  never restates the condition; causes needing no action have none. An unknown
  `(source, reason)` pair falls back to the client's sentence
  (`tests/test_warning_catalogue.py` keeps that gap closed and pins placeholders
  across locales). A connection failure maps `ConnectionErrorCode` to `conn.reason.*`
  (`UiBuildMixin._engine_error_text`).
- **Warning kinds.** A persistent warning is a *state*: it enters `ProblemRegistry`,
  carries a guide link inside the toast (a system notification is not clickable;
  target by `hsync_desktop/main_window/ui.py::_REMEDY_GUIDE_BY_SOURCE`, else
  `hsync_desktop/docs_links.py::TROUBLESHOOTING`), and the client retracts it with
  `warning_cleared`. An explicit `transient` flag selects the auto-hiding `notice`
  kind (no OS notification, no remedy): self-healing conditions and *quiet
  notices* — facts about the path in use (`p2p_quic`/`direct_unavailable`,
  `upnp`/`upnp_no_gateway`), published transient so a permanent network trait never
  parks in the badge. `upnp`/`upnp_refused` stays persistent (manual port forward).
  `error_occurred` → `_on_engine_error`, `warning_occurred` → `_on_engine_warning`
  (never the error path: the run continues). A warning after an operator stop is
  logged but not notified.
- **Status bar never lies while bytes move.** A p2p sync runs before the slave opens
  its WebSocket, so the serving side legitimately reports zero clients. While
  `_transfer_in_flight()` (in-flight statuses only; a planned `TO_*` is not a
  transfer) the bar keeps the last link state, stores `_deferred_link_status` /
  `_deferred_peers` and applies them from `_settle_deferred_link_state`; the
  connection-lost notice still fires immediately. A `connecting`/`waiting` link with
  a transfer in flight shows `transferring` (`EventsMixin._displayed_status`);
  `_link_status` keeps the true state for the badge and loss confirmation.
- **Link loss is confirmed, not announced on transition.** The first non-connected
  status after a link only arms `_link_loss_timer` (`LINK_LOSS_CONFIRM_MS`); the
  toast fires on expiry. `connected` and a user stop cancel it; one window per outage;
  `_ever_connected` (reset per process) keeps a never-linked one-shot from claiming a
  loss; `_link_lost_notified` stops a double toast. A serving master with no peer is
  at rest, not lost (`EventsMixin._link_is_resting`). An engine `connection` error
  sets `_link_down` and the state goes `offline` (`idle` if never linked) so
  "Checking…" never oscillates under a "Disconnected" badge; it clears on `connected`.
- **Sync-state label is a file-set fact, separate from the link dot**
  (`EventsMixin._set_sync_state` / `_render_sync_state`; state→key table is
  `sync.state.*` in the locales). Requester counts come from `PreviewStats`;
  serving counts from `EventsMixin._device_stats` and report the **worst device**,
  never a set union (a file only one device holds is `in_sync` for it, pending for
  others; ADR 0042). `in_sync` means every device converged; `_derive_roster_bar`
  keeps a late-admitted device out of it. Per-file status is a *last known value*:
  dropping the link sets `offline` but never rewrites rows to "Local". The
  `activity` phase (ADR 0050) never touches the link label. During a transfer the
  counts retire per completed item (`_note_transfer_progress`); a transfer seen
  while `checking` re-derives counts from the table (`_pending_from_table`).
- **"Bytes left"** (`EventsMixin._remaining_transfer_text`) scans every row, so it
  derives at most once per `REMAINING_REFRESH_MS` (one deferred re-render,
  `_remaining_throttle`; `_remaining_ticker` while syncing) — otherwise a large plan
  goes quadratic.
- **Last-sync stamp** (`hsync_desktop/sync_stamp.py::SyncStamp`) is the one value
  every surface reports: a cycle stamps from `sync_complete` counters
  (`EventsMixin._record_cycle_outcome`) or a serving pass; any `failed` makes a failed
  attempt and leaves the success moment alone, conflicts only add `⚠`. A
  preview/simulation reaches neither. The comparison moment is kept apart
  (`_stamp_last_check`, only when no engine error hit it). **The front-end never dates
  a row itself**: per-file "last synced" is the engine's `synced_at` (ADR-0060).
- **P2P roster** (`hsync_desktop/group_roster.py::GroupRosterView`) is the master's
  `GroupPresence` snapshot: labels from the roster, sanitized by
  `hsync_desktop/device_labels.py` and disambiguated with the short device ID, capped at `ROSTER_DISPLAY_CAP`; a stale roster after a
  drop reads `—` with `roster.stale_tip` so an N/M is never presented as current.
  A device is *up to date* only from a completed pass with zero backlog. Server mode
  counts share **accounts** with a live WebSocket (admins excluded).
- **Device names are untrusted text** (`hsync_desktop/device_labels.py`): every received name
  goes through `clean_device_name`. `device_label` is the short form (roster, role conflicts);
  `device_identity` keeps the whole device ID (trust prompts, first-use and duplicate-identity
  warnings). Pins and lookups use the ID only (`TrustedKeysDialog` stores it as row data).
- **Master role changes**: a takeover by a `prefer_master` peer is logged only; a genuine
  two-`prefer_master` conflict warns (`_on_master_conflict`).
- **Deferral is not a problem**: for a download, `_on_transfer_deferred` marks the row waiting and logs
  a WARNING without touching the registry or the OS (the client parked a retry).
  Only an exhausted streak arrives via `_on_transfer_failed`.

### Problems badge and toasts

- `ProblemRegistry` holds conditions that still hold; the status-bar badge
  (`UiBuildMixin._refresh_problems_badge`) shows count, tooltip, and a menu that selects
  the reporting log line. A problem is **keyed by identity** (failure: bucket-relative
  path; warning: `source`), so a repeat updates instead of stacking. Lifetimes: a failure
  resolves on `_on_file_transferred`; `_on_sync_completed` drops all when `failed == 0`;
  deletion-guard/no-master/duplicate-identity/master-conflict entries follow their own
  events; a run boundary (`_prepare_engine_run`, `_on_process_finished`) clears the
  registry because the state described that run.
- The badge menu is where a problem is **acted on**:
  `UiBuildMixin._confirm_empty_folder_deletion` asks once (default/Esc keep the files)
  and sends `HsyncEngine.allow_empty_folder_deletion` (ADR-0015); a second incident asks
  again because the client consumes the confirmation in the pass it unblocks.
- Toasts: overlay child of `centralWidget()`, never in `rootLayout`
  (`UiBuildMixin._create_info_banner`), so showing it cannot reflow the splitter.
  `error`/`warning` persist until dismissed and survive process end and new runs;
  `success` survives process end; `progress`/`info` auto-hide. Errors and warnings are
  surfaced in-app regardless of the notifications preference
  (`_notify_error`/`_notify_warning`; OS notification only when out of focus). Severity is
  never colour-only (glyph + title); the banner's guide link forces white text +
  underline (a rich-text anchor ignores QSS `color`; WCAG 1.4.1). Per-file failures
  consolidate into one toast per non-scoped run, and the OS failure notification is sent
  once per burst (registry was empty).
- **"In front" = the app owns the focused window, dialogs included**
  (`hsync_desktop/foreground.py::app_in_foreground`, shared with
  `ActionsMixin._is_window_foreground`): it walks the `QObject` parent chain
  (`isAncestorOf` is false for a top-level dialog) and a minimised window is never in
  front — otherwise a modal makes the app look backgrounded and duplicates notifications.
- **Sync activity is coalesced**: `_on_file_transferred` only buffers;
  `SyncNotificationBatch` is a pure state machine (no Qt, no clock) that merges named
  events with the counter *deficit* from `sync_completed` (running difference ⇒
  idempotent merge, no double counting) and drops batches that moved nothing. Errors
  never enter a batch. Pause (`NotificationManager.pause_for`) silences even errors
  (the user asked for silence) but never toasts, badge or log.
- Notification click: `SystemTray.notification_clicked` →
  `LifecycleMixin._on_notification_clicked` → `_bring_to_front` (same as tray
  Show/Hide). Click reporting is platform-dependent; some Linux daemons never forward it.

### Start, plan, stop

- **One comparison entry point**: `StartMixin._on_preview_changes` is the only
  difference between *Start* and *Compare* (`_preview_intent` `"start"` | `"preview"`,
  recorded by `_begin_start`, read only while `_is_dry_run_preview`). Both run the same
  gates and dry-run; apply is one `SYNC` on the running process. Stopped →
  `_begin_start(preview=True)`; running → `_compare_running_engine` (writes `PREVIEW`).
  Availability is one predicate, `StartMixin._can_preview_changes` (not the run state),
  feeding menu, action-bar button and tray so they cannot disagree. A running compare
  with no link toasts `tip.compare_waiting` and writes nothing (a failed preview still
  emits `comparison_end` and would read as "all in sync").
- **Plan outcome by intent**: empty plan → `"start"` sends `SYNC`, `"preview"` stops
  (`_stop_preview_run`, `preview.no_actions`); declined/errored → `_stop_preview_run`;
  accepted `"preview"` runs one cycle then stops (`_preview_run_to_stop`) — Compare asks a
  question and must not leave a daemon. **An errored dry-run is not an empty plan**:
  `_show_preview_summary` returns before reading stats (`_comparison_errored`), because
  reporting "no actions" claimed an answer that never came. A lone device reports
  `compare.no_devices`, not `preview.no_actions`.
- **Simulation mode** (`sync/dry_run`): `build_hsync_args` emits `--once -n`, so the client
  previews and exits instead of parking in the dry-run "wait for `SYNC`" state
  (`hsync-client/hsync_client/sync/preview.py::_run_stdin_wait`), where `SYNC` would flip
  it into a real sync; `_show_preview_summary` therefore never sends `SYNC` (it toasts
  `preview.simulation_no_changes`) and the dialog offers *Close* not *Synchronize*.
  `_refresh_simulation_state` is the single refresh point (badge, title suffix, tray note,
  Start hint) and `_mark_new_run` appends a run boundary without wiping the log.
- **Unattended runs never confirm anything destructive** (`_start_is_automatic`,
  `_dry_run_unattended`, per-dry-run and cleared by `_retry_after_auth_fix`): the
  disclaimer and deletion-risk gates run with `interactive=False`, report
  (`notif.disclaimer_manual` / `notif.deletion_risk_manual`) and drop the run;
  `_apply_plan_without_dialog` applies only a plan with `to_delete == 0` (the guard's
  paused deletions are already counted) and otherwise stops with
  `_report_plan_needs_confirmation` (category `sync`, so muting connection problems
  still tells the user nothing was applied). A tray-only `--minimized` launch never
  raises a modal. The settings-level gate already refuses destructive configurations,
  so this covers deletions the plan itself introduces. An explicit acknowledgement
  (`deletion_risk.is_acknowledged`, one folder + one posture) lets the run reach the
  harmless dry-run.
- **Auto-apply** (`sync/auto_apply`) applies a delete-free plan without the dialog, but
  only once `has_seen_plan_confirmation` is set — the first plan of an installation is
  always reviewed.
- **Pre-flight order**: disclaimer → `_check_deletion_risk` → `_check_keyless_p2p` →
  `_check_disk_space` → `_ensure_trust` (scoped Send/Receive reuses them). Deletion risk
  guards only **Receive only** (`download-only`, the one posture that removes local files)
  and is skipped for other directions, Simulation mode and deletion policy `keep`, so an
  automatic run is not dropped for an impossible risk. Closing/Esc on the disclaimer defers
  and never acknowledges; its stored version (`DISCLAIMER_VERSION`) re-prompts on wording
  change.
- **Preview dialog** states the outcome first and the destructive part in the open:
  *Cancel* is the default of a real run (applying is never the default); deletions are
  worded by recoverability (`warning_delete_recoverable` uses the retention from
  `hsync_desktop/settings/cli_args.py::trash_retention_days`, which reads the same
  `HSYNC_TRASH_*` the engine honours so the promise cannot drift; remote removals are never
  restorable from this device); a guard-paused plan gets `warning_guard*`; the warning
  carries a glyph (non-colour cue). Lists are capped per category/direction but counts
  and totals stay exact (`PreviewStats.record_transfer`). The estimate is approximate
  (delta) and absent with no bandwidth limit.
- **Stop is visible at once and non-blocking**: every caller funnels through `_on_stop`
  (confirm while running), `HsyncEngine.request_stop`, then `_enter_stopping_ui`
  (`_stop_requested` keeps Start/Stop disabled, badge, progress toast, tray). The stopped
  UI returns on `_on_process_finished`, or on `stop_timeout` with `notif.stop_timeout`.
  **Preparing the plan…** (`_enter_preparing_plan_ui`) is kept alive across `connected`
  and removed by the plan, a comparison error, a stop or `_reset_ui_stopped`.
- **Scoped Send/Receive** has its own one-shot lifecycle (`_selection_sync_active`,
  `_selection_sync_phase` preview|confirm|run, `_pending_selection_sync`);
  `_finish_selection_sync` is **idempotent** so a later event never re-surfaces the result.
  The outcome derives from `sync_complete` counters (`events.py::_scoped_outcome`), never
  from `file_transferred` counting (renames/deletes move no bytes). **`comparison_end
  reason="no_device"` finalizes only when the engine is no longer running**: it also
  describes a device that just elected itself, and finalizing then produced a fake "no
  device found" and left Start/Stop both disabled until restart. `no_peers` still finalizes
  at once. A send to upload-only peers reports who really received it
  (`send_accepted`/`send_ignored` → `sync.sel_sent_report_fmt`). Scoped-op messages carry
  **no direction word** (`tests/test_locales.py::TestTerminologyConsistency`,
  `tests/test_selection_sync_flow.py::TestDirectionNeutralResults`). Important results use a
  modal only when the window is in front, otherwise a warning notification + toast; others
  go through `_report_result` so exactly one surface shows. `reason="share_missing"` →
  `_report_missing_share` uses "share", never "bucket".
- **Engine start failure**: `_start_engine` wraps `HsyncEngine.start`; both start sites use
  it so a spawn failure raises a critical box instead of a silent no-op.
  `_report_engine_stop_failure` (post-start `fatal_exit`) skips a user stop, a scoped run
  and anything already reported via `error_occurred`; both delegate to
  `_report_engine_failure` so the modal-vs-banner policy lives in one place.
- Menu conventions are locked by `tests/test_main_window.py::TestMenuConventions`: File ·
  Sync · (Settings on KDE) · Help; **New share…** then **Manage shares…** (`_act_shares`, no shortcut) open File;
  the preferences entry and **Quit**/**Exit** close File;
  **Trash…** closes Sync; Setup wizard and About live in Help; sync direction has **no menu
  entry** (a share's Sync tab only; the `settings.sync_direction.*` labels are the only
  direction wording).
- **Preferences entry per platform** (`hsync_desktop/platform_ui.py::preferences_entry`, desktop from
  `hsync_desktop/platform_ui.py::desktop`): label key, window-title key, menu (`file`, `settings` = a
  KDE Settings menu before Help, or the macOS application menu through `PreferencesRole`) and the
  fallback chord for `QKeySequence.StandardKey.Preferences`. One action, `_act_preferences`, the only
  one with `PreferencesRole`. Quit label/shortcut: `hsync_desktop/platform_ui.py::quit_entry` (Exit with
  no shortcut on Windows). Theme system option label: `hsync_desktop/platform_ui.py::system_theme_label_key`. Keyboard shortcuts live only on menu-bar actions (a context menu is
  unreachable by keyboard). Menus that show refusal reasons call `setToolTipsVisible(True)`.
- **Start/Stop slot**: Stop shows while the engine runs or a stop is in flight (disabled then), Start otherwise; both take the wider width and Compare's height. Every enable goes through `UiBuildMixin._set_run_controls`, which keeps keyboard focus in the slot (`_run_slot_parked_focus`, `_follow_parked_focus`, `_restore_run_slot_focus`); `_apply_temporary_lock` owns visibility during a temporary share. Start is the only `primary` button (`hsync_desktop/widgets/style.py::set_style_property` + `QPushButton[primary="true"]` in `themes.py::_APP_QSS`). Shortcuts: `F9`/`Ctrl+Shift+S` start, `Shift+F9`/`Ctrl+.` stop, `F5`/`Ctrl+Shift+P` compare; Esc stays unbound so a stray key cannot stop a run.
- **macOS menu**: the bar is native there (`hsync_desktop/platform_ui.py::uses_native_menu_bar`); Preferences/About/Quit carry `PreferencesRole`/`AboutRole`/`QuitRole` and `hsync_desktop/main_window/ui.py::_pin_menu_roles` gives every other entry `NoRole`, so a translated text never moves an entry.
- **Plan warning banner** (`planWarning`, `severity` property painted by `themes.py::_APP_QSS`): `error` only when a deletion on this device cannot be undone (no trash window), `warning` for recoverable, remote or paused deletions.

### Trash and row actions

- `TrashDialog` renders `hsync trash list|restore|restore --all|empty` outcomes (ADR-0056);
  collaborators are injected (testable without a subprocess); none of those commands takes
  the folder lock, so it opens during a run; each call is an `AsyncCall`. The client's
  refusal text is shown verbatim; counts are worded from `--json`, never the client's
  English stdout. A row with `payload_present: false` keeps **Restore** disabled. The header
  counts **this share**, not the device store. The menu label count is fetched off-thread
  on `aboutToShow` (5 s cap; failure keeps the plain label).
- **Trash is refused by one rule** (`FileTransferTable.trash_availability` +
  `_trash_blocked_reason`): busy entry, excluded row, deletion policy `keep`, temporary
  share; the reason travels as tooltip. The row menu, File menu and `_trash_many` use the
  same answer; `_trash_many` re-checks (state can lag a transfer that just started), asks
  one confirmation, parks the batch via `engine/cli.py::trash_add` (origin `user`, same store
  as engine deletions) and a batch parked while no run is active emits `trash_queued`.
  The per-row *Move to trash* is the client's trash, not the OS one.
- **Destructive acts are gated per row** (`_entry_is_busy`: planned/in-flight/queued/
  deleted rows, a folder if any descendant is busy via `_subtree_is_busy` — a folder's
  aggregate can look resting while a child transfers). `Copy to…` needs a materialized
  source and a folder not busy below it (it would sweep `.hsync-part` files). `_apply_rename`
  re-checks the *typed destination* against the row map (`_rename_collides_with_engine`)
  and keeps the parent prefix / trailing `/`. Read-only actions stay available.
- Multi-selection: the selection is the source of truth for the menu; right-click outside it
  acts on that row alone. Send/Receive requires one shared `--subdir`
  (`selection_subdir`); Open/Rename/Properties are single-target. Copy path uses
  `os.path.normpath` (wire keys use `/`, folders end with `/`).
- **Ignore-rule row action** (`FilePanel._on_ignore_rule_toggle`) is row-menu only (it edits
  folder policy, not the file), writes one atomic batch
  (`hsync_desktop/settings/ignore_rules.py::update_rules`, toggles, keeps file mode) after
  confirming the exact lines, and is disabled while `_sync_active` (a mid-run rule change
  would invalidate the computed plan), for a busy row, `extra` and `internal` reasons.
- A deletion shows after a grace period (`_DELETE_DISPLAY_GRACE_MS`) so a correlated
  `rename` can cancel it; the row is never flashed "deleted". Rebuilds are debounced
  (`_schedule_refresh`); tests asserting rendered cells must `refresh_view()` first.

### File panel

- **The panel lists exactly what the engine synchronises**:
  `hsync_desktop/file_panel/filter.py::is_synced_entry` over `hsync_common.ignore.IgnoreMatcher`
  (`.hsyncignore`, defaults, internal names, `*.hsync-part`) + the UI-internal `.hsynckeep`
  exclusion; per-device extra patterns come from the one reader
  `hsync_desktop/settings/ignore_rules.py::extra_ignore_patterns` that `build_hsync_args` also
  uses, so the list never shows a file as synchronisable that the engine drops.
- **Three diagnostic views never join the sync**: *hidden names* (view-only toggle),
  *excluded entries* (`FileTransferTable._excluded`) and *direction-blocked* transfers
  (`_blocked`, from the client's `to_*_blocked` states emitted by
  `hsync-client/hsync_client/sync/preview.py::_emit_blocked_transfers`). They live outside
  `_transfers`, so aggregation, pending list, status snapshot and every action keep
  describing the synchronised set; rows are non-selectable, greyed, merged after real rows,
  and blocked ones are counted apart ("N not applied"), never in "to sync". The blocked set
  lives for one comparison (`retain_blocked`) and is reconciled against disk.
- **Pending scope / search** swap the row source (`set_pending_scope`, `_search_items`);
  `row_is_change` is the single definition of pending work (status not in
  `models.py::RESTING_STATUSES`; `LOCAL` means *unclassified*, so the empty state says "not
  compared yet" first). Navigation leaves the pending scope first. Search covers the
  current subtree by relative path and double-click reveals via `reveal_requested`; closing
  the box clears the query (no invisible filter). Empty-state order is fixed in
  `FilePanel._sync_filter_state` (no match → comparing → not compared → pending empty →
  empty folder) and shown only with a share loaded and no row-emitting scan.
- **Model/view**: `FileTransferModel` renders cells by role (virtualized, no per-cell
  items); sorting is model-side on the column **value, not display text** (a text sort of
  "9.5 MB"/localized dates is wrong, progress has no text). Names are shown verbatim
  (`TestNameFidelity`): NFC/POSIX normalization is a key concern only.
- **Header layout**: one `QHeaderView` state blob persisted under
  `FileTransferTable._HEADER_STATE_SETTINGS_KEY` — **bump its `_vN` suffix whenever the column
  set changes** (`restoreState` does not validate section count). Name is pinned first and
  `Fixed`, sized to the leftover width with a readable floor (`name_floor()`); window-driven
  Name resizes are not persisted; the sort indicator is cleared after restore (sort is
  never persisted). Status and Modified also have a content floor
  (`FileTransferTable._content_floor`: the ordinary status vocabulary plus
  `detail.synced_stale`, which every synced row reads until connected, the three
  `format_mtime` forms) applied on fit, language and font change, because their widths are
  seeded once from a list that still reads "Local"; rarer long statuses may elide and carry
  the full text as tooltip. Each header takes its column's alignment
  (`FileTransferModel.headerData`; windows11 centres it otherwise), Progress centred over its bar. `MainWindow._fit_table_width` grows the window once by the deficit,
  clamped to the screen, and never fights a manual resize. Headers re-localize and widen to
  their hint on language change (`_ensure_readable_headers`).
- **Folder rows are synthetic aggregates.** A folder is described by its children
  (`_aggregate_folder`); its own `dir_status` counts only for a leaf (an empty folder),
  else a stale "To sync" on the directory outvotes every synced file. Direction of a
  transferring folder comes from in-flight children only (`IN_FLIGHT_STATUSES`; a
  `COMPLETED` row keeps its arrow and must not count as moving). **Size** is on-disk bytes
  (count in tooltip/Contents), while `work_bytes` is the progress scale.
- **Folder progress** (`FolderWork`, `FolderRateMeter`): scale = the cycle's planned work
  pinned at plan time (`FileTransfer.pin_plan`), so files synced before the cycle do not
  dilute the bar and a wire total that differs (compression/delta) never rescales it;
  a finished child keeps its share (bar never drops at a file boundary);
  `_release_finished_plan` clears pins once no row anywhere has work; failed files weigh
  nothing. Speed/ETA are windowed meters over cumulative bytes (monotonic; a restarting
  child counts as no advance).
- **Live rows**: `update_transfer_progress` creates a receive's row on the first sample
  (the file is not on disk yet); `progress` total `< 0` means *explicitly unknown* (row `-1`,
  no percentage/ETA), `0` means "use the row's own size" (delta literal payload). The rate
  is windowed (`RateMeter`), and a sample pair closer than `_RATE_MIN_INTERVAL` measures
  nothing (the client's closing flush would otherwise report hundreds of MB/s, ETA 0);
  `eta_seconds` is `None` at `remaining == 0`.
- **Upload never reads finished before the terminal event**: percentage is capped
  (`clamp_upload_progress`) because bytes handed to a socket/relay are not a commit;
  past `UPLOAD_COMMIT_GRACE_SECONDS` the row reads `detail.awaiting_confirmation` with no
  speed (`FileTransfer.awaiting_commit`), never "Completed".
- **One row, several devices.** A serving node sends a path once per device, each serve
  with its own `transfer_id`: `FileTransfer.attempts` holds one `TransferAttempt` each and
  the row shows bytes over all copies, the summed rate and the slowest copy's ETA. Copies
  not started yet (`FileTransfer.unstarted`, from the verdict's `devices - holders`) count
  from the start, so a late device does not lower the bar; later verdicts only shrink it.
  Without a verdict the connected devices count (`FileTransferTable.set_group_devices`). An
  unfinished run outlives the plan (`FileTransfer.is_run_open`). An attempt keeps its
  `device` (the sample's `peer_cid`) and the `version` on disk, so a device fetching again
  replaces its own copy and an edit turns delivered copies back into missing ones.
  Send-only devices (`device_status.receives`) are left out of the connected count.
  `FileTransferTable.complete_attempt` decides whether a completion settles the row; until
  then the plan counters and the problems badge are left alone. A failed copy keeps its
  bytes until a retry takes its place; one overtaken by an edit
  (`transfer_deferred`, `op=upload`) becomes a missing copy again
  (`FileTransferTable.postpone_attempt`). Receives have one attempt at a time.
- **Folder time left follows the device that ends last**: `DeviceRates` measures each
  device over all the files it fetches, because they share its bandwidth; `FolderWork`
  divides each device's own backlog by it. A file's own ETA counts only while its device
  has no measured rate.
- **A settled row is reopened only by another attempt.** Live changes and peer pulls
  announce no plan, so `transfer_id` separates a re-transfer from a trailing sample (over
  a relay the peer's echo can arrive after the terminal event): ids of completed attempts
  are ignored (`note_transfer_completed`), and so are untagged samples on a settled row.
  A new attempt also cancels a pending deleted marker.
- **Folder activity outranks a failed child** (`_STATUS_PRIORITY`): the folder shows the
  transfer and appends "Error".
- **The bar follows in-flight rows too** (`EventsMixin._set_live_transfer`): the engine's
  `activity` covers whole cycles only.
- **A status refresh must not downgrade a live in-flight row**: `update_file_status` ignores
  planned `TO_*` (the master re-emits every file each pass) and any preview status while
  `DOWNLOADING`/`UPLOADING`, unless the row is stale (`IN_FLIGHT_STALE_SECONDS`), in which
  case the engine's answer resolves it. Stalled rows are re-asked once per stall and every
  `_STALL_REASK_SECONDS` (`_request_status_for_stalled_rows`), so a lost terminal event or
  a down link cannot leave a frozen bar.
- **"Synced" is a claim about the remote copy**: with no link (`set_connected(False)`) the
  label becomes `detail.synced_stale` ("last checked at …") — deliberately not *Local*,
  which means the remote was never compared. *Local* is greyed only while connected.
- **Reloads keep classifications**: `clear_transfers` + the scan re-emit `LOCAL` placeholders,
  so `status_snapshot` is merged back (`add_transfers_batch(..., known=...)`: status,
  coverage, attribution survive; size/mtime are fresh); a classification landing during
  the scan wins (`_classified_row`). Pending downloads are not on disk, so a reload within
  a run puts them back (`restore_planned`); a new run does not. The snapshot is dropped at scan end and on folder
  change. Scoped Send/Receive restores folder and selection (`restore_view`, sticky
  selection).
- **Consistency pass**: iterative `os.scandir`, keys sliced via `scandir_child_prefix` and
  POSIX-normalized (`to_posix_separators`, shared with the scan worker; `FileTransfer.path`
  is POSIX so Windows and protocol paths compare equal); skips a vanished nested dir but
  aborts on an unreadable root (never diff an empty set); rows the engine owns
  (`_BUSY_STATUSES`) are left alone, else a large plan's pending rows would be marked
  deleted. Row changes in bursts coalesce through one 100 ms debounced rebuild.
- **Busy feedback is delayed and shared** (`hsync_desktop/busy.py::BUSY_DELAY_MS`): nothing
  shows below the threshold; the single-cell spinner glyph replaces the ellipsis (never
  widens a label) and the accessible name stays plain text. The comparison glyph is keyed on
  `_comparison_in_flight`, **not** on `checking` (also a resting state), and
  `_end_comparison` re-renders after clearing the flag.
- **Drag & drop import**: `FilePanel._sync_loading_overlay` is the single owner of the shared
  `LoadingOverlay` (visibility derived from `_importing`/`_overlay_scan_active`, import wins);
  the bar is determinate only when `count_tree` finished within `COUNT_BUDGET_S`, else
  indeterminate with counters; a move stays indeterminate. Drops are refused while importing;
  cancel stops within a file and reports `dnd.import_cancelled`. Temporary
  shares switch drop to copy-only with symlink/special rejection (`FilePanel.set_temporary_drop`).
- **Copies never destroy what they replace** (`hsync_desktop/fs_ops.py`): overlapping source
  and destination are refused (`paths_overlap`); content is assembled in a
  `.hsync-staging-*.hsync-part` directory beside the destination (or in the temporary session's
  staging directory) and published by rename (`publish`), the replaced tree waiting aside as
  `.hsync-old-*.hsync-part`. The engine ignores the `.hsync-part` suffix. "Copy to" runs on the same
  `ImportWorker` (`FileTransferTable.copy_requested` → `FilePanel._on_copy_requested`);
  rename goes through `rename_no_replace`.
- **Breadcrumb**: `FilePanel._breadcrumb_segments` is the single segment source for both the
  HTML and the click hit-test (`QLabel` has no hit test; the label must stay left-aligned and
  frameless). The current segment re-scans instead of navigating; `FilePanel.clear`
  re-renders the breadcrumb itself. Folder hand-off to the OS goes through
  `_hand_over_to_file_manager` (reports `openUrl` returning `False`).
  `tests/test_main_window.py::TestBreadcrumbMenu`.
- **Links** in the share name, breadcrumb and detail path use the text colour + underline
  (hand cursor marks them), never the palette link colour.
- The `ExclusionsDialog` walk is a bounded thread cancelled and joined on close; editing is
  disabled while a sync runs (`edit_blocked_tip`); the `.hsyncignore` editor opens it over
  the *unsaved* text so a pattern is testable before saving.
- **Cells**: `hsync_desktop/file_panel/delegates.py::ProgressBarDelegate` draws a thin bar with the percentage in a fixed-width box (`::bar_geometry`) and exposes it via `AccessibleTextRole` (`::progress_text`). Only the Status cell is coloured (`FileTransferModel._foreground`, `::_status_colour`); excluded/blocked rows (`_MUTED_ROW_STATUSES`) are greyed whole; the table draws no grid.
- **Dates follow the region**: `hsync_desktop/date_format.py` (`format_datetime`, `::format_time`, `::format_mtime`) is the only place a moment becomes text, from the `QLocale` short formats (system locale when the app language is the system's); no `strftime` in the UI.

### Header, endpoint, status bar

- **Remote icon** (`StartMixin._update_path_display`): server → cloud icon, direct mode →
  p2p icon always (the rendezvous does not change it). The bottom-bar `groupLabel` stays
  hidden in both modes (the group is already the header remote label). The role indicator is
  p2p-only and appears only after the election (`_apply_role_visibility`, `_role_known`;
  reset per engine process).
- **Connectivity badge** (`UiBuildMixin._derived_connection_badge`, first match wins): hidden
  when healthy; a warning state (`problem`/`lost`/`stopped`) **replaces** the mode icon, the
  amber in-progress dot only overlays a corner. A finished run is neutral — checked
  *before* `_ever_connected` (reset before the finish-time `disconnected`); `connected` is
  healthy even with a p2p warning (the problems badge owns those); `lost` is shown only after
  the loss confirmation window. Reason precedence: transport code, then registry problems
  (`network` first — no network explains everything else).
- **Share name next to the folder icon**: `_apply_settings_changes` must adopt the flat keys
  into the active share (`ShareStore.sync_from_flat`) **before** `_update_path_display`
  (the active share's editor writes only flat keys, so the reverse order shows pre-edit values).
  A folder another share owns is not adopted; it is reported on one `[SHARE]` log line, not a
  dialog. That tooltip is exempt from the "Show tooltips" preference (which governs settings
  fields only). The window title stays the bare app name (plus the Simulation suffix).
- **Share selector**: one control (`_shares_button`, name + `" ▾"` text glyph; the style's own
  indicator is hidden in `themes.py` so one chevron paints). *Switch* = confirm if running →
  `stop_and_wait` → `snapshot_active` → apply → `_reset_for_share_switch`; the app stays
  **stopped**. `SharesDialog` is a thin view delegating every mutation to `SharesMixin`;
  selection must be the **current** item (`setCurrentItem`; `setSelected` alone leaves it unset
  and Qt makes row 0 current on focus); the last share is not deletable; after a delete the
  neighbour takes over (`_neighbour_id`). Boxes raised from a dialog are parented via
  `hsync_desktop/widgets/dialogs.py::dialog_parent` (the active modal), else they stack
  *behind* it. Rules enforcing "one folder per share" are in [settings.md](settings.md).
  Per-share log buffers are bounded (`_buffer_log_lines`, `_set_log_share`).
- **Stopped is a display state** (`EventsMixin._displayed_status`): with no engine running, an
  empty or `disconnected` link reads `status.stopped` with the neutral `themes.py::COLOR_STOPPED`
  (bar and tray). The link state itself stays `disconnected`, which the connectivity badge
  derives from; red `Disconnected` is kept for a link lost during a run.
- **Status bar levels**: level 1 keeps the link dot, sync-state label (clickable → Compare only
  while `pending`/`pending_other`, so the bar never starts a run by accident), Simulation and
  Deletions badges, problems badge and **Details ▾**; everything else is reparented into the
  details popover without touching the renderers (the same widget instances keep updating;
  `_refresh_details_card` mirrors visibility with `setRowVisible`).
- **Safety badges**: `simulationBadge` and `deletionBadge` (visible only while deletion policy
  is `keep`, so a device that silently never deletes says so). `get_deletion_policy` is the
  single read, shared with `build_hsync_args`, so badge and flag cannot disagree.
- **Share size** (`_render_share_size`, `label.share_size_fmt`): *local* reuses the scan's
  integer sum (no extra I/O); *total* is the client's `folder_size` sync-set union (not
  local + remote; scoped runs skip it). The client emits it once per cycle *before* the
  transfers, so `FilePanel.refresh_share_size` re-walks in size-only mode on cycle end and
  process end; the total clears with the process and per new session.

### Trust dialogs

- `_on_pairing_needed` / `_on_fingerprint_changed` answer the client's refusals through one
  `_trust_prompt` (reject is the default; verb buttons, never Yes/No; the fingerprint is a
  selectable monospace block from `hsync_desktop/trusted_keys.py::fingerprint_rich_text`, which
  escapes every other field, while the pin keeps the raw value). The start pre-flight uses the
  same prompt, titled per host class (`trust.py::_TRUST_PROMPT_KEYS`). Routing by `scope`: `master`
  → peer pins, `rendezvous`/`server` → the host helpers. Dedupe by `_trust_prompted`
  `(scope, identity) → fingerprint` (the client retries continuously): same fingerprint = no
  dialog, changed = re-prompt; cleared on start/stop. **A dismissed dialog never touches the
  pin**; the host branch acts only on explicit Trust/Forget.
- `_ensure_trust` is the start pre-flight (probe one host at a time, pin on confirmation) and
  starts the run only from `on_ready`, so a refused host abandons it — **except** an unreachable
  rendezvous (`_TrustCheck.kind`): it only warns and continues on the local network (ADR-0045,
  optional source). Pins go to the shared known-hosts stores; there are no GUI-only fingerprint
  settings. `_maybe_offer_restart` covers fatal rendezvous/server pin changes (mDNS refusals
  are not fatal).
- `TrustedKeysDialog` edits all three stores through `engine` helpers; tabs are filtered by mode
  (`_apply_mode_tab_visibility`, `p2p/enabled`) and `initial_tab` falls back to the first
  visible page; the devices tab shows `trusted_keys.capability_missing` when the binary lacks
  `trust` (`supports_peer_trust`). Raw client `source` values are humanized
  (`_source_label`); `first_seen` is labelled "Added on".
  Sources: `hsync-client/hsync_client/trust/known_hosts.py::TRUST_SOURCES`,
  `hsync-client/hsync_client/trust/pinning.py::PinStore`.

### Log panel

- **One grammar for every line** (ADR 0046): `<timestamp> - [<pid>] [<correlation>] LEVEL:
  message`. Client lines arrive verbatim; desktop lines go through
  `UiBuildMixin._append_desktop_log` → `hsync_common.logger.format_log_line` with `desktop` in
  the correlation slot; nothing writes with a hand-built prefix (phase markers are `INFO`).
- **Colours**: the engine is launched with `--color=always`; `ansi.parse_sgr` →
  `log_style.styled_runs` → `QTextCharFormat`. SGR-free lines fall back to the same shared
  mappings (`LOG_LINE_RE`, `_LABEL_RE`, longest label first so `[REMOTE DOWNLOAD]` never
  collapses into `[DOWNLOAD]`; the timestamp is dimmed for both producers). Lines are inserted
  with a `QTextCursor` (never `appendPlainText`) so escapes stay out of `toPlainText()`; colours
  are baked into formats, hence `_rerender_log` on theme change, from plain text.
- **Bounded on both axes**: `HsyncEngine._on_stdout` emits one `log_received` per read; the
  batch is inserted in one `beginEditBlock()`; the block count is capped by
  `_LOG_MAX_BLOCKS` and a line by `_LOG_LINE_MAX_CHARS` (applied after `styled_runs` so an SGR
  sequence is never cut). The panel keeps its lines across runs; only **Clear Log** empties it.
- Level filter (`ui/log_levels` persisted) and search (not persisted) apply at render time over
  whole records (`_log_records`: a `LEVEL:` line plus continuations). Hiding the pane persists
  `appearance/show_log`; the endpoint badge still offers **Show log** when hidden.

### Configuration windows (Shares, Preferences)

- Both are `hsync_desktop/widgets/config_window.py::ConfigurationWindow`s: modeless, single-instance
  (`_open_shares` / `_open_preferences` raise the open one), no Close/OK/Apply; `StandardKey.Close`
  everywhere, `Esc` except macOS (`hsync_desktop/widgets/config_window.py::escape_closes`); size and
  last page/tab saved under `window/<key>_*`. `commit_pending` runs once on close (flush, drop the editor).
  On `finished` the window forgets and deletes the instance, so the next open builds afresh.
- `LifecycleMixin._configuration_windows` lists the open ones: `_dismiss_owned_modals` closes them on
  hide-to-tray, `_bring_to_front` raises them above the window.
- Shares follows the projection: `SharesMixin._switch_to_share` and `StartMixin._open_setup_wizard`
  call `SharesMixin._commit_shares_editor` (→ `SharesDialog.commit_editor`) **before** touching the flat
  keys and `SharesMixin._rebuild_shares_editor` (→ `SharesDialog.rebuild_editor`) after, so a pending
  edit lands on the share it was typed for. Its header ("active, syncing") and the editor's sync lock
  follow `hsync_desktop/engine/process.py::HsyncEngine.running_changed`.
- Only the active share's changes reach the window (`SharesDialog.settings_applied` →
  `StartMixin._on_settings_applied`); `PreferencesDialog.preferences_applied` →
  `StartMixin._on_preferences_applied` (`network` → `ActionsMixin._push_bandwidth_limits`, every other area → `StartMixin._apply_app_preferences`, which never reads the active share, so a temporary session keeps its folder).
- Creating a share never switches (`SharesMixin._finish_share_creation` activates only when no share is
  active); double-clicking a row does nothing; the header menu is the one switch point.
- **Temporary session lock** (`TemporaryShareMixin._apply_temporary_lock`, `SystemTray.set_temporary_locked`):
  `_act_shares` and the wizard are disabled, `_act_preferences` stays enabled; starting a session
  closes Shares (`TemporaryShareMixin._activate_temporary_session`); `_open_shares` refuses with
  `temporary.locked.settings` meanwhile.
- Tray: `SystemTray.shares_requested` / `SystemTray.preferences_requested`, wired in
  `hsync_desktop/main.py::main`.

### Help, links, updates, about

- **One contextual guide link per context**, never per field: each share tab
  (`settings/tab_layout.py::_tab_help_row`, targets in `docs_links.SETTINGS_TAB_GUIDES`, ordered
  like `tab_indices.py`; the Shares window footer link follows the tab in front), each
  Preferences page (`docs_links.PREFERENCES_GUIDES`), plus dialogs owning a procedure
  (`widgets/links.py::insert_help_link_above`, pinned by `tests/test_context_help_links.py`).
  Links are `QLabel#helpLink` anchors (`help_link`): keyboard accessible, **always underlined**
  (WCAG 1.4.1), URL in the tooltip, the same leading glyph everywhere. `_HelpLinkLabel.sizeHint`
  reports the wrapped height at the real width (a rich-text wrapped `QLabel` otherwise claims
  its ideal narrow width, leaving dead space). F1 is window-scoped in Shares and Preferences (current tab's or page's
  guide) and window-scoped on the main window (Help → Documentation), so they never collide.
  `docs_links.open_docs_link` opens only allowed project HTTPS pages.
- **Engine command…** (`EngineCommandDialog`): *Last run* shows `HsyncEngine.last_launch`
  (argv without the app's `-fd` transport options, redacted `HSYNC_*`); *Run it elsewhere*
  builds a `ManualCommand` from current settings (no pipe-fd options, `--env-file`, credential
  placeholders). The engine also logs the redacted invocation at DEBUG as `[ENGINE COMMAND]`.
- **Update check (ADR-0048)** only answers "is a newer release published?"; it never downloads
  or runs anything. `fetch_latest_version` HEADs the pinned `releases/latest` redirect (no API,
  no token) through `hsync-common/hsync_common/releases.py::fetch_latest_release`, shared
  with `hsync-server`; **only stable releases** are seen, structurally (prerelease tags never
  become `latest`), so there is no channel selector.
  `hsync-common/hsync_common/releases.py::is_newer` implements SemVer §11 (a final outranks
  its own prereleases; metadata ignored; unparseable is never an update).
  `schedule_startup_update_check` is the single entry from `main`: a `--minimized` launch
  defers to the first `showEvent` so a modal never opens over a background start.
  `should_check` gates on opt-in + the interval measured on `updates/last_auto_check` only;
  `record_check` writes the answer time even on failure (an offline machine retries tomorrow)
  and spends the interval only when `automatic`, so a Help click never postpones the startup
  check. One stored value (`updates/check_enabled`) is shared by the dialogs and Settings.
  `release_assets.package_url` builds a **fixed-name alias** URL (RELEASES.md §5.8), never the
  releases index (it hides assets behind a toggle); channels with no single answer fall back to
  the tag page.
- **Splash/About** share one brand block (`hsync_desktop/brand_panel.py`) so the two cannot
  drift on a string or the version line (engine version resolved off-thread by
  `BinaryVersionProbe`, em dash when unknown); the logo follows the theme
  (`hsync_desktop/branding.py::logo_path`: the dark variant has a light wordmark). The splash
  shows **only on first launch** (`main.py::_should_show_splash`) and never delays the main
  window; being frameless it needs
  `WA_StyledBackground` for its themed border (`TestSplashFrame`). Credits are the runtime twin
  of `CONTRIBUTORS.md` (`tests/test_credits.py`); names are never translated.

### i18n, fonts, icons, theming

- Every user-facing string goes through `hsync_desktop/i18n.py::tr` and must exist in **all**
  locales (`tests/test_locales.py::TestTranslationConsistency`: same messages, plural
  categories per language, English placeholders preserved). `i18n.set_language` is the **only**
  writer of `appearance/language`; `auto` stays dynamic.
- **System language order**: `QLocale.system()` → `locale.getlocale()` → system-wide locale files
  *only when the process names no language* (stripped/`C` environment: sudo, service, container,
  autostart, snap) → English. `C`/`C.UTF-8`/`POSIX`/empty are *no language*: honouring a launcher's
  `C.UTF-8` placeholder as English made autostart and a terminal disagree
  ([decisions.md](../decisions.md)).
- **Counted messages** are stored per CLDR category as `<key>#<category>` and read with
  `tr(key, count)`; a caller that forgets the count shows the bare key in English. A sentence with
  two counts takes one as `{count}` and the other as a counted phrase of its own. Generic
  renderers pass the payload's count to every message. `{count}` is filled with the language's
  digit grouping (`hsync_desktop/i18n.py::format_count`, CLDR rules via `locale_for`, the same
  locale dates use); a number shown outside `tr` uses `format_count` too.
- **English uses sentence case** for titles, group boxes, buttons and menu items ("Test
  connection", "Move to trash"); only product and proper names keep their capitals.
- **German addresses the user as "Sie"** and writes status labels impersonally ("Warten…",
  "Wird synchronisiert"), never "du" (`tests/test_locales.py::TestGermanFormalAddress`).
- Qt's own dialog buttons come from `qtbase_<locale>.qm`, installed by `_install_qt_translator`
  on every language change; a dialog already on screen keeps its labels.
- **Ampersands**: `QGroupBox`, `QAbstractButton` and tab bars read `&` as a mnemonic, so those sinks
  must receive `hsync_desktop/widgets/text.py::escape_mnemonics` output (otherwise a literal "&" in a title
  disappears and underlines the next letter); menus keep the single `&` (it *is* the Alt shortcut)
  (`tests/test_mnemonic_escaping.py`).
- **Fonts follow the host** (`fonts.py`): the frozen Linux build forces `QT_QPA_PLATFORMTHEME=generic` (the GTK3
  plugin crashes against the bundled GLib), so fonts are read from `gsettings`/`kdeglobals`;
  the `gsettings` subprocess runs with bundled-library overrides removed (`host_env`). A configured
  but missing family is kept (fontconfig substitutes, size preserved). `appearance/font_scale`
  scales the bases; a live change must run `fonts.reset_widget_fonts` after `setFont` **and
  re-polish** (stylesheet-resolved fonts count as explicit, so `setFont` alone leaves the status
  bar stale; clearing alone drops the QSS bold on group titles), then re-apply the explicit fonts
  (`FileDetailPanel.refresh_fonts`). The QSS pins no `font-family`/`font-size`; `QPlainTextEdit#logView`
  must match the `.ui` object name (`TestObjectNameSelectors`).
- **Tooltips wrap at display time** (`widgets/tooltips.py::TooltipWrapFilter`): Qt wraps only rich
  text, so a plain tip would stay on one line under the QSS `max-width`; the filter escapes it just
  before showing and leaves `toolTip()` plain (the contract of the "show tooltips" preference).
- **Icons**: `icon(name)` prefers the bundled SVG; `_ThemedSvgEngine` resolves `currentColor` at
  pixmap time so open windows follow a live theme switch; a pixmap copied into a `QLabel` is static
  and needs `_refresh_icons_for_theme`. Shared builders in `widgets/dialogs.py` set button icons at
  build time and `install_dialog_button_icons` is the backstop for bare boxes (an explicit icon
  always wins). Apply callers pass `accept_icon_key="dialog-ok"`; Save callers keep
  `document-save`. The app-icon SVG must keep `<svg` at the very top (gdk-pixbuf recognises it only
  within the first bytes) and `setDesktopFileName("hsync-desktop")` ties the window to its `.desktop`.
- Accessibility: severity and state are never colour-only (glyphs, text), link underline always,
  WCAG 2.2 targets (`table_row_height`, 24 px root-icon click target), keyboard-reachable
  equivalents for every context-menu action, accessible names stay plain text.
- **Platform split** (`hsync_desktop/platform_ui.py::uses_native_style`): Windows/macOS keep the native style and get only the object-name rules `themes.py::_APP_QSS`; elsewhere the palette plus `themes.py::_GENERIC_WIDGET_QSS` (any rule on a Qt widget class switches that class to the stylesheet engine). `apply_theme` returns the effective theme.
- **Linux scheme and accent**: the `generic` platform theme reports neither, so the accent is read from the host (`hsync_desktop/themes.py::_linux_desktop_accent`: GNOME `accent-color`, Plasma `kdeglobals`) and both are followed live through the portal's `SettingChanged` (`hsync_desktop/portal_appearance.py::AppearanceWatcher` → `MainWindow._on_desktop_appearance_changed`, which drops the cached accent via `themes.py::reset_system_accent`). Tests never see the host accent or surfaces (`tests/conftest.py::_no_host_desktop_colours`).
- **Linux surfaces** (`hsync_desktop/themes.py::theme_surfaces`): Qt gets no desktop colours under `generic` and libadwaita publishes none, so the backgrounds come from the identified desktop (`::_linux_desktop_surfaces`): the Plasma scheme from `kdeglobals` over Breeze's defaults (`::_kde_surfaces`; a scheme of the other brightness gives that Breeze variant), Yaru when GNOME's `gtk-theme` names it (Ubuntu), stock Adwaita otherwise; Windows/macOS use `::_NEUTRAL`. Lines, hover fills and dimmed text are derived from the surfaces in `::build_stylesheet` (text mixed into the window), never fixed greys. Dark views are darker than the cards, so a field on a card (`QGroupBox QLineEdit` …, Fusion only) is the card lifted by its text, as libadwaita fills entries; `tests/test_themes.py::TestSurfaceContrast` holds every look to WCAG.
- **Text on the accent** (`hsync_desktop/themes.py::on_accent_color`): white while it keeps 3:1 (what the desktops draw on their own accents), dark on a light accent (Windows' dark-mode accents, Breeze blue, macOS yellow). It feeds `HighlightedText`, every QSS `{on_accent}` and the Start glyph; never hard-code `#FFFFFF` on an accent fill. The Fusion `QToolTip` takes each palette's `ToolTipBase`/`ToolTipText`.
- **Translucent palette roles**: Windows 11's palette has alpha in text roles (`PlaceholderText`); a custom-painted widget that blends colours must carry alpha (`widgets/toggle_switch.py::ToggleSwitch.paintEvent`), or the colour turns solid black/white.
- **macOS conventions**: the file actions take Finder's keys (`hsync_desktop/main_window/ui.py::_file_action_shortcuts`: Return renames, ⌘⌫ trashes, ⌘I is Properties), and a Dock click shows a window hidden to the menu bar (`hsync_desktop/main.py::_install_dock_reopen`, on `applicationStateChanged`: Qt has no reopen signal).
- **No folder yet**: `FilePanel.set_setup_prompt_visible` (driven by `MainWindow._update_path_display`, never during a temporary session) lays a welcome with a primary **Set up sync…** over the empty list, so putting off the first-run wizard leaves a way back on screen. Muted labels use the `mutedHint` QSS rule, not a copied palette (a copy keeps the startup theme). The wizard opens at its default size grown once to the tallest page (`SetupWizard._fit_height_to_pages`, capped by the screen), and each page's title is its question (`wizard.heading.*`), not the stepper's step name.
- **A shown tray icon is not a reachable one** (`hsync_desktop/system_tray.py::tray_is_reachable`): `QSystemTrayIcon.isVisible` stays true with no tray host (GNOME on Wayland without AppIndicator). Close-to-tray and the tray balloon require a host; without one, closing quits (the window stays if the confirmation is declined) and notifications go through `hsync_desktop/portal_notifications.py::PortalNotifier`, which is tried first on every `platform_ui.py::uses_desktop_portal` platform. The portal is used because PySide6 cannot marshal the `uint` arguments of `org.freedesktop.Notifications.Notify`. Tests assume a host (`tests/conftest.py::_tray_host_present`).
- **Tray icon** (`hsync_desktop/system_tray.py::_make_icon`, `::_icon_state`): the app icon when linked, greyed when idle, amber/red corner badge while waiting/failing; on macOS a monochrome template mask (`hsync-mark.svg`) whose state is a shape (dimmed, ring, dot).
- **Accessible names**: `hsync_desktop/widgets/accessibility.py::label_icon_button` / `::label_line_edit` name icon-only buttons and placeholder-only fields (and Qt's clear buttons, `action.clear_text`; `FilePanel._sync_clear_button` re-labels after toggling). `tests/test_accessibility.py` fails on any unnamed button, field, combo or spin box in the main window and Settings.
- **Counted units in spin boxes** ("30 days"): `hsync_desktop/settings/form_helpers.py::set_count_unit` / `::refresh_count_units` set prefix/suffix from `hsync_desktop/i18n.py::count_affixes` (`settings.trash_retention_days`).

## Cross-repo contracts

- Events and warning vocabulary come from `hsync-common/hsync_common/protocol/events.py`
  (`WarningSource`, `WarningReason`, `ConnectionErrorCode`); log grammar and styles from
  `hsync-common/hsync_common/logger.py`; ignore semantics from `hsync-common/hsync_common/ignore.py`.
  The desktop renders; it never defines the vocabulary.
- Contracts on the client side: UI events, serving-pass markers and `sync_complete` fields
  (`hsync-client/hsync_client/sync/cycle.py::_finalize_cycle`), blocked-transfer states
  (`hsync-client/hsync_client/sync/preview.py::_emit_blocked_transfers`,
  `hsync-client/hsync_client/p2p/master_status.py::MasterSyncStatus`); the client is English-only.
- Client flag/`HSYNC_*` changes also update `hsync-wd-os5` and the man page
  (see `hsync-client/AGENTS.md`).

## See also

- [engine.md](engine.md), [settings.md](settings.md), [temporary-share.md](temporary-share.md),
  [wizard.md](wizard.md), [../data-models.md](../data-models.md), [../decisions.md](../decisions.md)
- `hsync-client/llm-wiki/modules/sync-core.md`, `hsync-client/llm-wiki/modules/p2p-mode.md`
