# Reset the sync history

When a folder keeps re-syncing, reports conflicts on files nobody edited, or the
log shows a database error, the folder's local **sync history** is inconsistent.
Resetting it makes the next sync reconcile the folder from scratch.

Open **File → Manage shares…**, select the share, turn on **Show advanced options** in
the window footer, then press **Advanced → Maintenance → Reset sync history…**
(**Shares → <share> → Advanced → Maintenance**). The Shares window stays open.

The reset is refused only while that folder syncs: on the active share, stop
its sync first. Another share's folder can be reset while the active share
syncs.

## What to expect on the next sync

- Every file is read and hashed again, so the first sync is slower.
- Files that are identical on both devices are **not** transferred.
- Differences are resolved normally, and a conflict copy is kept when both sides
  changed.
- Files deleted shortly before the reset can come back, because the deletion
  history is forgotten.

Your files, `.hsyncignore`, settings, saved keys, device identity and trusted
fingerprints are not touched. If the history is unreadable, it is set aside and
the next sync starts from scratch.

> **Advanced / command line.** From a headless installation, `hsync state reset
> --folder DIR --quarantine` does the same: it moves the unreadable state aside
> so the folder starts from scratch.

## Related

- [FAQ — Where is the sync state stored?](faq.md#where-is-the-sync-state-stored-and-can-i-delete-it-manually)
- [Troubleshooting](troubleshooting.md)
