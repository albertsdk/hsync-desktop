# Troubleshooting

Symptoms, what they mean, and what to try first. The warnings that appear while a
sync runs are explained in
[Warnings and notifications](warnings.md).

## A sync does not start

When the engine cannot start — or stops with a fatal error instead of syncing —
the app shows an error dialog with the reason the engine reported and writes the
same message to the log panel, instead of failing silently. One frequent reason is
the folder's instance lock: the engine refuses to work beside another live `hsync`
process on the same folder, because two processes would corrupt each other's sync
state. The message "Another hsync process is already syncing …" names that process
(the pid in parentheses) and means it is *still running* — the lock is released as
soon as that process exits.

If the message appears right after you pressed Stop, the leftover is a process
this app no longer tracks. The bundled engine is a self-extracting executable:
a startup wrapper spawns the real engine underneath it, and an older build ended
only the wrapper, orphaning the engine and the folder lock with it. Recent
versions stop the whole process tree, so keep the app up to date. To unblock a
stale run right away, quit the app, then end the leftover process — replace `PID`
with the pid from the message:

```bash
kill PID
```

If the pid in the message no longer exists (the process died while you were
looking at it), the lock freed itself — just start again. If the process refuses
to exit within a few seconds, force it:

```bash
kill -9 PID
```

On Linux and macOS, to sweep every leftover engine in one go when several runs
left one behind:

```bash
pkill -f 'hsync (server|p2p) -p '
```

On Windows, end the process from Task Manager → Details instead. Read the log
line first; the labels it can contain are in [Log Labels](log-labels.md).

Every line in the panel has the same shape —
`<timestamp> - [<pid>] [<source>] LEVEL: message` — where `<source>` is the
engine's device id or `[desktop]` for the app's own messages, and the timestamp
is UTC. Attach the whole panel (or the log file) to a bug report: one format
means one reading, whichever side wrote the line.

## A control is greyed out

Your sync engine does not support that feature — the tooltip names the option it
is missing. Update the app (every package ships a matching engine) and the control
becomes available.

## The file watcher degrades to polling (inotify limits)

