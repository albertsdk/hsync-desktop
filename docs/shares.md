# Managing multiple shares

A **share** is one sync configuration: a local folder, the way it connects
(Server mode or Direct mode), and every sync setting. HSYNC Desktop keeps several named
shares and lets you switch between them from the window header; only one share
syncs at a time.

## What a share contains

- the **local folder** that is synced;
- the **connection mode**: Server mode (a server URL) or Direct mode (a group);
- the sync parameters: direction, deletion policy, filters, bandwidth limits,
  advanced tuning, the log file and the secrets (API key, group password).

Each share keeps **its own** API key and group password: the secrets live in the
operating system's credential store under per-share entries, so switching shares
switches credentials and two shares never overwrite each other's key. See
[Secrets](secrets.md).

Appearance, language, notifications, the log panel visibility and the update
check are **not** per-share: they apply to the whole application.

## The share selector

The share name in the header is one control, with a small chevron at its right
(the same one the **Details** button uses):

- click the **name** to open the list of shares;
- the list shows each share with its mode icon (Direct or Server), the active one
  ticked; hover for its folder, bucket, direction and target;
- the **folder icon** opens the active share's folder in your file manager.

While nothing is configured yet, the header says so and there is no selector; the
first share is created the first time you save the wizard or the Settings dialog.

## Create a share

1. Open the selector and choose **New share…**.
2. Give it a **name** and pick a **folder**.
3. The new share starts as a copy of the current one, and the Settings dialog
   opens so you can adjust it.

The name is only a label: it can contain spaces and capital letters. The
**bucket** (the identifier the peers/servers use) is derived from the name when
the share is created and can be changed later in the Settings dialog.

Two shares in **Direct mode** cannot use the same bucket on one computer: in Direct
mode this computer is a single device, so the two shares would see each other as
the same peer and could not sync. The app refuses that name when you create or
duplicate a share, change the bucket or switch a share to Direct mode, and in the
setup wizard; pick a different name. Shares in Server mode are not affected.

In Server mode the new share is checked against the server the first time you
save those settings: when its name does not exist there yet, the app offers to
**create it on the server** before saving, so the first sync does not stop on a
share the server has never heard of.

## Switch share

Select another share in the list and the whole window follows it: header, badges,
file list and log.

If a sync is running, the app asks first; on confirmation it stops the running
sync, saves the current share's settings, loads the selected share and **stays
stopped**. Press **Start** to sync the new share.

## Manage shares

**Manage shares…** lists every share and lets you:

- **New** — as above;
- **Duplicate** — copy a share (with a new name and a new folder);
- **Rename** — change the label only; the bucket is untouched;
- **Delete** — remove the share's configuration.

The four buttons carry the app's own icons and no trailing ellipsis (the header
menu keeps its "…", the markup for an action that opens a dialog). **Rename**
and **New**/**Duplicate** open a prompt wide enough to show its title, with the
action's verb on the confirm button; **Close** closes the list.

Deleting a share **never touches your files**. It offers a checked box to also
*clear the local sync state* of its folder: this forgets the folder's merge bases
(no data is lost, but the next sync may re-download everything). Keeping the
state lets a later re-add of the same folder resume quickly; clearing it avoids
leaving unused state behind.

The list stays open, so you can keep working. After a deletion it selects the row
that took the deleted row's place (the previous one when you deleted the last
row), and if you deleted the share the window was showing, the window switches to
that same neighbour and **stays stopped**. The last share cannot be deleted.

## One folder per share

Each share must use its **own folder**: a folder owns one sync database and one
lock, so two shares pointing at the same folder would interfere. Creating a
share, duplicating one, changing the folder in the Settings dialog and the setup
wizard all refuse a folder another share already uses ("Another share already
uses this folder."). To sync a different folder, create a new share (or change
the folder of the current one in the Settings dialog). To keep using a folder
you removed, re-add a share for it.

## See also

- [Choose how your devices connect](choose-connection.md)
- [Set up with the wizard](setup-wizard.md)
- [The Sync settings](settings-sync.md) — the share name, the folder and the direction.
- [Reset sync state](reset-sync-state.md) — reconciling a folder from scratch.


## Temporary shares are not saved shares

A [temporary share](temporary-sharing.md) is a session, not a named
configuration: it is not added to the shares list, is never persisted as
`path/local`, and leaves your persistent shares untouched. The session ends
through its banner; only temporary state and an app-owned selected-files snapshot
are removed, never your chosen folders or files.
