# Configuration

Every HSYNC Desktop setting lives in the **Settings** dialog. This page is the
map of that dialog: which pages exist, how a change is applied, and where the
values are kept. **The fields themselves are documented once, in the guide of
their page:**

| Page | The guide |
| --- | --------- |
| **Sync** | [The Sync settings](settings-sync.md) — share and folder, direction, deletions, timings, limits |
| **Connection** | [The Connection settings](settings-connection.md) — Direct mode and Server mode, identity checks, certificates |
| **General** | [The General settings](settings-general.md) — language, theme, notifications, startup |
| **Advanced** | [The Advanced settings](settings-advanced.md) — performance, changed parts, deletion guard, bandwidth, logs |

Deciding rather than filling? The dedicated guides explain the choice:
[Choose how your devices connect](choose-connection.md),
[Choose your sync direction](choose-sync-direction.md),
[Choose what happens to deleted files](choose-deletion-policy.md) and
[Trust, fingerprints and identity checks](choose-trust.md).

## How the dialog works

Open **File → Settings…** (`Ctrl+,`) or **Settings** in the tray menu (on macOS,
the application menu, `⌘,`). A sidebar lists the pages under two headings:
**Share** holds **Sync**, **Connection** and **Advanced** and changes with the
share being edited; **Application** holds **General**, which applies to the whole
app. **Direct mode** and **Server mode** are the two halves of **Connection**,
one selected at the top of the page.

- **Show advanced options** (under the Settings page list) reveals the
  **Advanced** page and the advanced rows and groups of the other pages, in
  place.
- **There is no Apply or Cancel.** Every change is stored as soon as its value is
  complete and valid. Close the dialog with the window's close button (or Esc)
  when you are done.
- A value the app cannot use is never stored: the field is outlined and the
  reason appears right under it.
- Settings are read when a sync starts. While a run is in progress the
  connection-critical controls are disabled, and a change takes effect at the
  next start.
- Controls for a feature the installed sync engine does not support are
  disabled, with a tooltip saying why.
- Every field has a tooltip; **Show tooltips** in **General** turns them off.

On a fresh install the app starts in **Direct mode**.

## Secrets

The API key (Server mode) and the shared password (Direct mode) are the two
secrets. They are entered through dedicated dialogs, kept in your operating
system's credential store (required: without one a secret cannot be saved) and
never put on the command line. See [Secrets](secrets.md).

## Updates

**Help → Check for updates…** asks the release page for the newest published
version and answers with either the version you are running or the release you
can download. **Check for updates at startup** (in **General**) does the same
once a day, and is off by default. An app started minimized to the tray checks
the first time you open its window.

The request needs no account, carries no identifier and is the only outbound
request the app makes to a host other than your own sync server or peers. The app
never downloads or installs the update itself: **Download** opens the release
page, and you upgrade the way you installed — `snap refresh`, the Windows
installer, `apt`/`dnf`, or a manual replace of the portable bundle. The startup
reminder appears once per release.

## Where settings are stored

The secrets live in the OS credential store (see [Secrets](secrets.md)); the
rest of the settings are in a per-user location:

- Linux: `~/.config/HSYNC/HSYNCDesktop.conf`
- macOS: `~/Library/Preferences/com.HSYNC.HSYNCDesktop.plist`
- Windows: the `HSYNC\HSYNCDesktop` key under the current user in the registry

To start from scratch, quit the app and remove that entry: the next launch opens
the setup wizard again and asks for the keys. Your files, the `.hsyncignore`
rules and the folder's sync state are not touched (see
[FAQ — Where is the sync state stored](faq.md#where-is-the-sync-state-stored-and-can-i-delete-it-manually)).
