# HSYNC Desktop — Settings, config & CLI args

How the GUI persists user config and turns it into the binary's command line and
launch environment. The settings → CLI flag / `HSYNC_*` mapping lives in code
(`hsync_desktop/settings/cli_args.py::build_hsync_args`,
`hsync_desktop/engine/process.py::apply_settings_env`); this page keeps the rules around it.

## Map

| Component | Entry points | Role |
| --- | --- | --- |
| defaults / identity | `hsync_desktop/config.py` (`DEFAULT_*`, `SETTINGS_ORG`) | seeds `QSettings` and the dialog |
| settings factory | `hsync_desktop/app_settings.py::app_settings`, `hsync_desktop/app_settings.py::is_p2p_enabled` | the `QSettings` factory (imports no widgets, so no cycles) and the only reader of `p2p/enabled` |
| dialog | `hsync_desktop/settings/dialog.py::SettingsDialog` | pages: sync, connection, General, Advanced, chosen from a sidebar (below); one area writer per area (`_persist_*`) |
| instant apply | `hsync_desktop/settings/instant_apply.py::SettingsApplier`, `hsync_desktop/settings/instant_apply.py::FieldSpec`, `hsync_desktop/settings/dialog.py::SettingsDialog._build_apply_table` | the one table of commit triggers, validators and error reporting |
| tab build / layout | `hsync_desktop/settings/tab_builders.py`, `hsync_desktop/settings/tab_layout.py`, `hsync_desktop/settings/tab_indices.py`, `hsync_desktop/settings/tab_translations.py`, `hsync_desktop/settings/form_helpers.py` | builders create widgets only; `reorganize_*` place them into group boxes |
| text / validation | `hsync_desktop/settings/text_format.py::format_csv`, `hsync_desktop/widgets/validation.py::set_field_error`, `hsync_desktop/settings/validators.py::validate_sync_folder` | canonical text, inline errors, folder checks (shared with the wizard) |
| credential prompts | `hsync_desktop/settings/credential_dialogs.py::ApiKeyDialog`, `hsync_desktop/settings/credential_dialogs.py::P2PKeyDialog`, `hsync_desktop/settings/credential_dialogs.py::GroupKeyDialog` | secret entry and group-key display |
| `.hsyncignore` editor | `hsync_desktop/settings/hsyncignore_dialog.py::HsyncIgnoreEditorDialog`, `hsync_desktop/settings/ignore_rules.py::read_rules` | edit + preview exclusions; atomic write; refuses to save over an unreadable file |
| reset sync state | `hsync_desktop/settings/reset_state_dialog.py::ResetStateDialog` → `hsync_desktop/main_window/start.py::StartMixin._reset_sync_state` | the dialog only confirms and closes; the window runs the client command |
| CLI translation | `hsync_desktop/settings/cli_args.py::build_hsync_args`, `hsync_desktop/settings/cli_args.py::build_selection_args`, `hsync_desktop/settings/cli_args.py::_relative_subdir` | QSettings → argv |
| launch env | `hsync_desktop/engine/process.py::apply_settings_env` | env-only settings (called from `HsyncEngine.start`) |
| secrets | `hsync_desktop/crypto.py::store_secret`, `hsync_desktop/crypto.py::load_secret` | credential store only; no store → `CredentialStoreUnavailable` |
| autostart | `hsync_desktop/autostart.py::is_enabled`, `hsync_desktop/autostart.py::set_enabled` | launch at login |
| i18n | `hsync_desktop/i18n.py::tr`, `hsync_desktop/i18n.py::set_language` | localisation |
| named shares | `hsync_desktop/shares/store.py::ShareStore`, `hsync_desktop/shares/keys.py::SHARE_KEYS` | multi-share store over the flat keys |
| probes | `hsync_desktop/engine/probes.py`, `hsync_desktop/engine/endpoints.py`, `hsync_desktop/engine/async_probe.py::AsyncProbe` | reachability checks shared with the wizard ([engine.md](engine.md)) |

## Invariants & gotchas

