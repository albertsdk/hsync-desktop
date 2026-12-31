# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Device name**: a readable name other devices show for this computer, prefilled
  with the host name in the wizard's Connection step and editable in
  **Preferences → General**. Renaming while a sync runs offers a restart.
- The group's devices, notifications, warnings, trust and pairing dialogs and the
  trusted-devices table show device names. Trust dialogs also show the full device
  ID and fingerprint, which alone identify a device.
- **Early transfer of large files** in the share's **Advanced** settings (off by
  default): when possible, large files are transferred while they are still being
  written. Enable it on every device that should send or receive files early.

### Changed

- Temporary sharing requires a client that supports `--device-name`.
- **Settings** lists its pages in a sidebar, grouped under **Share** (Sync,
  Connection, Advanced) and **Application** (General); sections are cards under
  their heading, switches sit at the end of their row and action buttons keep
  their own size.
- On Windows and macOS the app keeps the system's native look (buttons, menus,
  colours, light/dark), styling only its own badges and banners.
- On macOS the menus live in the system menu bar, with Settings, About and Quit
  in the application menu.
- The tray icon is the app icon: grey while idle, with a yellow dot while
  connecting and a red dot on an error (a monochrome template icon on macOS).
- The trash **Restore window** shows its unit with the value (`1 day`,
  `30 days`), in the plural form of every language.
- Switches show a focus ring when reached with the keyboard.
- Dependencies: cryptography 51 (OpenSSL 4.1 in the prebuilt
  wheels) and zstandard 0.26 (zstd 1.6); the
  compressed format stays compatible.
- Building cryptography from source needs Rust 1.85, which the package builders
  install.

### Fixed

- Progress, speed and time left of a file sent to several devices now describe the
  whole delivery instead of jumping between devices.
- When this device sends to several others, editing a file under way no longer
  shows "Error", **Send only** devices no longer keep the progress short of 100%,
  and a folder's time left follows the device that finishes last.
- The file list and the status bar no longer miss transfers under way: re-sent or
  re-received synced files, files moving next to a failed one, files deleted and
  recreated, pending downloads after a reload. An upload the other side has not
  saved yet reads "Awaiting confirmation" instead of "Completed".
- The Settings banner shown while a sync runs and the temporary-share error text
  follow the dark theme instead of keeping light-theme colours.
- A folder's progress, speed and time left in the file list, and the bytes left
  in the status bar, no longer jump back and forth between files during a sync.
- **Help → Check for Updates…** no longer spends the daily slot of the startup
  check, and the release it already found is reported on the next launch
  instead of after a day.
- **Check for updates at startup** runs when the window is first revealed after
  a tray start (the autostart entry), instead of never in that session.
- **Launch at login** rewrites an entry left behind by a previously installed
  channel (Snap ↔ `.deb`/`.rpm`), instead of reporting a login item that starts
  nothing.
- The **clock** warning states its cause once and names only the action (an SNTP
  source or a search server on the device that serves the group); a clock step,
  which re-anchors the timestamps itself, no longer carries a remedy.
- `compile.sh`: with a prerelease version, the `deb-all` summary lists the
  packages it built, and the `deb-all` and `rpm-all` install commands name the
  right files.
- Quitting while a background check (connection test, update check, …) is still running no longer crashes the app.

## [1.2.0] - 2026-12-05

### Added

- The status bar shows the last synchronization's time and outcome (✓ clean, ⚠
  with error counts on hover), kept across restarts.
- **What is excluded…** in the file list's header menu reports every entry the
  ignore rules skip, grouped by the rule that skipped it (`hsyncignore` with its
  line, an extra pattern, a built-in default, an engine file).
- **Show excluded items** lists those entries greyed in the table, with the rule
  on hover; they are not selectable and never change a folder's size, count or
  status.
- The row menu can **exclude the selection** or **include an excluded row again**,
  writing one anchored rule (and its `!` re-include) to `.hsyncignore` after a
  confirmation; disabled while a sync runs, for a busy row, for an extra-pattern
  exclusion and for an engine-owned name.
- **Ignore rules…** previews what the patterns as typed exclude, unsaved lines
  included (*Check what these rules exclude…*).
- **Trash…** states what the store holds against its shared limit (*Store: 120 MB
  of 4 GB, 8 files*) from one `hsync trash stats` call.
- **Restore all** in the Trash window puts every entry back with one
  `hsync trash restore --all` call (one subprocess, not one per row), reports how
  many came back and how many stayed, and is reachable only while a stored copy
  exists.
