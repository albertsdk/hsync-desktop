# Managing multiple shares

A **share** is one sync configuration: a local folder, the way it connects
(Server mode or Direct mode), and every sync setting. HSYNC Desktop keeps several
named shares and lets you switch between them from the window header; only one
share syncs at a time.

## What a share contains

- the **local folder** that is synced;
- the **connection mode**: Server mode (a server URL) or Direct mode (a group);
- the sync parameters: direction, deletion policy, filters, bandwidth limits,
  advanced tuning, the log file and the secrets (API key, group password).

Each share keeps **its own** API key and group password in the operating
system's credential store, so switching shares switches credentials. See
[Secrets](secrets.md).

Appearance, language, notifications, the log panel visibility and the update
check apply to the whole application, not to a share.

## The share selector

The share name in the header opens the list of shares:

- the list shows each share with its mode icon (Direct or Server), the active one
  ticked; hover for its folder, bucket, direction and target;
- the **folder icon** opens the active share's folder in your file manager.

While nothing is configured yet there is no selector; the first share is created
when you first save the wizard or the Settings dialog.

## Create a share

1. Open the selector and choose **New share…**.
2. Give it a **name** and pick a **folder**.
3. The new share starts as a copy of the current one, and the Settings dialog
   opens so you can adjust it.

The name is only a label: it can contain spaces and capital letters. The
**bucket** (the identifier peers and servers use) is derived from the name and
can be changed later in the Settings dialog.

Two shares in **Direct mode** cannot use the same bucket on one computer: they
would see each other as the same peer. The app refuses that name when you create
or duplicate a share, change the bucket, switch a share to Direct mode, or use
the wizard; pick a different name.

In Server mode, when the share's name does not exist on the server yet, the app
offers to **create it on the server** the first time you save.

## Switch share

Select another share in the list and the whole window follows it: header, badges,
file list and log.

If a sync is running, the app asks first; on confirmation it stops the sync,
saves the current share's settings, loads the selected share and **stays
stopped**. Press **Start** to sync the new share.

## Manage shares

**Manage shares…** lists every share and lets you:

- **New** — as above;
- **Duplicate** — copy a share (with a new name and a new folder);
- **Rename** — change the label only; the bucket is untouched;
- **Delete** — remove the share's configuration.

Deleting a share **never touches your files**. A checked box also offers to
*clear the local sync state* of its folder: no data is lost, but the next sync
may re-download everything. Keeping the state lets a later re-add of the same
folder resume quickly.

After a deletion the list stays open and selects the neighbouring row. If you
deleted the share the window was showing, the window switches to that neighbour
and **stays stopped**. The last share cannot be deleted.

## One folder per share

Each share must use its **own folder**. Creating or duplicating a share, changing
the folder in Settings and the wizard all refuse a folder another share already
uses ("Another share already uses this folder."). To sync a different folder,
create a new share or change the folder of the current one.

## Temporary shares are not saved shares

A [temporary share](temporary-sharing.md) is a session, not a named
configuration: it is not added to the shares list and leaves your saved shares
untouched. Ending it removes only temporary state, never your chosen folders or
files.

## See also

- [Choose how your devices connect](choose-connection.md)
- [Set up with the wizard](setup-wizard.md)
- [The Sync settings](settings-sync.md) — the share name, the folder and the direction.
- [Reset sync state](reset-sync-state.md) — reconciling a folder from scratch.
