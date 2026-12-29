# Key concepts

The words the app uses, in the order you meet them. Each entry points to the
page that goes deeper.

## Share

A **share** is one folder kept in sync, under an identifier, the **Share ID** —
the folder name on an HSYNC server, or the name devices use in Direct mode.
Devices that must see the same content use the **same Share ID**. The **share
label** is the name this device shows in its share list; it is local and can
differ on every device. The folder on *this* computer can be somewhere else:
that location is the **Local folder** (**Shares → Sync**).

## Connection mode

**Server mode** syncs through a central **HSYNC server**; **Direct mode** syncs
your devices directly, with no server. See
[Choose how your devices connect](choose-connection.md).

## Group (Direct mode)

The **group name** keeps separate sets of devices apart: devices sync only with
others using the **exact same group name**. An empty group name is its own "no
group" set. The group name is not a secret — the shared password is.

## Primary and secondary role (Direct mode)

In Direct mode one device serves the files to the others: the **primary**. The
others are **secondary**. **Prefer primary role** asks for that role and
**Never become primary** removes the device from the election (both are advanced
options: turn on **Show advanced options** in the Shares window). The role
appears in the status bar's **Details ▾** popover once it is decided. The log
still calls this role "master".

When the role moves to another device, the status bar reports the list as out of
date until the new primary has compared the group. See
[Group status and verification](file-list.md#group-status-and-verification).

## Search server

An optional helper (an **HSYNC Rendezvous**) that lets devices on different
networks find each other. It never stores your files. When two devices cannot
connect directly, it can relay their data: the data stays encrypted between the
devices, so the server cannot read it. It relays groups protected by a shared
password, and open ones only if its operator allows it. Without a search server,
the app finds devices on the local network.

A protected search server only lets in devices that know the group's key: the
**Shared password** in **Shares → Connection** (Direct mode). See
[Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).

## Trust and fingerprints

Every server and device proves its identity with a certificate. The first time,
the app asks whether to trust its **fingerprint** — a short code that names that
identity — and remembers it; a later change is reported as a possible
man-in-the-middle and asks again. See
[Trust, fingerprints and identity checks](choose-trust.md).

## Conflict copy

When two devices change the same file at the same time, one version wins and the
other is kept next to it as `_conflicted_copy_`, so nothing is lost. See
[conflict resolution](https://github.com/albertsdk/hsync-client/blob/main/docs/internal/conflict-resolution.md).

## Sync state

For each folder, outside the synced directory, the app keeps a small database
used to merge changes and track deletions. When it becomes inconsistent the
folder keeps re-syncing or reports phantom conflicts; see
[Reset the sync history](reset-sync-state.md).

## Simulation mode

A preview-only run: the app compares the two sides and shows the summary without
transferring or deleting anything. See
[Start, watch and stop a sync](sync-basics.md#start-a-sync).
