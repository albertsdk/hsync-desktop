# Troubleshooting

Symptoms, what they mean, and what to try first. The warnings that appear while a
sync runs are explained in
[Warnings and notifications](warnings.md).

## A sync does not start

When the engine cannot start, or stops with a fatal error, the app shows an error
dialog with the reason and writes the same message to the log panel. A frequent
reason is the folder's instance lock: only one `hsync` process may work on a
folder. The message "Another hsync process is already syncing …" names that
process (the pid in parentheses) and means it is *still running*; the lock is
released as soon as it exits.

If the message appears right after you pressed Stop, a leftover process remains.
Recent versions stop the whole process tree, so keep the app up to date. To
unblock it right away, quit the app, then end the leftover process (replace `PID`
with the pid from the message):

```bash
kill PID
```

If the pid no longer exists, the lock freed itself: just start again. If the
process does not exit within a few seconds, force it:

```bash
kill -9 PID
```

On Linux and macOS, to sweep every leftover engine in one go:

```bash
pkill -f 'hsync (server|p2p) -b '
```

On Windows, end the process from Task Manager → Details instead. Read the log
line first; the labels it can contain are in [Log Labels](log-labels.md).

Every line in the panel has the same shape —
`<timestamp> - [<pid>] [<source>] LEVEL: message` — where `<source>` is the
engine's device id or `[desktop]` for the app's own messages, and the timestamp
is UTC. Attach the whole panel (or the log file) to a bug report.

## A control is greyed out

The installed sync engine does not support that option, and its tooltip says
so. Update the app (every package ships a matching engine).

## The file watcher degrades to polling (inotify limits)

