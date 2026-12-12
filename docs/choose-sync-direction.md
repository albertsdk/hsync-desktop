# Choose your sync direction

The **Sync direction** decides which way changes travel between this computer and
the others. It is the first setting to get right: everything else builds on it.

<img src="assets/screens/05-settings-sync.png" alt="Settings, Sync tab, with the Sync direction selector and the Deletions choice" width="640">

Open it from **Settings → Sync → Sync direction**.

## The three choices

| Sync direction | What happens | Choose it when |
| --------- | ------------ | -------------- |
| **Keep aligned (Send & Receive)** | Files move both ways so every device ends up with the same content. | Your everyday case: you edit files on any of your devices. |
| **Send only (to other devices)** | This computer only sends; changes made elsewhere never come back here. | This device is the source (a laptop you publish from, a camera folder). |
| **Receive only (from other devices)** | This computer only receives; local changes are not sent. | A kiosk, a display, or a machine where you never edit the files. |

## Keep aligned is the default, and usually the right answer

A two-way sync is what most people want: it is what makes two computers feel like
the same set of files. The two one-way directions are for a deliberate one-way
flow and they reduce what the sync can do, so pick one only when you really mean
it.

If you are in **Direct mode** and **Prefer primary role** is on, a one-way direction
conflicts with it: the app catches this and offers to turn it off (accepting jumps
to the Connection tab). The reverse also holds — turning **Prefer primary role** on
while a one-way direction is active offers to go back to **Keep aligned**.

## A one-way direction and deletions

With **Send only** or **Receive only**, a deletion still travels the way the
device sends. **Send only** sends your deletions to the other devices (it
removes their copies, it does not just stop pulling) and never applies a deletion
made elsewhere. **Receive only** is the mirror: it applies the other devices'
deletions and never sends one of its own.

Deletions you make here still reach the other side under **Send only**. If you
have ever worried about losing files, pair a one-way direction with the
**Never delete files on this device** policy — see
[Choose what happens to deleted files](choose-deletion-policy.md).

A one-way direction also changes how the file table reports things. In
**Send only**, files that exist only on the other device are not "to sync" — your
device will not pull them. In **Receive only** it is the files that exist only
here. Those entries are hidden from the default table and counted separately
("N not applied"); turn on **Show not applied items** in the file-list menu to
see them, greyed out. See [The file list](file-list.md).

## Temporary shares

A [temporary share](temporary-sharing.md) uses the same three directions, but the
creator chooses once and participants cannot change it: Send only gives them
download-only, Receive only gives them upload-only, and Exchange is
bidirectional. In Receive only the creator accepts new files/directories only and
keeps an existing file on a name conflict; in Send only the creator accepts no
participant mutations. All temporary sessions keep deletions local and disable
delete/trash/rename/permission changes independently of the chosen direction,
including Exchange, where only additions and content modifications flow. Chosen
folders are kept at End.

## Related

- [Deletions](settings-sync.md#sync-mode) — the other half of "what happens to my files".
- [Choose how your devices connect](choose-connection.md) — server or Direct mode.
