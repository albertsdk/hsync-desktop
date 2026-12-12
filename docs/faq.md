# FAQ — HSYNC Desktop

## How do I reset a folder's sync state?

A folder that keeps re-syncing, reports conflicts on files nobody edited, or logs
a database error has an inconsistent local sync history; resetting it makes the
next sync reconcile the folder from scratch. It clears only that folder's merge
bases and deletion markers — never the files, `.hsyncignore`, the settings, the
saved keys, the device identity or the trusted fingerprints.

The procedure and what to expect on the next cycle are in
[Reset the sync state](reset-sync-state.md).

For a headless or service installation, the same operation is available from the
client CLI — see the
[client troubleshooting guide](https://github.com/albertsdk/hsync-client/blob/main/docs/troubleshooting.md#a-folder-keeps-re-syncing-or-reports-phantom-conflicts).

## Where is the sync state stored, and can I delete it manually?

The sync state lives outside the synced folder, in the device directory
(`<device dir>/syncstate/<uuid>.db`, one database per folder, plus a small
`index.db`). The folder itself only carries the `.hsyncfolder` identity marker.

**Do not delete those files by hand.** A running sync must be stopped first (the
client takes the folder's instance lock), `index.db` is shared between folders,
`HSYNC_STATE_DB` can make a single database hold every folder, and a file-level
delete can reset the wrong folder. Use the Desktop button, or `hsync state reset`
from the CLI: it deletes the folder's rows in one transaction and keeps the
folder/index rows. If the database is unreadable, the Desktop reports the error;
the CLI moves it aside with `hsync state reset --folder DIR --quarantine`.

## Why do my two devices not see each other?

In **Server mode** both devices must point at the same server, use the **same
share name**, and hold an **API key that is the server admin's or a member of
that share**. The share name is the shared thing; the key only proves a device
may use it, so the same key on both devices works and one key per device keeps
revoking and rotating per device — see [Roles and Permissions → Sharing one
bucket between
devices](https://github.com/albertsdk/hsync-server/blob/main/docs/roles-and-permissions.md#sharing-one-bucket-between-devices).

In Direct mode they must use the **same group name** and the **same share name**, and
be on the same network (or reach the same search servers). A device with no
group only sees other no-group devices. The full checklist is in
[Troubleshooting → Devices are not found in Direct mode](troubleshooting.md#devices-are-not-found-in-direct-mode).

## Why does HSYNC warn that local files may be deleted?

The folder is not empty and the current settings allow deletions — Direct mode with
**Prefer primary role** off, or a **Receive only** sync type. It is a warning
before anything happens, not an action. Choose **Never delete files on this device**
(Settings → Sync → Deletions) and the warning disappears, because the app can no
longer delete anything; the status bar then shows a **Deletions kept** badge. See
[Warnings and notifications](warnings.md#warnings-before-a-sync) and
[Choose what happens to deleted files](choose-deletion-policy.md).

## How do I remove my settings and keys?

Quit the app and delete its settings entry (the path per OS is in
[Where settings are stored](configuration.md#where-settings-are-stored)): the next
launch starts from the setup wizard and asks for the keys again. Synced files and
the folder's sync state are left alone.


## What is a temporary share, and what does ending it delete?

A [temporary share](temporary-sharing.md) is an ephemeral LAN session. You choose
an existing folder or a receive/Exchange folder; the app never deletes it at End.
Only the temporary state (identity, pins, sync DB, locks, trash), the recovery
marker and an app-owned selected-files snapshot are removed. Received files stay
in the chosen folder, and copies on other devices are never touched. If a crash
left a session behind, the next launch offers recovery; a record that cannot
prove the client is gone is never cleaned up automatically.