The banner about the file watcher degrading to polling (or needing more watches or
instances) means the system ran out of Linux inotify limits. The sync keeps
running in a slower polling mode and recovers by itself once the limits free up.
The commands and the per-platform remedy are in the client guide:
[The file watcher degrades to polling (inotify limits)](https://github.com/albertsdk/hsync-client/blob/main/docs/troubleshooting.md#the-file-watcher-degrades-to-polling-inotify-limits).

Other warnings (unreachable search server, low disk space, a folder that became
unavailable) are in
[Warnings and notifications](warnings.md#warnings-during-a-sync).

## The window closed but the sync kept running

Closing the window hides it to the tray and a run continues. Use the tray menu to
show the window again, or **Quit** to stop the sync (the app asks for confirmation
first). Without a system tray the window really closes; see
[Start, watch and stop a sync → Start the app](sync-basics.md#start-the-app).

## Local files are about to be deleted

The **File deletion risk** prompt and the **Deletions skipped** warning are
explained in
[Warnings and notifications](warnings.md#warnings-before-a-sync).

## Deletion protection stopped the sync after a folder emptied

This is different from *Deletions skipped*: nothing moves in either direction, and
the ⚠ problems badge says deletions were stopped because **the folder is empty
while hsync still tracks files** in it.

- **Why.** Every tracked file disappeared from disk at once. That is either an
  unmounted drive (the mount point stays behind as an empty directory) or a
  deliberate wipe, and the two cannot be told apart, so the cycle stops before
  deleting anything, here or on the other devices.
- **If the drive was only unmounted** (a NAS volume, a USB disk, a network
  mount), reconnect it. The next cycle finds the files again and deletes nothing.
- **If you really removed everything**, open the ⚠ problems badge, choose
  **Delete the files on the other devices…** and confirm: the removal is
  propagated for a single cycle, and each device moves its copy into its own
  trash first (see [Warnings and notifications](warnings.md#the-problems-badge)).
  The limits under **Shares → Deleted files → Deletion protection** do not apply
  to a folder that lost every file.

## Devices are not found in Direct mode

- Every device must use the **same group name** (a device with no group only sees
  other no-group devices) and the **same Share ID** — see
  [Key concepts → Share](concepts.md#share).
- The devices must be on the same network, with mDNS allowed through the
  firewall.
- Devices on different networks need **search servers** set in **Shares → Connection → Direct mode → Finding devices**. If the server cannot be reached,
  the app warns you and devices on this network are still found.
- The connection icon's tooltip names the **discovery channel** in use (local
  network, search server, or both): check it before changing anything.
- If the badge reads **No network connection**, fix the cable or Wi-Fi; the app
  reconnects on its own.
- A shared password is only needed to authorize writes.

## The search server's identity changed

The app refuses a search server that presents a different certificate than the
one trusted before (a reinstall, a replaced node, or an impostor) and says so in
the connection badge. Verify the new fingerprint out of band before trusting it:
see
[Trust, fingerprints and identity checks](choose-trust.md#where-to-review-what-is-trusted).

## Devices stay on "Connecting…" (or flip to "Disconnected") though the search server is fine

Two devices can *find* each other through the search server (the log keeps
saying `refresh ok (1 peer(s))`) yet never *link*. The search server only
introduces the peers, so the two devices must be able to reach each other.

Common causes, in order:

1. **Better to enable the link through a public endpoint.** On the device that
   acts as **primary**, open **Shares → Connection → Direct mode → Finding
   devices** and make sure **Open the port on my router automatically** (UPnP) is
   on — it is on by default when a search server is set (advanced option: turn on
   **Show advanced options** in the Shares window first). Without a port
   the router can forward, devices on other networks cannot dial in. If the
   router refuses the mapping, the warning names the port to forward by hand; see
   [The router refused the automatic port mapping](#the-router-refused-the-automatic-port-mapping-upnp_refused).
2. **The search server must relay your group.** If neither device has a
   publicly reachable port (both behind strict NAT — mobile data, hotspots,
   CGNAT), the sync can run *through* the search server. It relays groups
   protected by a shared password; without one, only if its operator started it
   with `--relay-open-buckets`. Its data relay must not be switched off
   (`--no-relay` or `HSYNC_RENDEZVOUS_RELAY=0`).
3. **Same group + share + password** — re-check
   [Devices are not found in Direct mode](#devices-are-not-found-in-direct-mode);
   a mismatch still shows `refresh ok`.

If you see a warning containing `[RELAY]` and `could not relay the data plane`,
read its remedy: open a port on the primary, or make sure the search server
relays your group. See
[Warnings → The data relay could not be paired](warnings.md#the-data-relay-could-not-be-paired-relay_unavailable).

## The router refused the automatic port mapping (`upnp_refused`)

With **Open the port on my router automatically** on, the router answers the UPnP
discovery and then refuses to map the port, or loses the mapping after a reboot.
The sync keeps running and this device stays reachable on the local network;
a device on *another* network cannot dial in. The warning names the port
(`PORT` below) and clears itself as soon as the router accepts a mapping.

Two different things can be behind it. **Open the router's port-mapping table**
(its admin page → port forwarding / virtual server / NAT, and its UPnP section)
and look for an entry for this computer's LAN address and `PORT`.

**The entry is missing, or the router rejects the request — the block is on the
router.** Enable **UPnP / IGD** (some routers call the switch *Universal Plug and
Play*, *NAT-PMP* or *UPnP IGD*) and turn off its *secure mode* / ACL. If the
firmware does not offer it, or keeps refusing, forward the port yourself:

- choose a fixed **Port** in **Shares → Connection → Direct mode → Group →
  Port** (advanced: turn on **Show advanced options** in the Shares window
  first); an automatic port (`0`) changes at every start;
- create the forward `TCP PORT → this computer's LAN IP`, port `PORT`, and
  reserve that address with a DHCP reservation so the forward keeps pointing at
  this computer;
- then turn **Open the port on my router automatically** off: the app stops
  retrying a mapping the router will not create, and its warning goes with it.

**The entry is there and peers still cannot connect — the block is on this
computer.** A firewall or a security suite drops the inbound traffic. Check the
listening socket and the firewall:

```bash
ss -ltnp | grep PORT    # → one listener on PORT
sudo ufw status         # → the rule for PORT is listed
```

Allow the app and `PORT` for inbound traffic in the local firewall. On Windows the first start asks for the network
permission: grant it for the **private** network and add an inbound rule for the
app in Defender Firewall; on macOS allow it under **System Settings → Network →
Firewall → Options**. A VPN client or a virtual adapter (Docker, VirtualBox) can make the app
use an interface the router does not know: turn on **Shares → Connection →
Direct mode → Finding devices → Exclude the local network** (advanced option),
or disconnect the VPN, then check again.

**The router is behind another NAT (CGNAT).** If its WAN address is private
(`10.…`, `172.16.…`–`172.31.…`, `192.168.…`, or `100.64.…`–`100.127.…`), no
mapping or forward made on this router can be reached from the Internet. The
devices can still sync through the search server's data relay, when it relays
your group — see
[Warnings → The data relay could not be paired](warnings.md#the-data-relay-could-not-be-paired-relay_unavailable).

## Direct mode authentication failed

A device you are syncing with requires a shared password that this device is
missing or has differently. The app opens the password prompt; enter the correct
one (it is saved and the sync retries). It must be identical on every device in
the group.

<img src="assets/screens/17-credentials.png" alt="The password dialog opened after an authentication failure" width="480">

## The shared password is rejected

The **Shared password** field (**Shares → Connection → Direct mode → Group**)
takes a shared password of at least 12 characters; a shorter value is refused at
startup. Generate one with `openssl rand -hex 16` and use the exact same string
on every device in the group.
See [Secrets](secrets.md).

## Conflicts are resolved by content, not by time

Two devices edited the same file while apart, and the version that kept the
original name is not the one edited later. The log contains `[CLOCK MISMATCH]`
or `[CLOCK DEGRADED]` and the window shows a **clock** warning.

The most recent edit wins only when the group's clock has a basis this device can
use; otherwise the content decides. A LAN group uses one basis: the device that
serves as primary. If the clocks agree, nothing needs to be configured. If this
device reports `clock_mismatch`, align its clock with the serving device; for an
externally measured basis, set an SNTP source in **Clock → Time servers**
(`HSYNC_NTP_HOSTS`, off by default), or reach a search server. The **Clock**
section is always visible while no search server is configured, and moves behind
**Show advanced options** once one is. Set the time source on the device that
serves the group (or on every device that may become primary). A change made
while the sync runs applies at the next restart. Each warning appears once per
episode and disappears by itself when a usable basis is adopted again;
`[CLOCK SYNC]` in the log names the anchor, the measured offset and its error.

## The search server refuses the shared password (`token_required`)

A protected search server only introduces devices that know the group's key.
When the key does not match, the app shows a warning that reads
`Rendezvous <server> refused the lease frame: token_required`.

There is **no token to type**: the key comes from the **Shared password** in the
Connection page, so the warning means that password does not match the key
configured on the search server.

To fix it:

1. Open **Shares → Connection → Direct mode → Group → Shared password**.
2. Enter the **same password** that was used to create the key on the server
   (the one the rest of the group uses), and check that the share name is the one
   the key was created for.
3. Start the sync again. If the warning returns, the server's key was not
   derived from that password and share name. To get the value to give the operator, use
   **Shares → Connection → Direct mode → Group → Show group key…**
   (only shown when a search server is configured): it shows the `bucket=<key>`
   line masked, with a reveal toggle and a Copy button, ready to add to the
   server's key file (see
   [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password)).

## A device's fingerprint changed, or pairing is required

These are trust prompts for a new or changed certificate. What to do is in
[Trust, fingerprints and identity checks](choose-trust.md).

## TLS errors in Server mode

Verify the server address and its certificate. Enable **Skip certificate check
(insecure)** only on a trusted network, for a self-signed server; for a
permanent setup use the **Certificate authority file** setting instead.

## What command does the app run?

**Help → Engine command…** shows two separate views:

- **Last run** — the exact command the app started in this session. The
  `HSYNC_*` environment is shown too, with any secret value appearing as `****`.
  This is the view to attach to a bug report.
- **Run it elsewhere** — a template built from the current share settings, for
  running the same synchronization on another machine. Replace the ALL-CAPS
  placeholder (`YOUR_SHARED_PASSWORD`, `YOUR_GROUP_KEY` or `YOUR_API_KEY`) with
  your credential, save the environment block as `hsync.env` in the directory you
  run from, and keep that file private. Use the same engine version as the app
  (**Help → About**), make the folder and certificate-authority paths match the
  target machine, and make sure it has the saved connection identity: with
  strict verification, a missing saved identity is refused. On Windows, run the
  copied command in PowerShell.

The copy buttons copy each block as displayed; nothing is uploaded.

## Where are the logs?

The **Log** panel in the main window is the live view. To keep a file, set
**Shares → Advanced → Logging → Log file** (turn on **Show advanced options** in
the Shares window first); for verbose lines, turn on **Preferences → Advanced →
Detailed log output**. The action labels are documented in [Log Labels](log-labels.md).

## Advanced: from source and unusual platforms

- **Sync engine not found.** This only happens in a source run. Build the client
  from the sibling checkout or install it so it is on `PATH` — see
  [From source](getting-started-source.md).
- **The Windows build does not start under Wine.** The console shows
  `err:module:import_dll Library icuuc.dll … not found`, followed by
  `Qt6Core.dll … not found`. Wine/CrossOver does not provide the ICU library
  that ships with Windows. Use a Windows 10 (version 1809 or later) or Windows 11 x64 host, or install the
  native package for your system — see [Getting Started](getting-started.md).

## Getting help

- [Support](../SUPPORT.md) — where to ask and what to include.
- [Open an issue](https://github.com/albertsdk/hsync-desktop/issues) with the log
  excerpt, your OS and the app and engine versions (**Help → About**).
- The client's
  [troubleshooting guide](https://github.com/albertsdk/hsync-client/blob/main/docs/troubleshooting.md)
  covers the sync-engine behaviour behind the GUI.