The banner about the file watcher degrading to polling (or needing more watches or
instances) means the system ran out of the Linux inotify limits your user may hold.
The sync keeps running in a slower polling mode and the watcher recovers by itself
once the limits free up. The diagnosis commands and the per-platform remedy are in
the client guide:
[The file watcher degrades to polling (inotify limits)](https://github.com/albertsdk/hsync-client/blob/main/docs/troubleshooting.md#the-file-watcher-degrades-to-polling-inotify-limits).

The other warnings the app can raise during a sync (an unreachable discovery
server, low disk space, a folder that became unavailable) are listed in
[Warnings and notifications](warnings.md#warnings-during-a-sync).

## The window closed but the sync kept running

Closing the window hides it to the tray and a run continues. Use the tray menu to
show the window again, or **Quit** to stop the sync (the app asks for confirmation
first). Without a system tray the window really closes; see
[Start, watch and stop a sync → Start the app](sync-basics.md#start-the-app).

## Local files are about to be deleted

The **File Deletion Risk** prompt and the **Deletions skipped** warning are
explained in
[Warnings and notifications](warnings.md#warnings-before-a-sync), with the
acknowledgement that silences the prompt and the control that brings it back.

## Deletion protection stopped the sync after a folder emptied

This one is different from *Deletions skipped*: the status shows no error, nothing
moves in either direction, and the ⚠ problems badge says deletions were stopped
because **the folder is empty while hsync still tracks files** in it.

- **Why.** Every file the folder tracks disappeared from disk at once. That is
  either an unmounted drive (the mount point stays behind as an empty directory)
  or a deliberate wipe, and the two cannot be told apart — so the cycle stops
  before deleting anything, here or on the other devices.
- **If the drive was only unmounted** (a NAS volume, a USB disk, a network
  mount), reconnect it. The next cycle finds the files again, keeps the sync
  state, and deletes nothing.
- **If you really removed everything**, open the ⚠ problems badge and choose
  **Delete the files on the other devices…**, then confirm: hsync propagates the
  removal for a single cycle, and each device moves its copy into its own trash
  first (see [Warnings and notifications](warnings.md#the-problems-badge)).
  Raising the limits under Settings → Sync does **not** unlock this case.
- If the folder is empty and you want to keep it empty, the sync resumes as soon
  as the content is back or the removal is confirmed; a device that never deletes
  anything (policy **Keep deletions**) cannot reach this state.

## Devices are not found in Direct mode

- Every device must use the **same group name** (a device with no group only sees
  other no-group devices) and the **same share name** — see
  [Key concepts → Share](concepts.md#share).
- The devices must be on the same network, with mDNS allowed through the
  firewall.
- Devices on different networks need a **search servers** set in the Connection tab (direct mode).
- If a search server is set but cannot be reached, the app warns you and keeps
  working on the local network — devices on this network are still found. The
  server only adds devices on *other* networks.
- The connection icon's tooltip names the **discovery channel** in use (local
  network, search server, or both, with the server address): check it before
  changing anything.
- If the badge reads **No network connection**, this computer has no network at
  all: fix the cable or Wi-Fi. The app reconnects on its own as soon as one
  comes back.
- A shared password is only needed to authorize writes.

## The search server's identity changed

The app refuses a search server that presents a different certificate than the
one trusted before (a reinstall, a replaced node, or an impostor) and says so in
the connection badge. Verify the new fingerprint out of band before trusting it
again: the procedure is in
[Trust, fingerprints and identity checks](choose-trust.md#where-to-review-what-is-trusted).

## Devices stay on "Connecting…" (or flip to "Disconnected") though the search server is fine

Two devices can *find* each other through the search server (the log keeps
saying `refresh ok (1 peer(s))`) yet never *link*: the file traffic between
them cannot flow. The search server only introduces the peers — it does not
carry the sync in most cases — so the remaining step is for the two devices to
reach each other.

Common causes, in order:

1. **Better to enable the link through a public endpoint.** On the device that
   acts as **primary**, open *Settings → Direct mode → Open the port on my router
   automatically* (UPnP). Without a port the router can forward, devices on
   other networks cannot dial in. If the network offers no UPnP gateway at all
   (a hotspot, a guest network) the app says so in a brief notice; if the router
   refuses the mapping, the warning names the port to forward by hand — see
   [The router refused the automatic port mapping](#the-router-refused-the-automatic-port-mapping-upnp_refused).
2. **The data relay needs to be active on the search server.** If neither
   device has a publicly reachable port (both behind strict NAT — mobile
   data, hotspots, CGNAT), the sync can run *through* the search server.
   The operator must run it with the data relay **enabled** (the default; check
   that `--no-relay` or `HSYNC_RENDEZVOUS_RELAY=0` were not set). The app shows a
   warning that names this case and a remedy when it cannot pair the relay.
3. **Same group + share + password** — re-check the checklist in the previous
   section; a mismatch still shows `refresh ok` because discovery is separate
   from the link.

If you see a warning containing `[RELAY]` and `could not relay the data plane`,
read its remedy: it says whether to open a port on the primary or to enable the
relay on the search server. See
[Warnings → The data relay could not be paired](warnings.md#the-data-relay-could-not-be-paired-relay_unavailable).

## The router refused the automatic port mapping (`upnp_refused`)

With **Open the port on my router automatically** on, the router answers the UPnP
discovery and then refuses to map the port — or it loses the mapping after a
reboot and will not take it back. The app keeps the sync running and this device
stays reachable on the local network; what does not work is a device on
*another* network dialling in. The warning names the port (`PORT` below), the
client re-checks the mapping periodically, and the warning clears itself as soon
as the router accepts one.

Two very different things can be behind it, and the router's own page tells them
apart: **open the router's port-mapping table** (its admin page → port
forwarding / virtual server / NAT, and its UPnP section) and look for an entry
for this computer's LAN address and `PORT`.

**The entry is missing, or the router rejects the request — the block is on the
router.** Enable **UPnP / IGD** (some routers call the switch *Universal Plug and
Play*, *NAT-PMP* or *UPnP IGD*) and turn off its *secure mode* / ACL, which
restricts who may create mappings. If the firmware does not offer it, or keeps
refusing, forward the port yourself:

- choose a fixed **Port** in *Settings → Direct mode → Group → Port* — an
  automatic port (`0`) changes at every start, so a forward would stop matching
  it;
- create the forward `TCP PORT → this computer's LAN IP`, port `PORT`, and
  reserve that address with a DHCP reservation so the forward keeps pointing at
  this computer;
- then turn **Open the port on my router automatically** off: the app stops
  retrying a mapping the router will not create, and its warning goes with it.

**The entry is there and peers still cannot connect — the block is on this
computer.** The router did map the port, so the inbound traffic dies locally: a
firewall or a security suite drops it, or the app was never allowed to reach the
router. Check the listening socket and the firewall:

```bash
ss -ltnp | grep PORT    # → one listener on PORT
sudo ufw status         # → the rule for PORT is listed
```

Allow the app and `PORT` for inbound traffic (and keep its outbound traffic
allowed) in the local firewall. On Windows the first start asks for the network
permission: grant it for the **private** network and add an inbound rule for the
app in Defender Firewall; on macOS allow it under *System Settings → Network →
Firewall → Options*. A VPN client or a virtual adapter (Docker, VirtualBox) also
makes the app discover the gateway on an interface the router does not know:
turn on *Settings → Direct mode → Exclude the local network*, or disconnect the
VPN, then check again.

**The router is behind another NAT (CGNAT).** If its WAN address is private
(`10.…`, `172.16.…`–`172.31.…`, `192.168.…`, or `100.64.…`–`100.127.…`), the
public address belongs to the carrier, which forwards nothing: no mapping or
forward made on this router can be reached from the Internet. The devices still
sync through the search server's data relay — see
[Warnings → The data relay could not be paired](warnings.md#the-data-relay-could-not-be-paired-relay_unavailable).

## Direct mode authentication failed

A device you are syncing with requires a shared password that this device is
missing or has differently. The app stops and opens the password prompt so you can
enter the correct one (it is saved and the sync retries); the password must be
identical on every device in the group.

<img src="assets/screens/17-credentials.png" alt="The password dialog opened after an authentication failure" width="480">

## The shared password is rejected

The Connection tab accepts a **shared password** in direct mode (at least 12 characters; the
client derives the group key from it) or a **raw group key** (at least 32
characters). A shorter value is refused at startup. Generate a password with
`openssl rand -hex 16` and use the exact same string on every device in the group.
See [Secrets](secrets.md).

## Conflicts are resolved by content, not by time

Two devices edited the same file while apart, and the version that kept the
original name is not the one edited later. The log contains `[CLOCK MISMATCH]`
or `[CLOCK DEGRADED]` and the window shows a **clock** warning.

The most recent edit wins only when the group's clock has a basis this device can
use; otherwise the deterministic content tie-break decides. A LAN group uses one
basis — the device that serves as primary. With no SNTP source and no search
server, that device declares its own clock the basis; each slave measures the
round trip and adopts it only within the conflict-resolution tolerance. If the
clocks agree, nothing needs to be configured. If this device reports
`clock_mismatch`, align its clock with the serving device; for an externally
measured basis, set an SNTP source in **Clock → Time servers**
(`HSYNC_NTP_HOSTS`, off by default), or reach a search server, whose answer
carries a coarse clock reference. The **Clock** section is always visible while
no search server is configured, and moves behind **Show advanced options** once
one is. Set the time source on the device that serves the group (or on every
device that may become primary); nothing needs to be configured on the other
devices. The client reads the list when the sync starts, so a change made while
it runs shows a note under the field and applies at the next restart. Each
warning appears once per episode, disappears by itself when a usable basis is
adopted again, and `[CLOCK SYNC]` in the log names the anchor, the measured
offset and its error.

## The search server refuses the shared password (`token_required`)

A protected search server (a *private* node, or one that protects its
buckets) only introduces devices that know the group's key. When the key does
not match, the app keeps the run going but shows a warning that reads
`Rendezvous <server> refused the lease frame: token_required`.

There is **no token to type**: the app derives the key from the **Shared
password** in the Connection tab, so a `token_required` warning means that password
does not match the key configured on the search server.

To fix it:

1. Open *Settings → Direct mode → Shared password*.
2. Enter the **same password** that was used to create the key on the server
   (ideally the password the rest of the group already uses).
3. Start the sync again. If the warning returns, the server's key was not
   derived from that password. To get the value to give the operator, use
   **Settings → Direct mode → Finding devices → Show group key…** (only shown
   when a search server is configured) — it shows the `bucket=<key>` line
   masked, with a reveal toggle and a Copy button, ready to add to the
   server's key file (see
   [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password)).
   If you already changed the Shared password in the settings, the app reminds
   you about this same line before applying.

## A device's fingerprint changed, or pairing is required

These are the trust prompts; they appear when a device presents a new or changed
certificate. What to do is in
[Trust, fingerprints and identity checks](choose-trust.md).

## TLS errors in Server mode

Verify the server address and its certificate. Enable **Skip certificate check**
only on a trusted network, for a self-signed server; for a permanent setup use the
**Certificate authority file** setting instead.

## What command does the app run?

**Help → Engine command…** shows two separate views:

- **Last run** — the exact command the app started in this session, without its
  internal `-fd` options: those carry handles that exist only inside the app, so
  they would be useless anywhere else. The `HSYNC_*` environment is shown too,
  with any secret value appearing as `****`. This is the view to attach to a bug
  report.
- **Run it elsewhere** — a template built from the current share settings, for
  running the same synchronization on another machine. It deliberately omits the
  app's internal pipe options. Replace the ALL-CAPS placeholder
  (`YOUR_SHARED_PASSWORD`, `YOUR_GROUP_KEY` or `YOUR_API_KEY`) with your
  credential, save the environment block as `hsync.env` in the directory you run
  from, and keep that file private. Use the same engine version as the app
  (**Help → About**), make the folder and certificate-authority paths match the
  target machine, and make sure it has the saved connection identity: with
  strict verification, a missing saved identity is refused. On Windows, run the
  copied command in PowerShell.

The copy buttons copy each block as displayed; nothing is uploaded.

## Where are the logs?

The **Log** panel in the main window is the live view. To keep a file, set
*Settings → Advanced → Log file*; enable **Detailed log output** for verbose
lines. The action labels are documented in [Log Labels](log-labels.md).

## Advanced: from source and unusual platforms

- **Sync engine not found.** Packaged builds always bundle the engine, so this
  only happens in a source run: the GUI looks for the binary bundled in the build,
  on `PATH`, or in `../hsync-client/dist/<os>-<arch>/`. Build the client from the
  sibling checkout or install it so it is on `PATH` — see
  [From source](getting-started-source.md).
- **The Windows build does not start under Wine.** The console shows
  `err:module:import_dll Library icuuc.dll … not found`, followed by
  `Qt6Core.dll … not found`. Nothing is missing from the download: the Qt runtime
  in the Windows build links against the ICU library that ships with Windows, and
  Wine/CrossOver does not provide it, so the process stops before the app starts.
  Use a Windows 10 (version 1809 or later) or Windows 11 x64 host, or install the
  native package for your system — see [Getting Started](getting-started.md).

## Getting help

- [Support](../SUPPORT.md) — where to ask and what to include.
- [Open an issue](https://github.com/albertsdk/hsync-desktop/issues) with the log
  excerpt, your OS and the app and engine versions (**Help → About**).
- The client's
  [troubleshooting guide](https://github.com/albertsdk/hsync-client/blob/main/docs/troubleshooting.md)
  covers the sync-engine behaviour behind the GUI.