- **Trash…** marks a row whose stored copy is gone (*no stored copy*) and keeps
  Restore disabled for it, so the view never offers a command that can only
  refuse.

- **Trash…** in the Sync menu (ADR-0056): lists the files this device deleted,
  restores one into the folder, or empties the store after a confirmation. The
  listing and both actions go through `hsync trash`, so it works while a sync
  runs and a restored file returns to every device at the next cycle.

- A **Keep deleted files in the local trash** switch and a **Restore window
  (days)** spin in *Settings → Sync* replace the single overloaded spin: the
  switch is emitted as `--no-trash`, the window as `--trash-retention`, and both
  only once saved.

- Three settings for the peer-mesh capabilities (serve blocks, fetch from peers, publish
  inventory), translated in every locale.

- **Sync → Trash…** shows how many files the trash holds (e.g. *Trash (3)…*) when
  it is not empty, refreshed off the UI thread as the Sync menu opens — a recovery
  surface stays discoverable without a permanent badge.

- The log panel has a **toolbar** (Chromium-style): a **search box** (filters the
  records by a plain string, with its own clear button), a **levels menu**
  (Verbose / Info / Warnings / Errors, grouped and checkable, with a **Default
  levels** preset) and a **clear** button. The chosen levels are remembered across
  sessions; **Clear Log** now empties the buffered history too.

### Changed

