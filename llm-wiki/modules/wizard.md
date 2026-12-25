# HSYNC Desktop — Setup wizard

Guided, re-runnable configuration assistant (desktop-only). It configures a
**subset** of QSettings from four use-case choices; the Shares window stays the
full reference and the only place for advanced options.

## Map

| Component | Entry points | Role |
| --- | --- | --- |
| Shell | `hsync_desktop/wizard/dialog.py::SetupWizard`, `hsync_desktop/wizard/stepper.py::StepIndicator` | `QDialog` + stacked pages; owns validation, the draft and the result (`applied`, `start_requested`) |
| Pages | `hsync_desktop/wizard/pages/base.py::WizardPage`, `pages/mode.py::ModePage`, `pages/folder.py::FolderPage`, `pages/connection.py::ConnectionPage`, `pages/review.py::ReviewPage`, `pages/success.py::SuccessPage` | Purpose → Folder → Connection → Review → Success (all under `hsync_desktop/wizard/`) |
| Model | `hsync_desktop/wizard/model.py::WizardMode`, `::profile_for`, `::infer_mode_from_settings`, `::resolve_mode`, `::is_configured`, `::WizardDraft` | per-mode defaults, inference on re-run, draft persistence |
| Validation | `hsync_desktop/wizard/validation.py::validate_folder`, `::validate_connection`, `::validate_share_owner` | `Issue(level, code, field)`; codes map to messages via `hsync_desktop/wizard/messages.py::issue_message` |
| Apply | `hsync_desktop/wizard/apply.py::apply_draft` | writes only the wizard's keys and pins confirmed certificates |
| Probes | `hsync_desktop/engine/async_probe.py::AsyncProbe`, `hsync_desktop/engine/probes.py::probe_server_bucket_access`, `hsync_desktop/engine/server_trust_probe.py::resolve_bucket_trust` | blocking probes off the UI thread |
| Entry glue | `hsync_desktop/main_window/start.py::StartMixin._open_setup_wizard`, `::maybe_show_setup_wizard` | launch, stop-sync prompt, apply |

Entry points: menu bar and tray "Setup wizard", the unconfigured-folder
placeholder (`hsync_desktop/main_window/shares.py::SharesMixin._on_share_name_clicked`) and the first run.

## Invariants & gotchas

### Entry and flow
- **First-run overlay is hidden before the wizard opens**: `hsync_desktop/splash_screen.py::SplashScreen.closeEvent` hides the always-on-top overlay *before* emitting `finished`, because the slot opens the modal wizard with `exec()` and would otherwise be covered.
- `_open_setup_wizard` stops a running sync (with a prompt) first, keeps a single instance, and runs "Start syncing" only after the dialog closes so normal pre-flight dialogs stay on the main window.
- **Footer**: *Do this later* only while unconfigured (`hsync_desktop/wizard/model.py::is_configured`, the same `path/local` predicate as the first-run prompt); *Skip* only on Connection.
- The success screen is a destination, not a step: subtitle and step index are hidden.
- **Mode resolution is Qt-free and shared** (`hsync_desktop/wizard/model.py::resolve_mode`): both Confirm gating and the returned mode use it so they cannot disagree. "Help me choose" never hides questions, it disables those that do not apply, so all four modes stay reachable.
- **No mode is preselected on a fresh run**; a configured re-run prefills the mode from `infer_mode_from_settings`. The Temporary sharing card is an action, not a `WizardMode`: `SetupWizard` closes **without saving a draft** and the window opens the create wizard with `back_to_setup=True` so Back returns to a fresh setup wizard. It is disabled with a capability reason when the client probe fails.

### Defaults and automation
- **The wizard only recommends continuous behaviour**: `WizardDraft.auto_sync` starts from `hsync_desktop/config.py::DEFAULT_AUTO_SYNC` and neither mode defaults nor skip turn it on — a startup run begins with no user action, so it stays an explicit choice. `sync/auto_apply` is not part of the draft; a fresh install takes `DEFAULT_AUTO_APPLY` (see [ui.md](ui.md)).
- Derived names (`wizard/defaults.py::default_share_name`, `generate_group_name`, `generate_password`) are sanitised to always pass the client's bucket/group grammars.
- **Device name** (`hsync_desktop/widgets/device_name.py::DeviceNameEdit`, shared with Preferences): opens with the host name and takes the client's answer from an `AsyncCall` unless the user is already typing. Only a typed name (`WizardDraft.device_name_edited`) is saved, and a refused save never blocks Finish.
- The p2p "receive only" switch resolves to `direction = "download-only"`, the value Settings shows as Receive only.
- The rendezvous transport is stored in the draft and persisted to `p2p/rendezvous_transport`, so Settings, wizard and `--rendezvous-transport` agree.

