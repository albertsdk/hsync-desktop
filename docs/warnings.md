# Warnings and notifications

HSYNC Desktop tells you what is happening in four places, from the least to the
most intrusive. Knowing which is which saves you from chasing problems that are
not there.

<img src="assets/screens/18-notifications.png" alt="A transient toast and a persistent warning banner in the main window" width="640">

## How the app tells you things

| Where | What it is | Stays until |
| ----- | ---------- | ----------- |
| **Toast** (bottom-right) | A transient message: searching for devices, connection result, "nothing to sync", a Send/Receive while a sync is running, and a warning or an error as it happens. | It auto-hides. |
| **Problems badge** (status bar) | The conditions that still hold: a transfer that gave up (named by file), a degraded watcher, a share with no primary device, no network on this device, a search server whose identity changed, deletions paused by the deletion protection. | The condition heals — or you dismiss it. |
| **Desktop notification** | The same warning or error, shown by the operating system **only while the window is in the background**. | It follows your system notification settings. |
| **Log panel** | Every message, including the ones shown as toasts. | Until you clear it (a new sync appends, it does not erase). |

Errors and warnings always appear **in the app window**, whatever your
notification preference; the preference only controls the operating-system
notifications.

Everything you read there — toasts, the problems badge, desktop notifications — is
written in the language chosen under
[Settings → General → Appearance](settings-general.md#appearance), including the
advice a warning carries: the app phrases the condition the sync engine reports, so
a message never mixes two languages. The **log panel** is the exception: it is the
technical record and keeps the engine's own wording, which is what to attach to a
bug report or look up in [Troubleshooting](troubleshooting.md) when a toast is not
enough.

A third, quieter kind exists: a **notice**. It reports a fact about how the
session is running — for example that the devices are reached through the data
relay instead of a direct path — so it appears as a toast and never becomes a
problem: there is nothing to fix and nothing to dismiss.

### The problems badge

A notification is a moment; a problem is a state. A transfer that gave up, a
watcher running in polling mode, a share nobody serves do not stop being true
when the toast fades — so the window keeps them in one place, the **problems
badge** at the right of the status bar. It is hidden while nothing is wrong.

- It shows how many problems hold and takes the colour of the worst of them.
- Its tooltip and its menu **name every one** — a failed transfer lists the file
  and the reason, so you never have to guess which file it was.
- Choosing a problem **selects the log line** that reported it.
- Some problems are **settled from the menu**. When deletion protection stops a
  cycle because the folder lost every file it tracked (an unmounted drive looks
  the same as a wipe), the menu offers **Delete the files on the other
  devices…**: it shows what would be removed, asks once, and then lets the sync
  propagate that removal for a single cycle. Every device keeps its copy in its
  own trash, and a second incident asks again.
- When a problem carries a remedy (a kernel limit to raise, a setting to change),
  the menu offers **Open guide**, so the advice is still there after the toast has
  gone.
- It **clears itself**: a file that transfers successfully leaves the list, a
  cycle that reports nothing left to move empties it, a watcher restored to
  inotify or a group that elects a primary removes its entry. What you see is
  what is still true — never a warning about something that is already fixed.
- **Dismiss all** drops the list when you have read it.

The same rule holds for the log: it is the record of everything that happened,
while the badge is what is wrong right now.

## Is everything in sync?

The status bar answers the question the connection dot cannot: **are the files
the same everywhere?** It reads one of:

- `Checking…` — a comparison is running.
- `Waiting for inventory` — a device is connected but has not yet said what it
  holds.
- `No devices` — there is nothing to compare against yet.
- `All files in sync` — nothing is pending.
- `2 to download · 1 to send` (or `3 change(s) pending` for deletes and renames) —
  work is left.

A device that serves the share as **primary** answers for the whole group: with
more than one device connected, the counts are those of the device **furthest
behind**, so `All files in sync` means every device is aligned. Its tooltip lists
each device with what it still has to receive (`↓`) or send (`↑`), and its file
list shows `Synced · 2/3` for a file that only some devices have.

While it reports pending work the text is clickable: the click opens
[Compare](sync-basics.md#compare), the plan behind those counts.

### When was the last sync?

Right after that state the bar names the moment of the **last successful** sync,
in relative form: `Last sync 3 min ago`. Pointing at it shows the date and time,
and the details card (the button at the right of the bar) keeps both moments in
absolute form:

- **Last successful sync** — the last cycle that finished with no failed
  transfer. A run that only checked the file sets does not move it: checking is
  not transferring.
- **Last attempt** — the last cycle or run, marked `failed` when it did not
  complete cleanly. When it is newer than the last success the bar says so
  (`Last sync 3 min ago · last attempt failed`) instead of showing a fresh time
  for a run that did not work; the reasons stay in the problems badge above.
  Conflicts that failed nothing keep the time and add a `⚠` to the bar, because a
  tooltip cannot carry that warning on its own.

Both survive closing the app: they are kept for each share, so reopening it
answers with the moment the sync really happened rather than the moment the
window opened. A share that has never synced says `No sync recorded yet`, and a
file that the engine has no record for shows `—` in
[its details](file-list.md#moving-around).

## Warnings during a sync

A **warning** is something the sync keeps running through, for example:

- the file watcher degraded to polling because the system ran out of inotify
  resources;
- a search server could not be reached while device discovery retried;
- a search server refused the group token (`token_required`) because the
  **Shared password** in the Connection tab does not match the key configured on the
  server — there is no token to type; see
  [Troubleshooting → The search server refuses the shared password](troubleshooting.md#the-search-server-refuses-the-shared-password-token_required);
- free disk space fell below the configured reserve;
- the shared folder is no longer accessible (drive unplugged, network mount
  dropped);
- the group clock has no usable basis, or this device's clock is not aligned
  with the serving device, so conflicting edits are resolved by content instead
  of by modification time (see below).

### Conflicts are resolved by content, not by time (`clock`)

The most recent edit keeps the original name only when the group's clock has a
basis this device can use. A LAN group has one basis: the device that serves as
primary. With no SNTP source and no search server that device declares its own
clock the basis (`local`); a slave measures the round trip and adopts it only
when the two clocks agree within the conflict-resolution tolerance. The app
raises two clock warnings:

- **`clock_unanchored`** — no basis is reachable at all. The app logs
  `[CLOCK DEGRADED]` and resolves conflicting edits by content (nothing is lost:
  the losing version is kept as a `_conflicted_copy_`).
- **`clock_mismatch`** — the serving device's local basis is reachable, but this
  device's clock is outside the tolerance. The app logs `[CLOCK MISMATCH]` and
  publishes no corrected timestamp rather than mixing a second clock into the
  group.

Both disappear by themselves when a usable basis is adopted again. The remedy
names the fix: align the clocks, or give the serving device an SNTP source. See
[Troubleshooting → Conflicts are resolved by content, not by time](troubleshooting.md#conflicts-are-resolved-by-content-not-by-time).

A **clock step** — this device's system clock changing during a run — appears as a
clock warning too, but it carries no remedy: the app re-establishes the local
basis (or re-anchors to the group's measured reference) on the spot.

### The data relay could not be paired (`relay_unavailable`)

Only with a search server. Two devices that no port map can reach directly
(strict NAT / CGNAT — mobile data, hotspots) still try to sync *through* the
node. When the node cannot pair that relay, the app keeps the run going and
shows a warning whose remedy names what to do: a public endpoint on the
**primary** device (UPnP) or the node's data relay enabled (it is **on by
default** — check that the operator did not start it with `--no-relay` or
`HSYNC_RENDEZVOUS_RELAY=0`). See
[Troubleshooting → Devices stay on "Connecting…"](troubleshooting.md#devices-stay-on-connecting-or-flip-to-disconnected-though-the-search-server-is-fine).

### The router refused the automatic port mapping (`upnp`)

With **Open the port on my router automatically** (UPnP) on, a router that does
answer UPnP may still refuse the mapping — or refuse to restore it after a
reboot. The client keeps the run going, the device stays reachable on the local
network, and the warning names the port whose manual forward fixes it. While the
device serves as primary the client re-checks the mapping periodically, so a
router reboot that dropped it is repaired automatically; if the router never
accepts one, the warning stays until you forward the port or enable UPnP/IGD on
the router. Whether the refusal comes from the router or from a firewall on this
computer, and what to change on each side, is in
[Troubleshooting → The router refused the automatic port mapping](troubleshooting.md#the-router-refused-the-automatic-port-mapping-upnp_refused).

### The network has no UPnP gateway (a notice, not a warning)

A phone hotspot, a guest network or a router with UPnP switched off offers no
gateway the app could open the port on, so nothing you do on this device would
change it. The devices still sync through the search server's data relay, so the
app shows a brief **notice** instead: no UPnP gateway was found, and the port has
to be forwarded by hand on the router if devices on other networks cannot reach
this one. It never appears in the problems badge and never raises a desktop
notification, even if it happens on every start.

### A device is reached through the relay (a notice, not a warning)

When two devices behind strict NAT can be introduced by the search server but no
direct path opens between them, the sync runs through the node's data relay and
the app shows a brief **notice**: the devices are reached through the data relay.
There is nothing to fix — the run works — so it never appears in the problems
badge and never raises a desktop notification, even if it happens on every start.

### This device has no network

If the computer loses every network route (cable unplugged, Wi-Fi off, no
hotspot), the app says so in the badge — **No network connection** — instead of
searching for devices that cannot be found. It reconnects on its own as soon as a
network comes back, so the only thing to check is the connection itself.

A warning that heals itself — real-time changes queued faster than they could be
sent, a file that kept changing while it was being sent, files that could not be
read and are retried by the next scan — shows as a brief toast instead and never
as a notification. Each distinct warning is reported once per ten minutes, so a
condition that comes and goes does not fill the screen; the log keeps every
occurrence.

## Warnings before a sync

Four checks can stop a start or a deletion phase. This is what they mean and
what to do:

- **File Deletion Risk** — the folder holds files and the **Receive only** sync
  type can delete the ones that exist only on this device, because deletions made
  on the other device are applied here too. Check the folder and confirm to
  continue. It is the only posture that asks: a bidirectional run uploads the
  files that exist only here, **Send only** never deletes on this device,
  Simulation Mode only previews and the **Never delete files on this device** policy cannot
  remove anything, so none of them ever prompts.
  Tick **Don't warn me again for this folder and these settings** to stop it for
  the folder and the configuration you confirmed: another folder, or a changed
  sync type, deletion policy or direct-mode settings, asks again. **Settings → Advanced →
  Maintenance → Show the deletion-risk warning again** brings it back.
  Neither choice weakens the run: the plan is always listed before it is applied
  and its deletions are confirmed there, and the mass-deletion guard still pauses
  a cycle that would remove too many files.
  See [Choose what happens to deleted files](choose-deletion-policy.md).
- **Deletions skipped (deletion protection)** — a cycle wanted to delete more
  local files than **Stop after this many deletions** or **Stop when this share of files would be deleted** allow.
  Those deletions were skipped and the sync kept running; a later cycle retries
  them. If the removal is expected, raise the limits in *Settings → Advanced*;
  otherwise check the primary device or the source first.
- **Deletion protection stopped this cycle** — this device's own folder emptied
  itself: it still tracks files but the disk holds none, which is what an
  unmounted drive looks like. The cycle stopped before changing anything and
  nothing was sent to the other devices. Reconnect the drive; if you did remove
  everything on purpose, confirm it from the ⚠ problems badge (*Delete the files
  on the other devices…*) — the limits above do **not** unlock this case.
- **The sync folder has no `.hsyncfolder` marker** — a folder that still has sync
  history lost its hidden marker file, so the app stops synchronising it whole
  rather than writing the marker into what may be an empty mount point (which
  would be read as "every file was deleted"). Reconnect the drive or share, and
  it resumes by itself. If the folder was replaced on purpose, use **Reset sync
  state** (it also records the marker again).
- **No shared password** — with an empty shared password the app confirms before
  starting, because reads are open to anyone who can reach this device. Set the
  password in the Connection tab to stop the prompt; see [Secrets](secrets.md).
- **A sync plan awaits confirmation** — an automatic start (auto-sync on startup
  or launch at login) stops when the plan it computed would delete files:
  nothing is applied and the app says so (under **Synchronisation events** in
  *Settings → General → Notifications*). Open the window and use
  **Compare** or **Start** to review that plan and confirm it. See
  [Compare](sync-basics.md#compare).

## Trust prompts while running

While a direct sync runs, the app may prompt you when a device presents an
unrecognised or changed certificate fingerprint:

- **Pairing required** — strict pairing refuses a first-seen fingerprint. Trust it
  (after verifying it out of band) or ignore it.
- **Fingerprint changed** — a previously pinned device now presents a different
  fingerprint, possibly a man-in-the-middle. Trust the new fingerprint, forget the
  stored key, or ignore it.

Accepting a fingerprint pins it in the client's trust store, so the app and the
`hsync` command line see the same keys. The full explanation is in
[Trust, fingerprints and identity checks](choose-trust.md).

## Badges in the window

- **Simulation — no changes** — Simulation Mode is on; runs only preview.
- **Deletions kept** — the **Never delete files on this device** policy is active.
- **— Simulation** in the title bar while Simulation Mode is on.
- **Status dot on the connection icon** — amber while a link is being established, red on a
  connection problem, grey when the sync is stopped. A red or grey warning replaces the mode
  icon while it is shown, so the connection mode never shows through it.

## When the connection is lost

A link that was up and then drops — the server or a peer device becomes
unreachable — raises a **Disconnected** notification (a toast in the window, and
a system notification while it is in the background) and the status dot reads
**Waiting…**. The notification does not fire on the first silent moment: the app
gives the link a few seconds to recover (a retry, a Wi-Fi handover, a heartbeat
gap), and announces the loss only if it stays down. Recovery is automatic: the
client keeps retrying and, as soon as the network is back, the link is
re-established and the dot returns to **Connected** — no restart needed. A drop
is reported **once**.

A device that never connected, and a **primary** (the device the others sync
from) that has no peer connected right now, are not lost connections: the primary
waits for the next device either way, keeps the last known state of your files,
and stays silent — even when it was connected a moment ago.

This notification follows the **Connection problems** switch in
*Settings → General → Notifications*.

## Controlling notifications

In **Settings → General → Notifications** you can switch system notifications off
entirely, and choose which events raise one: **Errors**, **Warnings**,
**Connection problems**, **Synchronisation events**, **Devices and role changes**.
The switches are greyed out while system notifications are off. In-app toasts and
banners are not affected.

## How sync notifications are grouped

A desktop notification is an interruption, so the app never raises one per file.
Files that arrive together — a first copy of a folder, a batch of edits, a whole
rename — leave as **one** notification carrying their number; a single file that
arrives on its own is named, because that file is the whole news. A cycle that
moved nothing says nothing: the periodic check keeps running in the background and
stays silent. Two summaries are never closer than about a minute, so a slow trickle
of files cannot turn into a toast every few seconds either.

The per-file detail is not lost: every transfer is in the file list, and every
message is in the log panel.

## Pausing notifications

The tray menu has a **Notifications** entry with **Pause for 30 minutes**,
**Pause for 1 hour** and, while a pause runs, **Resume notifications**. A pause
silences every desktop notification for that long — errors included — because it is
you asking for quiet. Nothing is hidden: warnings and errors still appear in the
window, stay in the problems badge while the condition holds, and are written to
the log panel.

## Related

- [Log Labels](log-labels.md) — the messages the log panel can show.
- [Troubleshooting](troubleshooting.md) — the common symptoms and what to check.
