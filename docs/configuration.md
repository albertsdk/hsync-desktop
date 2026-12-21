# Configuration

Every HSYNC Desktop setting lives in the **Settings** dialog and is persisted
with Qt `QSettings`. This page is the map of that dialog: which pages exist, how a
change is applied, and where the values are kept. **The fields themselves are
documented once, in the guide of their page:**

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

Open **File → Settings…** (`Ctrl+,`) or **Settings** in the tray menu (on macOS
it sits in the application menu of the system menu bar, `⌘,`). The pages are listed
in a sidebar under two headings: **Share** holds **Sync**, **Connection** and
**Advanced**, which belong to the share being edited and change with it;
**Application** holds **General**, which applies to the whole app.
**Direct mode** and **Server mode** are not pages of their own: they are the two
halves of **Connection**, where one is selected and the other stays one line
away at the top of the page.

- **Show advanced options** (in **General**) hides the **Advanced** page and the
  advanced rows and groups of the other pages until it is on, so the standard view
  stays uncluttered. The advanced options are shown *in place*, inside the
  section they belong to.
- **There is no Apply or Cancel.** Every change is stored as soon as its value is
  complete and valid, so turning on **Show advanced options** keeps the window
  open with the new fields ready to set. Close it with the window's close button
  (or Esc) when you are done: closing only finishes a value you were still
  typing and never rewrites the settings you did not change. An editor or a
  credential prompt keeps its **Save** label instead.
- A value the app cannot use is never stored: the field is outlined and the reason
  appears right under it, so you can finish what you were typing.
- Settings are read when a sync starts. While a run is in progress the
  connection-critical controls are disabled, and a change takes effect at the
  next start.
- Controls for a feature the installed sync engine does not support are
  disabled, with a tooltip saying why.
- Every field has a tooltip; **Show tooltips** in **General** turns them off.

On a fresh install (no saved settings yet) the app starts in **Direct mode**.

## Secrets

The API key (Server mode) and the shared password (Direct mode) are the two
secrets. They are entered through dedicated dialogs, kept in your operating
system's credential store (required: without one a secret cannot be saved),
and handed to the engine over a private channel — never on the
command line. See [Secrets](secrets.md).

## Updates

**Help → Check for Updates…** asks the release page for the newest published
version and answers with either the version you are running or the release you
can download. **Check for updates at startup** (in **General**) does the same
once a day, and is off by default. The two do not interfere: a manual check never
postpones the daily one, and a launch in between reports the release already
found without asking again. An app started minimized to the tray (the autostart
entry) checks the first time you open its window.

The request needs no account, carries no identifier and is the only outbound
request the app makes to a host other than your own sync server or peers. The app
never downloads or installs the update itself: **Download** opens the release
page, and the upgrade stays with the process your installation already uses —
`snap refresh`, the Windows installer, `apt`/`dnf`, or a manual replace of the
portable bundle. The startup reminder appears once per release; choosing not to
be reminded again for that version silences it until the next one.

## Where settings are stored

Settings are persisted by Qt `QSettings`; the secrets themselves live in the OS
credential store and the file keeps only a reference (see
[Secrets](secrets.md)). A text value is saved in its canonical form: leading and
trailing spaces are removed, and a comma-separated list such as **Time servers**
or **Ignore on this device only** has each entry trimmed and blank entries dropped.
The settings live in the per-user Qt location:

- Linux: `~/.config/HSYNC/HSYNCDesktop.conf`
- macOS: `~/Library/Preferences/com.HSYNC.HSYNCDesktop.plist`
- Windows: the `HSYNC\HSYNCDesktop` key under the current user in the registry

To start from scratch, quit the app and remove that entry: the next launch opens
the setup wizard again and asks for the keys. Your files, the `.hsyncignore`
rules and the folder's sync state are not touched (see
[FAQ — Where is the sync state stored](faq.md#where-is-the-sync-state-stored-and-can-i-delete-it-manually)).