### Defaults and the key table
- Values shared with the CLI engine are **aliases** of `hsync-common/hsync_common/defaults.py` (delta floors derive from `hsync-common/hsync_common/constants.py::DELTA_MIN_FILE_SIZE`); never write them back as literals. `tests/test_defaults_parity.py` fails if one is.
- `p2p/enabled` (direct vs server mode) is read only through `hsync_desktop/app_settings.py::is_p2p_enabled`, the single place that states the default, so the dialog toggle, the emitted subcommand and the `main_window/` gates always agree. Share profiles fall back to the same default.
- Any flag `build_hsync_args` emits must exist in the client (`tests/test_cli_args_p2p.py::TestClientCapabilitiesParity` checks against the client help). A new flag or `HSYNC_*` variable also updates `hsync-wd-os5` (see the root `AGENTS.md`).
- Values equal to the client default are omitted so the engine keeps its own behaviour; deletion thresholds are always clamped and emitted. Stored values are clamped to the shared bounds so the GUI never emits a value the CLI rejects.
- The periodic full check is always emitted (`-i`, `0` included): an absent flag would mean the client default, so the flag carries the intent both ways (`hsync_desktop/settings/cli_args.py::_append_timing_args`).
- One-shot is the `sync/continuous` setting → `--once`; Simulation Mode (`hsync_desktop/settings/cli_args.py::is_simulation_mode`) also forces `--once`, so a preview run cannot become a real sync via a later `SYNC` command.
- Env-only settings (NTP hosts, rendezvous endpoints, UPnP, trust policies, peer-download caps) are **not** handled in `cli_args.py`; `apply_settings_env` inserts them and overwrites any ambient value (the GUI setting wins). The rendezvous transport is the exception: it is a `p2p` subcommand flag (`hsync_desktop/settings/cli_args.py::_append_p2p_args`).
- Trust policies are always sent explicitly (the GUI cannot answer the client's terminal prompt); a stored legacy value is normalised by `hsync_desktop/config.py::normalize_trust_value`. The pins live in the client's known-hosts stores, edited through `TrustedKeysDialog` or the `hsync_desktop/main_window/trust.py::TrustMixin._ensure_trust` pre-flight — never a GUI setting.
- `--group` is emitted only when `p2p/group` is non-empty: an emptied field means the client's no-group partition (a strict partition key, not a wildcard). Only a *missing* key or an invalid value falls back to `DEFAULT_GROUP`, so deleting the name is honoured.
- `--subdir` is **bucket-relative**: the filter goes through `_relative_subdir`, never `_validate_path` (that would absolutise it and match nothing). A non-empty value that cannot be bucket-relative raises (fail closed: never widen to the whole bucket); the dialog blocks it on edit.
- Secrets never reach argv or settings in plaintext: they travel through engine pipe FDs (see [engine.md](engine.md)).
- The trash is a switch (`--no-trash`) plus a window of 1..3650 days, so the GUI never emits the client's `--trash-retention 0`.
- Bandwidth caps have two entry points (Advanced page and `hsync_desktop/bandwidth_dialog.py::BandwidthDialog`) sharing the same keys; `0` = unlimited; the dialog also applies live via `HsyncEngine.set_bandwidth`.
- Deletion policy: only `keep` → `propagate` can destroy data, so only that transition is confirmed (and restored on "No"). Vocabulary is `hsync-common/hsync_common/defaults.py::DELETION_POLICIES`.

### Instant apply
- The dialog has no OK/Apply/Cancel: every field commits on its own trigger (`IMMEDIATE`, `EDITING`, `TYPING`); half-typed folder/share/server values commit on leaving the field so they never rescan or probe a name being typed.
- A secret commits only on `EDITING`: each commit is a credential-store write. `SettingsDialog.done` calls `SettingsApplier.flush` first (the title bar destroys widgets without `editingFinished`); unchanged `EDITING` fields are skipped so closing an untouched window writes nothing.
- A value that cannot be applied is **never stored** and is reported inline under its row; the field keeps what the user typed. No modal veto.
- Text is canonicalised before validation and storage (`hsync_desktop/settings/text_format.py::format_text` / `::format_csv`); the live list variant keeps one trailing comma so the next entry is not glued to the previous one.
- `SettingsDialog.settings_applied` (with an area) drives `StartMixin._on_settings_applied` live while the modal is open.
- Programmatic `setChecked` fixes deliberately leave toggle signals connected: `ToggleSwitch` paints from a `toggled`-driven animation, so `blockSignals` freezes it painted ON while unchecked and loops the prompt (`tests/test_settings_dialog_warnings.py::TestPreferMasterLiveWarning`).
- Prompts bound to a signal are connected **after** `load()` (prefer-master direction check, `verbose` panel hint) so restoring saved state never warns.
- "Save" labelling stays only where persisting *is* the operation: credential prompts, trusted-keys Add dialogs, the `.hsyncignore` editor.

### Layout and form rules
- Builders only create widgets; `reorganize_*` in `tab_layout.py` lay them out. `finalize_size` runs **after** `_apply_advanced_visibility`; the dialog is resizable, clamped to 90% of the available screen, never shrunk when maximised or user-resized.
- **Sidebar navigation** (`hsync_desktop/settings/tab_builders.py::install_sidebar`, `hsync_desktop/widgets/sidebar_pages.py::SidebarPages`): the `.ui` still declares a `QTabWidget`; its pages move at load into `SidebarPages`, which keeps the `QTabWidget` subset the dialog uses, so `dlg._tabs` and `tab_indices.py` indices are unchanged. Two non-selectable headings (`tab_builders.py::SECTION_TITLE_KEYS`): **Share** (Sync, Connection, Advanced; the keys under `shares/keys.py::SHARE_PREFIXES`) and **Application** (General), so list order differs from page indices.
- One bounded content column per page (`hsync_desktop/settings/tab_layout.py::_CenteredColumn`); the cap is hard and rows adapt (captions wrap, action buttons trailing-align in a spanning `form_helpers.py::_ActionRow`, pairs stack). The only thing the measure follows is an action button wider than it (`tab_builders.py::fit_column_width`); its width counts every enclosing margin (`tab_builders.py::_horizontal_insets`, native group-box frame included), and the column's height is the content's height for its real width (`_CenteredColumn._child_height`), not its size hint. Rationale: [decisions.md](../decisions.md).
- Action rows use the single-widget `addRow(widget)` overload (`addRow("", w)` confines it to the field column and clips buttons) and are rebuilt in `reorganize_*` from the buttons, not captured via `btn.parent()`.
- Group titles pass through `hsync_desktop/widgets/text.py::escape_mnemonics` so `&` in "Share & Path" is shown, not consumed as a mnemonic ([ui.md](ui.md)).
- No page opens with a purpose line; connection-page option sentences come from `_mode_line` and are excluded from label graying (`_connection_hint_labels`). Every locale must satisfy `tests/test_locales.py::TestModeOptionSentences`.
- Page positions are named constants (`hsync_desktop/settings/tab_indices.py::_ADVANCED_TAB_INDEX` and siblings); use them, never literals. `set_current_tab` falls back to the first visible page.
- **Standard vs advanced**: `ui/show_advanced` (default off) only changes visibility (Advanced page, advanced groups, in-place rows via `form_helpers.py::add_advanced_row`); advanced values are preserved. The Clock group is the one conditional section (`SettingsDialog._refresh_clock_group`).
- The remote bucket is shown first, as **Share name**, before the local folder, so the user names the share before choosing where it lands.
- Captions carry no trailing colon; alignment and field growth are left to the Qt style hints. Switches draw at the trailing edge of the field column (`tab_builders.py::align_toggles_trailing` → `hsync_desktop/widgets/toggle_switch.py::ToggleSwitch.set_trailing`; only the drawn switch is hit). Section look: Fusion `QGroupBox` rule in `themes.py::_GENERIC_WIDGET_QSS`; Windows/macOS keep the native group box and only a font-only `QGroupBox` rule in `_APP_QSS` bolds the title (any box property would switch it to the stylesheet style).
- Notification categories are driven by `hsync_desktop/config.py::NOTIFICATION_CATEGORIES`; the master switch gates each category row; a custom-painted switch must draw its disabled state (`ToggleSwitch.paintEvent`).
- `hsync_desktop/themes.py::apply_theme` takes the raw preference and returns the effective theme: on Windows/macOS it asks the native style for the scheme and installs only the app's own rules (`_APP_QSS`); elsewhere it installs the palette and full Fusion stylesheet (`hsync_desktop/platform_ui.py::uses_native_style`). Theme `system` resolves through `themes.py::detect_system_theme` (Qt first; the frozen Linux build forces `QT_QPA_PLATFORMTHEME=generic`, so detection falls back to host settings); `MainWindow._on_system_color_scheme_changed` re-applies live only while the preference is `system`. The font scale is applied once to the resolved bases (`hsync_desktop/fonts.py::resolve_system_fonts`).

### Connection mode page
- `SettingsDialog._apply_connection_mode` is the **single place** that decides the page: it shows the selected mode's section, hides the other (values kept) and composes three enable axes — selected mode, running sync (`_connection_active`), capability gates (`_unsupported_widgets`). Persisted as `p2p/enabled`.
- Validation follows the selection per field; a value in the hidden half is stored as is and validated when that mode is selected. Without the `p2p` subcommand the direct option is disabled and server mode selected.
- Server address accepts `host`, `host:port`, IPv6 or a URL and is normalised by `hsync_desktop/engine/endpoints.py::normalize_server_endpoint` (shared with the wizard); a default-port field also reaches a 443 reverse proxy via `hsync-common/hsync_common/endpoint.py::server_fallback_url` in both client startup and the Test Connection probe.
- Rendezvous ("Search server") endpoints use the same grammar as the client's `HSYNC_RENDEZVOUS_SERVER_ENDPOINTS` validator (`hsync_common.endpoint.normalize_bare_endpoint`). Empty = mDNS only. The trust combo and manage-keys buttons follow the panel gating (off in server mode and while syncing); the server panel has its own twin button so gates are independent.
- NTP hosts are env-driven (`HSYNC_NTP_HOSTS`); empty means no public time servers. The child reads it at launch only, so `HsyncEngine.ntp_hosts_applied` + `SettingsDialog._refresh_ntp_restart_note` show a restart note, and the field stays editable during a sync (`_live_editable_widgets`).
- Group name validation delegates to `hsync-common/hsync_common/path_validation.py::is_valid_group_name` so the GUI and CLI accept the same names.

### Gating and inert controls
- **Capability gating (§8)**: a control is disabled and unchecked, with `tip.capability_unsupported`, when the probed `CapabilitiesDoc` (`hsync_desktop/engine/cli.py::get_binary_capabilities`) lacks its CLI option. Engine knobs gate on the union of the subcommands' options; the three peer-role opt-outs are p2p-only and the serving caps follow the serving flag. Never sniff `--help`/version strings.
- **While syncing** (`SettingsDialog.set_connection_active`): the connection, sync and Advanced fields and the `.hsyncignore`/reset buttons are disabled with a banner; General stays live. The only exception is `ntp_hosts` (above).
- **Inert controls** (`SettingsDialog._refresh_dependent_controls`): Simulation Mode greys `auto_apply`, the trash and the mass-deletion guard; `deletion_policy = keep` greys the trash and the guard (every deletion path refuses under `keep`: watcher, reconcile, `hsync-client/hsync_client/sync/event_dispatch.py::_apply_delete`, and a peer `DELETE` answered `409` by `hsync-client/hsync_client/p2p/endpoints/endpoints.py::P2PEndpointMixin.do_DELETE`). It only tightens (never re-enables what the sync lock or capability gates disabled), keeps saved values and returns early while a sync runs. Sync directions do not make them inert.
- **Prefer-master gate**: `--prefer-master` applies only to bidirectional, direct mode. `SettingsDialog._prefer_master_conflict` needs all three conditions; two live checks (`_on_sync_direction_changed`, `_on_prefer_master_toggled`) prompt, and "No" keeps the selection. There is no save-time gate.

### Share check, probes, trust
- A share a server must confirm is checked **after** its name is stored (`_commit_connection` → `_start_share_check`), only when a field in `_connection_signature` changed, so other preferences never touch the network.
- A share is **never created implicitly** (the client's first listing 404s for a missing bucket, and a typo would create an empty share); the user triggers `hsync_desktop/engine/share_access.py::provision_share_bucket` (409 counts as success).
- The authenticated probe resolves connection trust before sending the API key (`hsync_desktop/engine/server_trust_probe.py::resolve_bucket_trust`): `auto` confines an untrusted first sighting to the presented certificate, `ask`/`strict` require a saved pin, a changed fingerprint is always refused; a pin is written only after the check passed. The key never travels over an unverified connection.
- Test Connection probes run on `AsyncProbe`, never the UI thread; enable state is recomputed from gates (`_restore_test_buttons`), never blindly re-enabled; `done` drops a pending probe. Under `auto`, `SettingsDialog._server_probe_outcome` retries with `hsync-common/hsync_common/tls_context.py::unverified_ssl_context` on chain failure — it sends no credentials, and ADR-0051 makes the sync pin on first use.
- The wizard and Settings share the endpoint grammar, probes and folder validation; `hsync_desktop/settings/validators.py::protected_system_roots` is platform-aware (a warning, never a block). The wizard writes a subset of keys ([wizard.md](wizard.md)).
- Reset sync state is gated on `supports_subcommand(doc, "state")`; the dialog's default button is Cancel (destructive action never on Enter); it never touches files, settings, secrets or identity.

### Secrets (`hsync_desktop/crypto.py`)
- The OS credential store (`keyring`) is **mandatory**; `QSettings` keeps only a `keyring::` reference. `store_secret` writes through `hsync_desktop/crypto.py::put_credential`, which reads the entry back; with no working store it raises `CredentialStoreUnavailable`, the previous value is kept and every saving surface (settings dialog, credential prompts, wizard finish) shows `hsync_desktop/credential_store_ui.py::warn_credential_store_unavailable`. Area writers store their secret last, so the area's other keys still save; `apply_draft` stores it first, so a refusal never half-applies a setup.
- `load_secret`/`resolve_secret` resolve only a reference; any other value, a dangling reference or an unreadable store yields the default, so the field is offered for re-entry instead of failing to load.
- The p2p secret is a password or a raw group key (`p2p/key_mode`); `hsync_desktop/engine/process.py::p2p_secret_mode` normalises it (shorter than `MIN_GROUP_KEY_CHARS` cannot be raw) the same way at save and at engine start.
- A protected search server derives bucket tokens from the group key (`hsync_desktop/settings/credential_dialogs.py::resolve_group_key`); **Show group key…** exists only while a search server is set and shows the line as one masked secret. Changing the password while a search server is set triggers a one-per-session reminder (`_confirm_rdv_key_update`).

### Autostart
- A desktop-only preference (no client flag). `autostart.is_enabled` validates the *stored* command, not only the file's existence: a channel switch (snap ↔ `.deb`) leaves a stale launcher, which is rewritten. The on-disk entry is the source of truth; QSettings mirrors it. On `OSError` the dialog warns, restores the toggle and persists nothing; unsupported platforms disable the toggle. `--minimized` starts hidden only when a tray exists (`hsync_desktop/main.py::_should_start_minimized`).
- `hsync_desktop/autostart.py::_launch_command` resolves the launcher (`$APPIMAGE` → frozen executable → `PATH` launcher → `python -m`); `_autostart_command` requires an absolute path for the *target* platform and no control characters; a relative `XDG_CONFIG_HOME` is ignored.

### i18n
- Every user-facing string exists in all `hsync_desktop/locales/*.py`. `appearance/language` has one writer, `hsync_desktop/i18n.py::set_language`; `auto` follows the system locale each launch, Qt first, a `C`/`POSIX` locale counting as no choice (see [decisions.md](../decisions.md)). Auto-entry label and rebuilds come from one helper (`hsync_desktop/i18n.py::auto_entry_label`) so they cannot drift. Guarded by `tests/test_i18n.py::TestAutoLanguage`.

## Named shares (multi-share)

The flat `QSettings` keys stay the **active projection** (the live config), so `build_hsync_args` and every reader are unchanged; `hsync_desktop/shares/store.py::ShareStore` keeps named shares on top and swaps the projection on switch.

- **Key set**: `hsync_desktop/shares/keys.py::SHARE_KEYS` is the typed registry (type required — the INI backend returns strings and `"false"` would be truthy); global keys (`appearance/*`, `ui/*`, `binary/*`, `window/*`, `output/verbose|quiet`) are never per share. `SHARE_PREFIXES` bounds what `apply` may write, so a hand-edited blob cannot clobber a global. Secrets are scoped per share in the credential store (`ShareStore._scope_secrets`) and withdrawn on delete.
- **Storage**: one versioned blob (`hsync_desktop/shares/model.py::ShareBook`, `BOOK_KEY`); an unreadable or unknown-version blob is moved aside and migration re-runs. An existing install becomes share #1; a fresh install stays empty until the first configuration.
- **Snapshot/apply**: `ShareStore.apply` **removes every `SHARE_KEYS` entry first**, so a value the target does not set cannot leak. The flat keys are the live truth: refreshed at startup, on every settings/wizard apply and before every switch/quit, so a crash never loses edits.
- **Naming**: `name` is a free label; `sync/bucket` is the stable id. Renaming never changes the bucket; only an explicit Settings edit does.
- **One folder, one share**: the client takes a per-directory instance lock (`hsync-client/hsync_client/runtime/identity.py::InstanceLock`) and a per-folder state DB (`hsync-client/hsync_client/state/backend.py::resolve_bucket_folder`). `ShareStore.folder_in_use` is enforced at create/duplicate (`hsync_desktop/main_window/shares.py::SharesMixin._create_share`), the Settings folder edit (scoped to a changed field), the wizard (`hsync_desktop/wizard/validation.py::validate_folder`, re-checked in `SetupWizard._finish`) and, last, `ShareStore.snapshot_active`, which never adopts a claimed `path/local` and reports it in the log, never a dialog.
- **One Direct-mode share per bucket**: the direct-mode client identity is the device, so two such shares on a PC would act as one peer (no discovery, mutual session eviction). `ShareStore.p2p_bucket_in_use` (server-mode shares never count) is enforced in `SharesMixin._new_share_bucket_taken`, `SettingsDialog._validate_p2p_bucket` (bucket field and mode switch) and `hsync_desktop/wizard/validation.py::validate_share_owner`.
- **Delete** drops configuration only, never files; the optional local-state reset runs **before** the record is removed so a failed reset stays retryable; the neighbour passed as `next_active` is activated.
- `hsync_desktop/shares/store.py::ShareStore.rendezvous_endpoints` lists every discovery endpoint in use by a Direct-mode configuration (active first; server-mode leftovers skipped). `hsync_desktop/widgets/rendezvous_suggestions.py::RendezvousSuggestions` appends the trusted ones (`hsync trust rendezvous-server list`, off the UI thread: the trust store is the client's) and feeds the temporary-share reach step ([temporary-share.md](temporary-share.md)), the Settings field and the setup wizard's connection page (`::add_rendezvous_suggestions`). Tests never list the real store: `tests/conftest.py::_no_trusted_rendezvous`.

## Cross-repo contracts
- Flags and `HSYNC_*` names are owned by `hsync-client` ([cli-config.md](../../../hsync-client/llm-wiki/modules/cli-config.md)); shared defaults/vocabularies by `hsync-common`; a change also updates `hsync-wd-os5`.
- End-user documentation of every field is `docs/settings-<page>.md` (hub: `docs/configuration.md`).

## See also
[ui.md](ui.md), [engine.md](engine.md), [wizard.md](wizard.md), [temporary-share.md](temporary-share.md), [decisions.md](../decisions.md)
