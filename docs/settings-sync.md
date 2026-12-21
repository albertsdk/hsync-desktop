# The Sync settings

The **Sync** page holds the shared folder and how it is synchronized. It is the
same in Direct mode and in Server mode, so you fill it once.

Open it with **Settings → Sync** (from the menu bar or the tray menu). Every
change is stored as you make it; a run that is already in progress keeps the
values it started with, because settings are read when a sync starts. While a sync runs, the controls that
would change the connection are disabled. Every field also has a tooltip — if
you see none, turn **Show tooltips** on in **General**.

This page follows the page in the order the groups appear: **Share & Path**,
**Sync Mode**, **What to sync** and **Trash**. Two more groups — **Timing &
Intervals** and **Transfers** — appear only when **Show advanced options** is on
in **General**.

<img src="assets/screens/05-settings-sync.png" alt="Settings, Sync page" width="640">

## Share & Path

<img src="assets/screens/05a-sync-share-path.png" alt="Settings, Sync page: Share & Path" width="616" style="background: #f0f0f0;">

- **Share name** — the name of the folder as the other devices and the server
  see it. Devices that sync the same folder must use the **same share name**
  (and, in Direct mode, the same group name). In Server mode it is the share on
  the server; changing it never changes your API key. Leave it as it is unless
  you are creating a new share — see [Managing multiple shares](shares.md).
- **Local folder** — the folder on this computer; pick it with **Browse**. One
  folder belongs to one share, so a folder another share already uses is
  refused. See [one folder per share](shares.md#one-folder-per-share).

## Sync Mode

<img src="assets/screens/05b-sync-mode.png" alt="Settings, Sync page: Sync Mode" width="616" style="background: #f0f0f0;">

- **Sync direction** — `Keep aligned (Send & Receive)`, `Send only (to other
  devices)` or `Receive only (from other devices)`. Pick `Keep aligned` when both
  sides change files. See [Choose your sync direction](choose-sync-direction.md).
- **Deletions** — `Apply deletions` keeps this device aligned: a
  file deleted on one device is deleted on the others. `Never delete files on
  this device` never deletes here and never applies a deletion from elsewhere, so
  the folder only grows. While it is active the window shows a **Deletions kept**
  badge. Switching back asks for confirmation first — see
  [Choose what happens to deleted files](choose-deletion-policy.md).
- **Watch for changes (continuous)** — keep syncing as files change instead of
  only when you press **Start**. Turn it off if a run should start only on
  request.
- **Auto-sync on startup** — start a run when the app launches. It is off by
  default and never enabled for you. A startup run that could delete local files,
  or whose plan contains deletions, stops and warns instead of running: press
  **Start** or **Compare** to review the plan.

When **Show advanced options** is on, two more rows appear here:

- **Apply changes that delete nothing** — on by default. The plan is applied
  without the confirmation dialog when it only transfers or renames files. A plan
  that deletes anything still asks, and the first plan of the installation is
  always shown; **Compare** always shows the plan too.
- **Simulation Mode** — every run only shows the preview: nothing is transferred
  or deleted, and the window shows a **Simulation — no changes** badge. Useful to
  see what a change would do before trusting it. While it is on, the options that
  only matter when a plan is applied — **Apply changes that delete nothing**, the
  **Trash** section below and the mass-deletion guard on the Advanced page — are
  greyed out with a note saying why; their saved values are kept and apply again
  as soon as Simulation Mode is off.

## What to sync

<img src="assets/screens/05e-sync-what-to-sync.png" alt="Settings, Sync page: What to sync" width="616" style="background: #f0f0f0;">

This group decides *which files* the folder syncs.

- **Sync only a specific subfolder** — restrict the sync to one subfolder of the
  local folder. Leave it empty to sync the whole folder.
- **Ignore on this device only** — gitignore-style patterns this computer skips,
  in addition to the folder's `.hsyncignore`. They are kept in the app settings
  and never reach the other devices. Entries are comma-separated; spaces around an
  entry are removed and blank entries are dropped when the field is saved.
- **Shared ignore rules…** — edit the folder's `.hsyncignore`. The file is synced
  with the folder, so every device applies its rules. The syntax and the common
  cases are in [Ignore files you do not want to sync](ignore-rules.md).

## Trash

<img src="assets/screens/05f-sync-trash.png" alt="Settings, Sync page: Trash" width="616" style="background: #f0f0f0;">

Whether a deletion this device applies keeps its bytes, so **Sync → Trash…** can
put them back. With **Deletions** set to *Never delete files on this device*,
nothing is ever deleted here, so this whole section — and the mass-deletion guard
on the Advanced page — is greyed out with a note saying why; the saved values are
kept for when deletions are allowed again.

- **Keep deleted files in the local trash** — on by default. With it off, an
  applied deletion unlinks the file and the plan warns that it cannot be undone;
  until you save it, the client's own `HSYNC_TRASH_ENABLED` decides.
- **Restore window** — how many days such a deletion stays restorable (default
  30 days, one day to ten years; the spin is disabled while the switch is off).
  The value is passed to the engine as `--trash-retention` once you save it;
  turning the trash off is `--no-trash`, so the dialog never emits a `0` the
  client would read as "keep until the size limit evicts".
- **Trash size limit** — how much disk the trash may use in total. `Auto`
  (the default) hands the cap back to the client, which keeps a share of the
  filesystem hosting the trash with a floor. The value is passed to the engine as
  `--trash-max-size NGB` once you save it; until then `HSYNC_TRASH_MAX_SIZE`/the
  derived cap applies.

## Timing & Intervals

This group appears only when **Show advanced options** is on in **General**.

<img src="assets/screens/05c-sync-timing.png" alt="Settings, Sync page: Timing & Intervals" width="616" style="background: #f0f0f0;">

The defaults suit a normal desktop; change these only when a specific problem
tells you to.

- **Periodic full check** — run a complete check every N seconds. Enabled by
  default at 5 minutes, the same default the CLI uses, so the field never claims
  a state the engine does not honour; `Disabled` really stops the check (any
  other value must be at least 20 s). A full check catches what a file watcher
  cannot see, at the cost of one scan, and it never runs on top of a transfer
  already in progress.
- **Wait before retry** — how long to wait before retrying a failed transfer
  (minimum 5 s).
- **Wait for file to settle** — ignore a file for this long while it is still
  being written, so a half-written file is not transferred. `Auto` lets the
  engine decide.
- **Maximum wait** — upper bound for the settle and timing waits (default 120 s,
  minimum 60 s).

## Transfers

This group appears only when **Show advanced options** is on in **General**.

<img src="assets/screens/05d-sync-advanced.png" alt="Settings, Sync page: Transfers" width="616" style="background: #f0f0f0;">

- **Min free disk space** — refuse transfers that would leave less free space
  than this. `Disabled` turns the check off.
- **Max inbound file size** — refuse files larger than this.
- **Enable compression** — compress the transfer stream. Turn it off when the
  files are already compressed (photos, videos, archives) and the CPU cost is not
  worth it.

## Where to go next

- [The Connection settings](settings-connection.md) — how this device reaches
  the others.
- [Key concepts](concepts.md) — share, primary, search server, conflict copy.
- [Configuration](configuration.md) — the four pages and where settings are kept.
