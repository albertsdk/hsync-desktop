# Managing multiple shares

A **share** is one sync configuration: a local folder, the way it connects
(Server mode or Direct mode), and every sync setting. HSYNC Desktop keeps several
named shares. One of them is the **active share**: the one the main window
shows and syncs. Only one share syncs at a time; any share can be edited.

## What a share contains

- the **local folder** that is synced;
- the **connection mode**: Server mode (a server URL) or Direct mode (a group);
- the sync parameters: direction, deletion policy, filters, advanced tuning, the
  log file and the secrets (API key, group password).

Each share keeps **its own** API key and group password in the operating
system's credential store, so switching shares switches credentials. See
[Secrets](secrets.md).

Appearance, language, notifications, the log panel visibility, the update check,
the bandwidth limits and the detailed log output apply to the whole application:
they are in [Preferences](preferences.md).

## Share label and Share ID

A share has two names:

- the **Share label** — the name shown in the share list and in the header. It
  is local to this device, free text (spaces and capital letters are fine), and
  **Rename…** changes it.
- the **Share ID** — the identifier the server and the other devices use, the
  first field of the share's **Sync** tab. It is the same on every device that
  syncs the share.

A share created here gets a Share ID derived from its label; change it on the
**Sync** tab when the share already exists elsewhere under another ID.

## The share selector

The share label in the header opens the share menu:

- the list shows each share with its mode icon (Direct or Server), the active one
  ticked; hover for its folder, Share ID, direction and target. Choosing a share
  makes it the active share;
- **New share…** creates a share and opens it in the Shares window;
- **Open folder** opens the active share's folder in your file manager;
- **Manage shares…** opens the Shares window on the active share.

While nothing is configured yet there is no selector; the first share is created
when the setup wizard finishes.

## The Shares window

**File → Manage shares…** (also in the tray menu and in the header's share menu)
opens the Shares window: the list of shares on the left, and the selected
share's **Sync**, **Connection**, **Deleted files** and **Advanced** tabs on the right. The list
marks the active share with ✓ and shows each share's mode icon; above the tabs
the selected share's label reads *active*, or *active, syncing* while its sync
runs.

- **Selecting a share shows its tabs.** It does not make it active:
  double-clicking a row does nothing, and the active share is switched from the
  header menu only.
- **Any share can be edited**, active or not, without stopping the active
  share's sync. On the active share, the connection-critical controls are
  disabled while its sync runs; a banner says so.
- Every change is stored as you make it (see
  [Configuration](configuration.md#how-the-windows-work)). Selecting another
  share keeps every valid value of the one you leave.
- **Show advanced options** in the window footer reveals the **Advanced** tab
  and the advanced rows of the other tabs, for every share.
- The help link at the bottom follows the tab in front.

The guides of the tabs are [The Sync settings](settings-sync.md),
[The Connection settings](settings-connection.md) and
[The Advanced settings](settings-advanced.md).

With no share yet (a fresh install), the window offers **Run setup wizard** and
**New share…**.

## Create a share

1. Press **New…** in the Shares window (or **New share…** in the header menu).
2. Give it a **share label** and pick a **folder**.
3. The share starts as a copy of the active one and is selected in the Shares
   window, so you can adjust it.

Creating a share does not change the active share, and a running sync goes on.
**Duplicate…** does the same from the selected share.

Two shares in **Direct mode** cannot use the same Share ID on one computer: they
would see each other as the same peer. The app refuses it when you create or
duplicate a share, change the Share ID, switch a share to Direct mode, or use
the wizard; pick a different label.

In Server mode, when the share's Share ID does not exist on the server yet, the
app offers to **create it on the server** before the share is saved, or to save
it anyway and create it later.

## Switch share

Choose another share in the header menu and the whole window follows it: header,
badges, file list and log. An open Shares window follows too.

If a sync is running, the app asks first; on confirmation it stops the sync,
saves the current share's settings, loads the selected share and **stays
stopped**. Press **Start** to sync the new active share.

## Rename and delete

- **Rename…** changes the share label only; the Share ID is untouched.
- **Delete** removes the share's configuration. It is disabled while only one
  share exists.

Deleting a share **never touches your files**. A checked box also offers to
*forget its sync history* on this computer: no data is lost, but the next sync
may re-download everything. Keeping the history lets a later re-add of the same
folder resume quickly. Another share's history can be forgotten while the active
share syncs.

After a deletion the list selects the neighbouring row. Deleting the active
share stops its sync first (after asking), makes that neighbour the active share
and **stays stopped**.

## One folder per share

Each share must use its **own folder**. Creating or duplicating a share, changing
the folder on a share's **Sync** tab and the wizard all refuse a folder another
share already uses ("Another share already uses this folder."). To sync a
different folder, create a share or change the folder of an existing one.

## Temporary shares are not saved shares

A [temporary share](temporary-sharing.md) is a session, not a named
configuration: it is not added to the shares list and leaves your saved shares
untouched. While it runs, the Shares window is locked. Ending it removes only
temporary state, never your chosen folders or files.

## See also

- [Choose how your devices connect](choose-connection.md)
- [Set up with the wizard](setup-wizard.md)
- [The Sync settings](settings-sync.md) — the Share ID, the folder and the direction.
- [Reset sync history](reset-sync-state.md) — reconciling a folder from scratch.
