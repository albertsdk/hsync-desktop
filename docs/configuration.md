# Configuration

HSYNC Desktop has two configuration windows, split by what a setting belongs
to. This page is the map: what each window holds, how a change is applied, and
where the values are kept. **The fields themselves are documented once, in the
guide of their tab or page.**

| Window | Holds | The guides |
| --- | --- | --- |
| **Shares** | the saved shares, and the selected share's **Sync**, **Connection**, **Deleted files** and **Advanced** tabs | [Managing multiple shares](shares.md), [The Sync settings](settings-sync.md), [The Connection settings](settings-connection.md), [The Deleted files settings](settings-deleted-files.md), [The Advanced settings](settings-advanced.md) |
| **Preferences** | the application as a whole: **General**, **Notifications**, **Network** (bandwidth), **Advanced** (detailed logging) | [Preferences](preferences.md) |

Deciding rather than filling? The dedicated guides explain the choice:
[Choose how your devices connect](choose-connection.md),
[Choose your sync direction](choose-sync-direction.md),
[Choose what happens to deleted files](choose-deletion-policy.md) and
[Trust, fingerprints and identity checks](choose-trust.md).

## Opening the windows

- **Shares** — **File → Manage shares…**, **Manage shares…** in the tray menu,
  or in the header's share menu. It opens on the active share. The
  connection badge's **Server settings** entry opens the active share's **Connection**
  tab.
- **Preferences** — its entry follows the platform:

  | Platform | Menu entry | Shortcut |
  | --- | --- | --- |
  | macOS | application menu → **Settings…** | `⌘,` |
  | Windows | **File → Settings** | `Ctrl+,` |
  | KDE Plasma | **Settings → Configure HSYNC…** | `Ctrl+Shift+,` |
  | GNOME and other desktops | **File → Preferences** | `Ctrl+,` |

  The tray menu has the same entry.

## How the windows work

- **Both windows stay open beside the main window.** Opening one that is
  already open brings it to the front. Both close when the main window hides to
  the tray.
- **There is no OK, Apply or Cancel.** Every change is stored as soon as its
  value is complete and valid. Close a window from its title bar or with `⌘W`
  / `Ctrl+W` (`Ctrl+F4` on Windows); `Esc` closes it too, except on macOS.
- A value the app cannot use is never stored: the field is outlined and the
  reason appears right under it. Closing the window, or selecting another
  share, keeps every valid value and drops the invalid one.
- Each window reopens at the size and on the page or tab it was left on.
- **Show advanced options** (in the Shares window footer) reveals a share's
  **Advanced** tab and the advanced rows and groups of the other tabs, in
  place. It applies to every share.
- A share's settings are read when its sync starts. While the active share
  syncs, its connection-critical controls are disabled, and a change takes
  effect at the next start; every other share stays editable.
- Controls for a feature the installed sync engine does not support are
  disabled, with a tooltip saying why.
- Every field has a tooltip; **Show tooltips** in **Preferences → General**
  turns them off.
- While a [temporary share](temporary-sharing.md) runs, the Shares window and the
  setup wizard are locked; Preferences stays available.

On a fresh install the app starts in **Direct mode**.

## Secrets

The API key (Server mode) and the shared password (Direct mode) are the two
secrets. They are entered through dedicated dialogs, kept in your operating
system's credential store (required: without one a secret cannot be saved) and
never put on the command line. See [Secrets](secrets.md).

## Updates

**Help → Check for updates…** asks the release page for the newest published
version and answers with either the version you are running or the release you
can download. **Check for updates at startup** (in **Preferences → General**)
does the same once a day, and is off by default. An app started minimized to the tray checks
the first time you open its window.

The request needs no account, carries no identifier and is the only outbound
request the app makes to a host other than your own sync server or peers. The app
never installs the update itself: **Download** fetches the package that matches
this installation (or opens the release page when there is no single match),
and you upgrade the way you installed — `snap refresh`, the Windows
installer, `apt`/`dnf`, or a manual replace of the portable bundle. The startup
reminder appears once per release.

## Where settings are stored

The secrets live in the OS credential store (see [Secrets](secrets.md)); the
rest of the settings are in a per-user location:

- Linux: `~/.config/HSYNC/HSYNCDesktop.conf`
- macOS: `~/Library/Preferences/com.hsync.HSYNCDesktop.plist`
- Windows: the `HSYNC\HSYNCDesktop` key under the current user in the registry

To start from scratch, quit the app and remove that entry: the next launch opens
the setup wizard again and asks for the keys. Your files, the `.hsyncignore`
rules and the folder's sync state are not touched (see
[FAQ — Where is the sync state stored](faq.md#where-is-the-sync-state-stored-and-can-i-delete-it-manually)).