### Draft persistence
The draft is saved under `wizard/*` (secrets in the OS credential store via `hsync_desktop/crypto.py`; a refused draft secret is left out and logged, and the final apply reports the unusable store), debounced; resume restores the last step; a version bump discards a stale draft; on finish the draft is cleared and `wizard/completed`/`wizard/version` set.

### Validation and probes
- **Resumed drafts re-validate at Finish**: a draft can reach Review without passing earlier steps, so `SetupWizard._finish` re-checks `validate_folder` (one folder per share → `folder_in_use`, via the window's `folder_in_use` predicate) and `validate_share_owner` (one Direct-mode share per bucket → `share_in_use`).
- **Stale results never apply**: editing a test's fields clears its result *and* captured fingerprint so a stale trust pin is never applied; `_set_step` reloads pages on entry so Review reflects the current draft.
- **Health before bucket** (`probe_server_bucket_access`): a dead server is never reported as a missing share. A 404 is a blocker in both modes — the first upload never creates the share — so the page offers `create_server_share` (`engine/probes.py::create_server_bucket`) instead of promising implicit creation.
- **Server trust is resolved, never bypassed**: the "trust this certificate" switch selects `auto` (ADR-0036: an existing pin is enforced, a changed one refused, a self-signed first sighting confined to the presented certificate), its absence `chain`. A changed certificate sends nothing, so the API key never travels over an unverified context.
- **Pin what was verified**: a successful test keeps the observed fingerprint (`ConnectionPage._server_fingerprint`) and `apply_draft` pins exactly that, instead of reading a second handshake. A failed pin blocks Finish unless the user skips it.
- **Trust policy stored is `ask`, never `strict`/`accept-new`**: the "Require the saved identity" option writes the fingerprint to the client's known-hosts store; "Ask on first use" leaves the first-start pre-flight (`hsync_desktop/main_window/trust.py`) to confirm. The server probe resolves `auto` only to verify and never writes the store.
- **Input restriction** blocks disallowed characters on share name/group (`wizard/widgets.py::char_class_validator`); structural rules stay in on-Continue validation.

### Layout gotchas
- **Pages live in a frame-less `QScrollArea`** (`SetupWizard._stack_scroll`) so a page never shrinks below its `minimumSizeHint`; the stack scroll is the *only* scrollbar (`ReviewPage` has none of its own).
- **Wrapped labels report one line as their minimum height**: cards pin it to `heightForWidth` (`hsync_desktop/wizard/widgets.py::_sync_wrapped_label_height`) so short windows cannot clip descriptions; `ActionCard` sizing includes its inner layout because its `QPushButton` base ignores it.
- Selection state of mode cards is a dynamic `selected` property drawn by `themes.py`, not the radio dot alone. Both card kinds share one look (`QPushButton#actionCard` / `QFrame#radioCard` in `hsync_desktop/themes.py::_APP_QSS`); only the action card's chevron says it opens a flow. **Help me choose** is a left-aligned button, not a full-width bar.
- Connection field labels share one fixed column width (`ConnectionPage._align_labels`) so share name, mode fields and automation rows align.

## Cross-repo contracts

Consumes the client's trust subcommands through `hsync_desktop/engine/cli.py` (`add_server_trust`, `add_rendezvous_trust`) and the server REST health/bucket endpoints owned by `hsync-server`; never writes trust stores directly.

## Tests

`tests/test_wizard_model.py`, `test_wizard_validation.py`, `test_wizard_apply.py`, `test_wizard_probes.py`, `test_wizard_ui.py`.

## See also

[engine.md](engine.md), [settings.md](settings.md), [temporary-share.md](temporary-share.md), [ui.md](ui.md)
