# Choose what happens to deleted files

Sync can either **delete files on the other devices** when you delete them here,
or **never delete anything**. This choice is worth a moment.

<img src="assets/screens/05-settings-sync.png" alt="Shares window, Sync tab, with the Deletions choice highlighted" width="640">

Open it from **Shares → Sync → Deletions**.

## The two choices

| Choice | What happens | Choose it when |
| ------ | ------------ | -------------- |
| **Apply deletions** | Deleting a file on one device deletes it on the others, so every device stays identical. | You trust your devices and want a true mirror. |
| **Never delete files on this device** | Nothing is deleted here: local deletions are not sent, and deletions from elsewhere are not applied. The folder only grows. | You want safety above all — an accidental delete never spreads. |

While **Never delete files on this device** is active, the main window shows a
**Deletions kept** badge next to the status. Switching back to apply deletions
asks you to confirm. A device that serves the folder to others also refuses their
delete requests.

## Deletion protection (a separate safety net)

Independently of this choice, the app can **pause a cycle that would delete too
many local files at once**. Turn on **Hold back mass deletions** in **Shares →
Deleted files → Deletion protection** and set its limits (**Stop after this many
deletions** and **Max deletions percent**; `0` disables a limit); see
[The Deleted files settings](settings-deleted-files.md#deletion-protection). When the guard trips, the
deletions are skipped, a warning appears, and the sync keeps running; a later
cycle retries them. See [Warnings and notifications](warnings.md).

## Why you may be asked before starting

If the sync direction is **Receive only**, deletions are applied and the folder
is not empty, the app asks before starting, because files that exist only on
this device can be deleted. You can tell it not to ask again for that folder. See
[Warnings and notifications → Warnings before a sync](warnings.md#warnings-before-a-sync).

## Related

- [Choose your sync direction](choose-sync-direction.md) — who sends and who receives.
- [Reset the sync history](reset-sync-state.md) if a folder keeps re-syncing.
