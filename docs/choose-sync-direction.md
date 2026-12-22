# Choose your sync direction

The **Sync direction** decides which way changes travel between this computer and
the others. It is the first setting to get right.

<img src="assets/screens/05-settings-sync.png" alt="Settings, Sync page, with the Sync direction selector and the Deletions choice" width="640">

Open it from **Settings → Sync → Sync direction**.

## The three choices

| Sync direction | What happens | Choose it when |
| --------- | ------------ | -------------- |
| **Keep aligned (Send & Receive)** | Files move both ways so every device ends up with the same content. | Your everyday case: you edit files on any of your devices. |
| **Send only (to other devices)** | This computer only sends; changes made elsewhere never come back here. | This device is the source (a laptop you publish from, a camera folder). |
| **Receive only (from other devices)** | This computer only receives; local changes are not sent. | A kiosk, a display, or a machine where you never edit the files. |

**Keep aligned** is the default and usually the right answer. Pick a one-way
direction only for a deliberate one-way flow.

In **Direct mode**, a one-way direction conflicts with **Prefer primary role** (an
advanced option: turn on **Show advanced options** under the Settings page list).
The app offers to turn it off, and turning it on while a one-way direction is
active offers to go back to **Keep aligned**.

## A one-way direction and deletions

Deletions travel the way the device sends. **Send only** sends your deletions to
the other devices (it removes their copies) and never applies a deletion made
elsewhere. **Receive only** is the mirror: it applies the other devices'
deletions and never sends its own.

To be safe from losing files, pair a one-way direction with the **Never delete
files on this device** policy — see
[Choose what happens to deleted files](choose-deletion-policy.md).

In the file table, files that exist only on the side that does not send are not
"to sync". They are hidden and counted as "N not applied"; turn on **Show not
applied items** in the file-list menu to see them, greyed out. See
[The file list](file-list.md).

## Temporary shares

A [temporary share](temporary-sharing.md) uses the same three directions, but the
creator chooses once and participants cannot change it: Send only gives them
download-only, Receive only gives them upload-only, and Exchange is
bidirectional. In Receive only the creator accepts new files and directories
only and keeps an existing file on a name conflict; in Send only the creator
accepts no participant changes. Every temporary session keeps deletions local
and disables delete, trash, rename and permission changes, including Exchange,
where only additions and content changes flow. Chosen folders are kept at End.

## Related

- [Deletions](settings-sync.md#sync-mode) — the other half of "what happens to my files".
- [Choose how your devices connect](choose-connection.md) — server or Direct mode.
