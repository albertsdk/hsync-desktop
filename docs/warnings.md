# Warnings and notifications

HSYNC Desktop tells you what is happening in four places, from the least to the
most intrusive.

<img src="assets/screens/18-notifications.png" alt="A transient toast and a persistent warning banner in the main window" width="640">

## How the app tells you things

| Where | What it is | Stays until |
| ----- | ---------- | ----------- |
| **Toast** (bottom-right) | A transient message: searching for devices, connection result, "nothing to sync", and a warning or an error as it happens. | It auto-hides. |
| **Problems badge** (status bar) | The conditions that still hold: a transfer that gave up (named by file), a degraded watcher, a share with no primary device, no network on this device, a search server whose identity changed, deletions paused by the deletion protection. | The condition heals, a new run starts, the engine process ends — or you dismiss it. |
| **Desktop notification** | The same warning or error, shown by the operating system **only while the window is in the background**. | It follows your system notification settings. |
| **Log panel** | Every message, including the ones shown as toasts. | Until you clear it (a new sync appends, it does not erase). |

Errors and warnings always appear **in the app window**, whatever your
notification preference; the preference only controls the operating-system
notifications.

Toasts, the problems badge and desktop notifications are written in the language
chosen under [Preferences → General → Appearance](preferences.md#appearance).
The **log panel** keeps the engine's own wording: attach it to a bug report or
look it up in [Troubleshooting](troubleshooting.md) when a toast is not enough.

A **notice** is a quieter kind of message. It reports a fact about how the
session is running, for example that the devices are reached through the data
relay. It appears as a toast and never becomes a problem: there is nothing to
fix.

### The problems badge

A notification is a moment; a problem is a state. The **problems badge** at the
right of the status bar keeps what is still wrong, after the toast has faded. It
is hidden while nothing is wrong.

- It shows how many problems hold and takes the colour of the worst of them.
- Its tooltip and its menu **name every one**; a failed transfer lists the file
  and the reason.
- Choosing a problem **selects the log line** that reported it.
- When a problem carries a remedy (a kernel limit to raise, a setting to
  change), the menu offers **Open guide**.
- Some problems are **settled from the menu**. When deletion protection stops a
  cycle because the folder lost every file it tracked (an unmounted drive looks
  the same as a wipe), the menu offers **Delete the files on the other
  devices…**: it shows what would be removed, asks once, and then lets the sync
  propagate that removal for a single cycle. Every device keeps its copy in its
  own trash, and a second incident asks again.
- It **clears itself** when the condition is fixed.
- **Dismiss all** drops the list when you have read it.

## Is everything in sync?

The status bar answers a question the connection dot cannot: **are the files
the same everywhere?** It reads one of:

- `Checking…` — a comparison is running.
- `Waiting for inventory` — a device is connected but has not yet said what it
  holds.
- `No devices` — there is nothing to compare against yet.
- `All files in sync` — nothing is pending.
- `2 to download · 1 to send` (or `3 changes pending` for deletes and renames) —
  work is left. A direction with nothing to move is left out (`1 to send`).
- Nothing — no sync is running and nothing has been compared yet.

With more than one device connected, the counts are those of the device
**furthest behind**, so `All files in sync` means every device is aligned. Its
tooltip lists each device with what it still has to receive (`↓`) or send (`↑`),
and the file list shows `Synced · 2/3` for a file that only some devices have.

While work is pending the text is clickable: it opens
[Compare](sync-basics.md#compare), the plan behind those counts.

### When was the last sync?

Right after that state the bar shows the **last successful** sync in relative
form: `Last sync 3 min ago`. Pointing at it shows the date and time, and the
details card (the button at the right of the bar) shows both moments in
absolute form:

- **Last successful sync** — the last cycle that finished with no failed
  transfer. A run that only checked the file sets does not move it.
- **Last attempt** — the last cycle or run, marked `failed` when it did not
  complete cleanly. When it is newer than the last success the bar says so
  (`Last sync 3 min ago · last attempt failed`); the reasons stay in the problems
  badge. Conflicts that failed nothing keep the time and add a `⚠` to the bar.

Both are kept for each share and survive closing the app. A share that has never
synced says `No sync recorded yet`, and a file the engine has no record for
shows `—` in its details.

## Warnings during a sync

A **warning** is something the sync keeps running through, for example:

- the file watcher degraded to polling because the system ran out of inotify
  resources;
- a search server could not be reached while device discovery retried;
- a search server refused the group token (`token_required`) because the
  **Shared password** on the Connection tab does not match the key configured on
  the server; see
  [Troubleshooting → The search server refuses the shared password](troubleshooting.md#the-search-server-refuses-the-shared-password-token_required);
- free disk space fell below the configured reserve;
- the shared folder is no longer accessible (drive unplugged, network mount
  dropped);
- two names differ only by upper/lower case (`Report.txt` and `report.txt`) and
  cannot both exist on this device, which ignores case: rename one of them on
  the device that has both;
- the group clock has no usable basis, or this device's clock is not aligned
  with the serving device (see below).

A warning that heals itself (real-time changes queued faster than they could be
sent, a file that kept changing while it was being sent, files that could not be
read and are retried by the next scan) shows as a brief toast only. Each
distinct warning is reported once per ten minutes; the log keeps every
occurrence.

### Conflicts are resolved by content, not by time (`clock`)

The most recent edit keeps the original name only when the group's clock has a
basis this device can use. When it has none, conflicting edits are resolved by
content and nothing is lost: the losing version is kept as a
`_conflicted_copy_`. Two warnings tell you why:

- **`clock_unanchored`** — no basis is reachable at all. The log shows
  `[CLOCK DEGRADED]`.
- **`clock_mismatch`** — this device's clock is too far from the serving
  device's. The log shows `[CLOCK MISMATCH]`.

Both disappear by themselves when a usable basis is adopted again. The remedy
names the fix: align the clocks, or give the serving device an SNTP source. See
[Troubleshooting → Conflicts are resolved by content, not by time](troubleshooting.md#conflicts-are-resolved-by-content-not-by-time).

### The data relay could not be paired (`relay_unavailable`)

Only with a search server. Two devices that no port map can reach directly
(strict NAT / CGNAT — mobile data, hotspots) still try to sync *through* the
search server. When it cannot pair that relay, the run goes on and the warning's
remedy says what to do: a public endpoint on the **primary** device (UPnP), or a
search server that relays your group. It relays groups protected by a shared
password; without one, only if its operator started it with
`--relay-open-buckets`. `--no-relay` or `HSYNC_RENDEZVOUS_RELAY=0` switch the
relay off altogether. See
[Troubleshooting → Devices stay on "Connecting…"](troubleshooting.md#devices-stay-on-connecting-or-flip-to-disconnected-though-the-search-server-is-fine).

### The router refused the automatic port mapping (`upnp_refused`)

With **Open the port on my router automatically** (UPnP) on, a router may
answer UPnP but still refuse the mapping, or refuse to restore it after a
reboot. The device stays reachable on the local network, and the warning names
the port to forward by hand. It clears itself once the router accepts a mapping.
For what to change on the router and on this computer, see
[Troubleshooting → The router refused the automatic port mapping](troubleshooting.md#the-router-refused-the-automatic-port-mapping-upnp_refused).

### Notices: no UPnP gateway, or a device reached through the relay

Two situations show a brief **notice** instead of a warning. They never appear
in the problems badge and never raise a desktop notification, even if they
happen on every start:

- **No UPnP gateway** (a phone hotspot, a guest network, a router with UPnP
  switched off): the devices can still sync through the search server's data
  relay, when it relays your group (see above).
  If devices on other networks cannot reach this one, forward the port by hand
  on the router.
- **Reached through the relay**: two devices behind strict NAT could be
  introduced by the search server but no direct path opened, so the sync runs
  through the node's data relay. The run works; there is nothing to fix.

### This device has no network

If the computer loses every network route (cable unplugged, Wi-Fi off, no
hotspot), the badge says "This device has no network connection: discovery and
sync are paused until one returns." The app reconnects on its own as soon as a
network comes back.

## Warnings before a sync

Six checks can stop a start or a deletion phase. This is what they mean and
what to do:

- **File deletion risk** — the folder holds files and the **Receive only** sync
  direction can delete the ones that exist only on this device, because deletions made
  on the other device are applied here too. Check the folder and confirm to
  continue. **Receive only** is the only direction that asks. Tick **Don't warn me again for this
  folder and these settings** to stop it for the folder and the configuration you
  confirmed: another folder, or a changed sync direction, deletion policy or
  direct-mode settings, asks again. **Preferences → General → Warnings → Reset
  dismissed warnings** brings it back from the next sync. Either way the plan is listed and
  its deletions are confirmed before they are applied. See
  [Choose what happens to deleted files](choose-deletion-policy.md).
- **Deletions skipped (deletion protection)** — a batch of incoming deletions is
  larger than **Stop after this many deletions** or **Max deletions percent**
  allow (both in **Shares → Deleted files → Deletion protection**; 0 disables a
  rule). Those deletions were skipped and the sync kept running; a later cycle
  retries them. If the removal is expected, raise the limits there; otherwise
  check the primary device or the source first.
- **Deletion protection is holding deletions** — a large batch of files
  disappeared from this device's folder and was not sent to the other devices;
  uploads and downloads go on. If the folder lost *every* file (which is what an
  unmounted drive looks like), the whole cycle stops instead. Reconnect the drive
  or restore the files; if you removed them on purpose, confirm from the ⚠
  problems badge (*Delete the files on the other devices…*).
- **The sync folder has no `.hsyncfolder` marker** — a folder that still has sync
  history lost its hidden marker file, so the app stops synchronising it rather
  than writing the marker into what may be an empty mount point (which would be
  read as "every file was deleted"). Reconnect the drive or share, and it resumes
  by itself. If the folder was replaced on purpose, use **Reset sync history**
  (**Shares → Advanced → Maintenance**; it also records the marker again).
- **No shared password** — with an empty shared password the app confirms before
  starting, because reads are open to anyone who can reach this device. Set the
  password on the Connection tab to stop the prompt; see [Secrets](secrets.md).
- **A sync plan awaits confirmation** — an automatic start (auto-sync on startup
  or launch at login) stops when its plan would delete files: nothing is applied
  and the app says so (under **Sync events** in **Preferences → Notifications**). Open the window and use **Compare** or **Start** to review
  the plan and confirm it. See [Compare](sync-basics.md#compare).

## Trust prompts while running

While a direct sync runs, the app may prompt you when a device presents an
unrecognised or changed certificate fingerprint:

- **Confirm new device** — strict pairing refuses a first-seen fingerprint.
  **Trust** it (after verifying it out of band) or choose **Don't trust**.
- **Fingerprint changed** — a previously pinned device now presents a different
  fingerprint, possibly a man-in-the-middle. **Trust** the new fingerprint,
  **Forget key**, or choose **Don't trust** to change nothing.

The full explanation is in
[Trust, fingerprints and identity checks](choose-trust.md).

## Badges in the window

- **Simulation — no changes** — Simulation mode is on; runs only preview.
- **Deletions kept** — the **Never delete files on this device** policy is active.
- **— Simulation** in the title bar while Simulation mode is on.
- **Status dot on the connection icon** — amber while a link is being established,
  red on a connection problem, grey when the sync is stopped.

## When the connection is lost

A link that was up and then drops raises a **Disconnected** notification (a toast
in the window, and a system notification while it is in the background) and the
status dot reads **Waiting…**. The app gives the link 15 seconds to recover
before announcing the loss, and reports a drop **once**. Recovery is automatic:
when the network is back the dot returns to **Connected**, with no restart.

A device that never connected, and a **primary** (the device the others sync
from) with no peer connected right now, are not lost connections: the primary
waits for the next device and stays silent.

## Controlling notifications

In **Preferences → Notifications** you can switch system notifications off
entirely, and choose which events raise one: **Errors**, **Warnings**,
**Connection problems**, **Sync events**, **Devices and role changes**.
The switches are greyed out while system notifications are off. In-app toasts and
banners are not affected.

Deletion protection, a share with no primary device, a primary role conflict, a
duplicate identity, an unsafe path, an insecure device and **Disconnected** follow **Connection
problems**; engine warnings follow **Warnings**; the message that a sync plan
awaits confirmation follows **Sync events**.

## How sync notifications are grouped

The app never raises one desktop notification per file. Files that arrive
together leave as **one** notification carrying their number; a single file that
arrives on its own is named. A cycle that moved nothing says nothing, and two
summaries are never closer than about a minute. Every transfer is still in the
file list, and every message is in the log panel.

## Pausing notifications

The tray menu has a **Notifications** entry with **Pause for 30 minutes**,
**Pause for 1 hour** and, while a pause runs, **Resume notifications**. A pause
silences every desktop notification for that long — errors included. Warnings and
errors still appear in the window, stay in the problems badge while the condition
holds, and are written to the log panel.

## Related

- [Log Labels](log-labels.md) — the messages the log panel can show.
- [Troubleshooting](troubleshooting.md) — the common symptoms and what to check.