- The **Settings** window applies every change as it is made: there is no
  **Apply**/**Cancel** pair, only the window's close button (or Esc), and a value
  the app cannot use is outlined with the reason under its field instead of
  blocking a save.
- **Show advanced options** keeps the Settings window open with the fields it
  reveals ready to set.
- A share a server must confirm is checked under its own name, with **Create the
  share on the server** offered in place; the name is stored either way, so an
  unreachable server no longer blocks the window.
- The ignore-rule editor shows non-editable line numbers, matching the line a
  report names.
- **Send only** and **Send now** send local deletions to the other devices
  (never with *Never delete files on this device*). The confirmation lists them
  as deletions on the other devices and names the run's direction.
- **What is excluded…** shows each rule's total size in a compact Size column that
  is resizable and remembered between sessions, starts with the rules collapsed,
  and bolds only the rule pattern.
- The ignore-rule editor and the row action write through one atomic serializer
  (`settings/ignore_rules.py::read_rules` / `::write_rules`), so the running
  client never reads a half-written file and its mode is preserved; the file list
  also applies the *Extra ignore patterns* field, so it no longer lists a file the
  engine drops.
- The editor and the report's **Edit ignore rules…** are disabled while a sync
  runs, like every other Sync-tab control.
- **Move to trash** in the file list now uses the app's own trash instead of the
  operating system's: one confirmation for the selection, the bytes are kept for
  the restore window and come back through **Sync → Trash…**, and the same code
  runs on Linux, macOS and Windows (no `gio`, PowerShell or AppleScript helper).
- The confirmation of a plan with deletions states how long they stay restorable
  (`HSYNC_TRASH_RETENTION_DAYS`, 30 days by default) instead of "cannot be
  undone"; with the trash off the old warning is kept.
- **Keep deleted files for (days)** in *Settings → Sync* is now a switch plus a
  **Restore window (days)** spin (`1..3650`): the window stores
  `sync/trash_retention` and is emitted as `--trash-retention` only once saved, so
  an installation that never saved the tab keeps honouring
  `HSYNC_TRASH_RETENTION_DAYS`. `0` is no longer the dialog's "off" — that is the
  switch's job — because the client reads `--trash-retention 0` as "keep until
  the size limit evicts".
- The advanced tab groups them with the existing peer options as three independent
  switches.
- The three identity checks default to **Automatic** (a saved pin, then a CA
  chain, then the first sighting) and share one wording; a stored `chain` or
  `accept-new` is normalized to `auto`.
- Windows: the log panel uses a slightly larger font (one point below the system
  monospace, 9 pt floor) instead of the uniform two-point reduction, which read
  too small there.
- A plan that deletes nothing is applied without the confirmation dialog by
  default; the first plan of an installation is always shown, and any plan with
  a deletion still asks. The setting is renamed from *Sync without asking* to
  *Apply changes that delete nothing*, the scope it always had.
- **Pending** in the file-panel navigation bar carries a funnel icon, so the
  button reads as a filter (it lists the share-wide pending scope) rather than a
  plain label.
- The **API key** and the **shared password** are stored in the operating
  system's credential store (Secret Service on Linux, Keychain on macOS,
  Credential Manager on Windows) and the settings file keeps only a reference;
  an existing encrypted value is migrated on first use, and a host without a
  store keeps the previous encrypted file. **Shares** keep their own entries, so
  switching shares switches credentials without overwriting another share's key.

### Fixed

- "Not applied" entries no longer linger after the file disappears or is
  classified differently.
- With **Receive only**, local-only files no longer reappear as "Local" and no
  longer trigger a comparison every 15 s.
- The first-run welcome splash no longer stays in front of the setup wizard on
  Windows: it hides before it announces it closed.
- An `.hsyncignore` that cannot be read (permissions, or a file that is not
  UTF-8) opens the editor read-only with **Save** disabled instead of raising.
- The file panel no longer freezes on a plan with thousands of deletions: the
  deleted-marker rows rebuild through the debounced refresh instead of rebuilding
  the whole table once per file, and the folder-consistency pass no longer marks
  planned (pending) rows as deleted.
- The Yes/No **confirmation** boxes (Stop, Quit, …) set the app icons on their
  buttons at build time instead of relying on the app-wide policy, which skips a
  button a platform style already icons — so a themed button no longer keeps the
  platform glyph.

- The **Trash size limit** spin follows the **Keep deleted files in the local
  trash** switch: with the trash off it is disabled like the restore window (it
  stayed editable, promising a budget nothing kept).

- The "Time left" column is populated on folder rows too: it derives the
  estimate from the remaining wire bytes and the summed rate of the children in
  flight (it stayed empty on the default folder view even while the folder read
  "Sending"/"Receiving").
- A transfer this device is **sending** shows its in-flight state and a progress
  bar again (first sync, p2p upload and delta): the bundled engine now reports
  the sender's own samples instead of relying on the receiver's delivery echo,
  which does not exist until the peer's control WebSocket is up.
- A comparison that overlaps a transfer no longer leaves the just-received file
  at "To Download" (100% progress) or an empty folder at "To Sync": a verdict
  from the comparison snapshot cannot downgrade a path a terminal event already
  settled, and the plan counters/summary no longer count it.
- Saving a preference that is not about the connection (the language, the theme,
  a sync interval) no longer contacts the server: an unverified share used to be
  probed on every OK press, so a revoked key or an unreachable host made every
  setting unsavable and each save waited up to the probe timeout. The share check
  now runs only when the connection itself was edited, and the
  `sync/bucket_verified` marker is gone with it.
- Creating or duplicating a share in server mode now confirms the new bucket
  before the share is written (offering to create it on the server when it is
  missing), instead of discovering it on the first sync.
- The share-check and confirmation boxes reserve room for their title, which a
  short message used to clip in the title bar.
- **Move to trash** failed with `exit status 127` on hosts whose GLib is newer
  than the bundled one; the helper now runs with the library overrides stripped.
- Windows: a configured P2P/API key now reaches the client and the structured
  events reach the GUI — secrets travel through the process environment and
  events through the child's stderr — instead of the keyless-P2P startup failure
  and dead event channel caused by Windows not inheriting the POSIX pipe FDs.
- Windows: the GUI no longer opens an extra console window (at launch or during
  a sync), and the app and its shortcuts show the app icon.
- The **Sync only a specific subfolder** setting now restricts the sync: the value
  was resolved to an absolute path before being passed as `--subdir` (which is
  bucket-relative), so the filter matched nothing. An invalid value is now rejected
  instead of silently widening the run to the whole folder.
- The whole-system-tree warning now also appears on Windows and macOS, not only on
  Linux (system trees, `Program Files`/`ProgramData`, `/System`, `/Library`,
  `/Applications`).
- macOS: the `.dmg` bundle is now signed after the `Info.plist` merge, so
  Gatekeeper no longer reports the app as **damaged** on first launch (the
  documented right-click → Open workaround could not clear that state).
- Windows: `hsync-desktop --version` and `--help` now show their output — in a
  terminal window, or in a dialog when the app is started without a console.
- The Settings window no longer truncates a localized action button: the content
  column widens past its reading width when a label needs it (a large system
  font, as on Windows), and the button pair unfolds whenever the screen allows.
- A folder row is described by its children: a pending verdict the engine stored
  on a folder that has content no longer makes the folder and every ancestor read
  "To sync" (`hsync_desktop/file_panel/transfer_table.py::FileTransferTable._aggregate_folder`).

## [1.1.2] - 2026-11-12

### Added

- **Multiple named shares**: a header selector switches the active share and a
  manage dialog creates, duplicates, renames and deletes them (with an optional
  client-state reset), each share keeping its own log buffer. Folder uniqueness
  and a duplicate-bucket warning guard the store, and the previous single-share
  configuration is migrated.
- A changed bucket is verified before the settings dialog saves it — including
  the one a share you just created carries — and the settings dialog and the
  wizard's connection test offer to create a share the server reports as missing
  instead of letting the sync fail on it.

### Changed

- Every dialog button is localized in all the supported locales, and the shares
  dialogs follow the rest of the UI style.

### Fixed

- Creating a share posts the name as a query parameter, and a `403` that names
  `max_buckets_per_account` is reported as a quota with the limit instead of a
  generic failure.
- Deleting a share removes the selected row instead of the first one, and the
  reset/confirm dialogs stay in front of the share manager.
- A missing share raises one notification per episode instead of two.
- A share created from the header selector is checked against the server when its
  settings are saved: the check was skipped because the new record already held
  its bucket name, so the first sync stopped on a `404` and the share was never
  created.
- A comparison that failed no longer reports "nothing to sync": the run ends with
  the engine's own error (a missing share, an unreachable server) instead of a
  green toast followed by a second, identical failure.
- The Properties title stays bold after a font reset, the detail pane can widen,
  the rename dialog keeps long names readable, and Server Mode no longer shows
  the placeholder dash of the bottom-bar group label.
- A stopped sync replaces the p2p/server mode icon with the grey badge instead
  of overlaying it, and the in-progress dot is smaller.

## [1.1.0] - 2026-11-11

### Added

- The tray menu names the connection state and offers **Open synced folder**
  (reach the files without restoring the window) and **About**, next to the
  run controls, Settings, the Setup wizard and Quit.
- Import files by **drag & drop** onto the file list: dropping files or folders
  from the OS file manager copies them into the shared folder (hold **Shift** to
  move). Name conflicts are resolved with a Replace / Keep both / Skip prompt
  (with an **Apply to all** option), the copy runs in the background, and the
  result is reported as a toast.
- The welcome splash — also the Help → About window — now shows the bundled sync
  engine's version next to the app version (`Engine 1.0.11`, localized), or an em
  dash when it cannot be determined.
- The p2p settings tab gained an **Exclude the local network** toggle: it
  disables mDNS discovery and finds devices only through the configured
  discovery server(s) (`--no-mdns`). It is enabled only while a discovery server
  is configured, since without one there would be no discovery channel at all.
- The p2p settings tab gained a **Reach the discovery server via** selector:
  the app now reaches the rendezvous server over **TLS/TCP** as well as
  QUIC/UDP — **Auto** (races both, QUIC/UDP preferred), **QUIC/UDP only** or
  **TLS/TCP only** — for networks that filter UDP.

### Changed

- p2p mode now calls the `rdv/1` node a **rendezvous server** instead of a
  "relay server": the node only helps devices find each other and never carries
  file data. The setup wizard, the Settings p2p tab, the trusted-servers dialog
  and all locales use the same wording. Internal identifiers, wizard-draft
  fields and i18n keys follow the same terminology; a wizard draft saved by an
  older version is discarded (draft schema v3).
- The file list breadcrumb now renders every folder as a clickable link: a
  parent folder navigates to it, and the current folder refreshes its listing
  on click instead of doing nothing.

### Fixed

- The connection label and the per-file states settle after a sync: the label
  reads "Connected" and synced rows read "Synced" (not "Synced (not
  verified)") once the cycle ends, with the run's activity shown separately in
  the file-set bar.
- A newly created empty folder no longer stays "To sync" on the device that
  created it (and "Local" on the replica): the bundled engine now keeps the
  empty-directory sentinel on the serving side and reports the folder's verdict
  from both creation paths.
- The transfer rate display re-anchors after a pause/resume: a progress sample
  arriving after a gap longer than the rate window restarts the measurement,
  so a resumed upload no longer shows a bogus burst speed for the bytes already
  transferred.
- The p2p invite shown after the setup wizard now includes the share name, so a
  second device can join the same share without guessing it.
- Sync could not start in p2p mode with exit code 2: the engine now receives the
  client's current `--peer-rendezvous-timeout` flag instead of the renamed
  `--rendezvous-timeout` (hsync-client 1.0.11).
- A finished transfer no longer reopens or stays frozen: a trailing progress
  sample cannot restart a row that already reached `Synced`, and a status
  refresh now resolves a row whose terminal event was lost.
- Stopping a sync now ends the whole engine process tree: a bundled one-file
  engine left its payload running (and the folder instance-locked), so the
  next Start was refused with "Another hsync process is already syncing".
- A damaged stored secret (a truncated token or a non-ASCII character) loads as
  an empty field instead of raising, so the settings dialog stays usable and the
  value can be entered again.
