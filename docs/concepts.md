# Key concepts

The words the app uses, in the order you meet them, explained in plain language.
Each entry points to the page that goes deeper.

## Share

A **share** is one folder kept in sync, under a name — the folder name on an HSYNC
server, or the name devices use in Direct mode. Devices that must see the same
content use the **same share name**. The folder on *this* computer can be
somewhere else: that location is the **Local folder** (*Settings → Sync*).

## Connection mode

**Server mode** syncs through a central **HSYNC server**; **Direct mode** syncs your
devices directly, with no server. See
[Choose how your devices connect](choose-connection.md).

## Group (Direct mode)

The **group name** is a way to keep separate sets of devices apart in Direct mode: devices
see and sync only with other devices using the **exact same group name**. Leaving
it empty puts the device in the "no group" set, which sees only other no-group
devices. It is not a secret — the shared password is.

## Primary and secondary role (Direct mode)

In Direct mode one device serves the files to the others: the **primary**. The others
are **secondary**. **Prefer primary role** asks for that role and **Never become
primary** removes the device from the election; the role appears in the status
bar's **Details ▾** popover once it is decided. (The engine's own log lines still
say "master" for this role.)

The serving device is also the authority for the group's view of who is connected
and how far each device is behind. When the role moves to another device, the
previous device's view is no longer current: the sync state in the status bar
reports the list as out of date until the new serving device has compared the
group, so a handoff never leaves an outdated "all synced" on screen. See
[Group status and verification](file-list.md#group-status-and-verification) for
how that appears in the window.

## Search server

An optional helper (an **HSYNC Rendezvous**) that only lets devices on different
networks find each other. It never carries or stores your files. With no
search server, the app uses mDNS on the local network.

A search server can be **protected** (*private*, or protecting its buckets):
it then only lets in devices that know the group's key. The app earns that key
from the **Shared password** in the Connection tab (direct mode) — there is no separate token. See
[Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).

## Trust and fingerprints

Every server and device proves its identity with a certificate. The first time,
the app asks whether to trust its **fingerprint** — a short code that names that
identity — and remembers it; a later change is reported as a possible
man-in-the-middle and asks again. See
[Trust, fingerprints and identity checks](choose-trust.md).

## Conflict copy

When two devices really change the same file at the same time, one version wins
and the other is kept next to it as `_conflicted_copy_`, so nothing is lost. See
[conflict resolution](https://github.com/albertsdk/hsync-client/blob/main/docs/internal/conflict-resolution.md).

## Sync state

For each folder, outside the synced directory, the app keeps a small database of
merge bases and deletion markers. When it becomes inconsistent the folder keeps
re-syncing or reports phantom conflicts; see
[Reset the sync state](reset-sync-state.md).

## Simulation Mode

A preview-only run: the app compares the two sides and shows the summary without
transferring or deleting anything. See
[Start, watch and stop a sync](sync-basics.md#start-a-sync).
