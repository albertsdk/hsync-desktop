# The Connection settings

The **Connection** page is where you say **how this device reaches the others**:
device to device with no server (**Direct mode**) or through a central **HSYNC
server** (**Server mode**). A setup uses one of them; switching later keeps every
value of the other, so nothing has to be typed again.

Open it with **Shares → <share> → Connection** (**File → Manage shares…**, select the
share, then the **Connection** tab). The tab shows the groups of the selected
mode only. On the active share, the controls that change the connection are
disabled while its sync runs — except **Time servers**, which apply at the next
start. Another share stays editable meanwhile.

The groups appear in this order: **Connection mode**, then the Direct mode
groups — **Group**, **Clock**, **Finding devices**, **Role and security** and
**Sharing with devices** — or the Server mode groups — **Server** and
**Certificates**. Role and security, Sharing with devices and Certificates appear
only when **Show advanced options** is on (in the Shares window footer); a few
extra rows appear *inside* Group, Finding devices and Server when it is on.

> Not sure which mode to use? See
> [Choose how your devices connect](choose-connection.md).

## Connection mode

<img src="assets/screens/06a-connection-mode.png" alt="Shares window, Connection tab: the two connection modes" width="616" style="background: #f0f0f0;">

Two exclusive options:

- **Direct mode** — sync directly between your devices, with no server. A search
  server only helps devices on different networks find each other.
- **Server mode** — sync through a central HSYNC server: address, credentials and
  identity checks.

On a fresh install the app starts in **Direct mode**.

<img src="assets/screens/06-settings-p2p.png" alt="Shares window, Connection tab in Direct mode" width="640">

### Direct mode · Group

<img src="assets/screens/06b-connection-group.png" alt="Shares window, Connection tab: the Group section of Direct mode" width="616" style="background: #f0f0f0;">

Your devices sync only with devices that use the **same group name**, and the
shared password is what authorises changes in the group.

- **Group name** — leave it empty to put this device in the "no group" partition:
  it then syncs only with devices that also left it empty. Use the same name on
  every device of your group: letters, digits, `.`, `_` and `-`, starting with a
  letter or a digit, at most 63 characters. Any other name is refused under the
  field and the previous one stays in use.
- **Shared password** — the password shared by the devices in the group (at least
  12 characters). The same password on every device is what lets them connect.
  A **protected search server** checks this same password: there is no separate
  token — see
  [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).
  Generate one with `openssl rand -hex 16` and copy it to every device.
- **Show group key…** — appears under the password while a search server is
  set. It reveals the masked line to add to the server's key file, so the server
  recognises this group; see
  [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).
  Without a shared password the button says so instead.
- If you change the password while a search server is configured, a warning
  appears: the server's key file must be updated too (use **Show group key…**),
  or the server refuses the group. Saving a changed password asks before going
  ahead.
- **Port** (advanced) — the fixed listening port in Direct mode (`0` =
  automatic).

Without a shared password the app asks for confirmation before every start:
devices are not authenticated and reads are open to anyone who can reach this
one.

### Direct mode · Clock

The operating system's time service is the normal clock source; this section is
an override for a device that must use a specific server (an internal NTP, an
air-gapped network).

- **Time servers** — comma-separated SNTP servers used to measure the clock offset
  between devices; an entry may carry a port (`ntp.local:123`). Empty uses **no
  public time servers**: the serving device's own clock is the group basis.
  Configure this only when you need an externally measured source. An edit made
  while a sync runs applies at the next start, and a note under the field says so.

The section is always visible while **no search server** is configured;
otherwise it is behind **Show advanced options**.

### Direct mode · Finding devices

<img src="assets/screens/06c-connection-finding-devices.png" alt="Shares window, Connection tab: the Finding devices section" width="616" style="background: #f0f0f0;">

This is where devices on **different networks** are told how to find each other.

- **Search servers (optional)** — the address of one or more search servers (an
  HSYNC Rendezvous): `host`, `host:port`, `[IPv6]` or `[IPv6]:port`, several
  separated by commas. Leave it empty to find devices on the local network only
  (mDNS). While you type, the field suggests the search servers this device
  already knows: those your other Direct-mode configurations use and those it
  already trusts. The cloud button inside the field lists them all; the setup
  wizard's search-server field offers the same list.
- **Identity check** — how the app checks the search server's identity before
  trusting it: `Automatic (recommended)` (default: uses a saved fingerprint, else
  a certificate the system trusts, else remembers the first one it sees),
  `Ask on first use`, `Require the saved identity`, or `Don't verify
  (insecure)`. See [Trust, fingerprints and identity checks](choose-trust.md).
- **Manage trusted servers & devices…** — list, add and remove the search servers,
  the server and the device fingerprints the app trusts. The `hsync` command line
  uses the same store.
- **Test connection** — contacts the configured search servers and shows the
  certificate fingerprint they present. It proves the address is reachable and
  saves nothing.

When **Show advanced options** is on, this group also shows:

- **Device search timeout** — how long to wait for device discovery.
- **Connection to the search server** — `Automatic (recommended)` races the fast
  UDP path and the compatible TCP one; `Fast only (UDP)` and `Compatible only
  (TCP)` pin one transport. Pick `Compatible only (TCP)` when the network filters
  UDP.
- **Open the port on my router automatically** — ask the router (UPnP) to open
  the listening port so other networks can reach this device. It only takes
  effect with a search server set. On a network with no gateway (a hotspot, a
  guest network) the app says so in a brief notice; when the router refuses the
  mapping it shows a warning naming the port to forward by hand. See
  [Troubleshooting → The router refused the automatic port mapping](troubleshooting.md#the-router-refused-the-automatic-port-mapping-upnp_refused).
- **Exclude the local network** — find devices only through the search servers,
  ignoring the local network (mDNS). Useful on a shared network or when the local
  interface is a VPN; it requires a search server.

### Direct mode · Role and security

This group appears only when **Show advanced options** is on (in the Shares window).

<img src="assets/screens/06d-connection-role-security.png" alt="Shares window, Connection tab: the Role and security section" width="616" style="background: #f0f0f0;">

In a group, one device is the **primary** (it serves the files) and the others are
**secondary**. See [Key concepts](concepts.md#primary-and-secondary-role-direct-mode).

- **Prefer primary role** — a preference, not a guarantee: a device that is
  already serving as primary keeps the role. It only applies to the **Keep
  aligned (Send & Receive)** sync direction, and the app offers to fix the
  incompatibility as soon as you combine the two, also when you return to Direct
  mode with a direction chosen in Server mode.
- **Never become primary** — this device always stays secondary.
- **Identity check** — how this device trusts a primary it has never seen:
  `Automatic (recommended)` (default: uses a saved fingerprint, else remembers
  the first one it sees), `Ask on first use` (confirm the fingerprint on first
  contact) or `Require the saved identity` (refuse until you pin it). There is
  no "don't verify" option here, and a changed fingerprint is always refused.
  Pins are reviewed under **Manage trusted servers & devices…**.

### Direct mode · Sharing with devices

This group appears only when **Show advanced options** is on (in the Shares window).

<img src="assets/screens/06e-connection-direct-advanced.png" alt="Shares window, Connection tab: the Sharing with devices section" width="616" style="background: #f0f0f0;">

These options let the other devices help move the files instead of always going
through the primary.

- **Serve files to other devices** — serve file blocks to the other devices, so
  they can skip the primary.
- **Download from other devices** — fetch file blocks from the other devices, not
  only from the primary.
- **Publish the file index** — tell the primary what this device already holds.
- **Max simultaneous reads from other devices** — 1 to 32.
- **Max devices per file** — 1 to 8.

<img src="assets/screens/07-settings-server.png" alt="Shares window, Connection tab in Server mode" width="640">

### Server mode · Server

<img src="assets/screens/07a-connection-server.png" alt="Shares window, Connection tab: the Server section" width="616" style="background: #f0f0f0;">

- **Server address** — hostname, IP or `host:port` of the HSYNC server, e.g.
  `my-nas` or `my-nas:9753`: `https://` and port 9753 are implied. Leave it empty
  to use Direct mode only.
- **API key** — the account token (`hs_<id>_<secret>`), entered through a
  dedicated dialog and kept in your OS credential store; see
  [Secrets](secrets.md).
- **Identity check** — how the app checks the server's identity: `Automatic
  (recommended)` (default: uses a saved fingerprint, else a certificate the system
  trusts, else remembers the first one it sees), `Ask on first use`, `Require the
  saved identity` or `Don't check (not recommended)`. See
  [Trust, fingerprints and identity checks](choose-trust.md).
- **Manage trusted servers & devices…** — the **HSYNC servers** store: the
  fingerprints this device trusts.
- **Test connection** — checks that the server answers. It saves nothing and
  sends no credentials.
- **Request timeout** (advanced) — how long to wait for one HTTP request to the
  server, in seconds. Raise it on a slow or high-latency link.

**What happens when you save.** Changing the Share ID or the API key makes the
app ask the server about the share before saving. When the share does not exist,
or your account cannot access it, you can **create the share on the server**,
save without creating it, or cancel. A share is never created implicitly: the
first sync stops if the share does not exist. When the account already owns as
many shares as the server allows, the app names the limit and asks you to delete
one or raise it. When another account already uses the name, the app asks you to
choose a different one. After several such names, the server makes you wait
before creating a share again, and the app tells you for how many minutes. To use a share owned by somebody else, ask its owner (or the
server administrator) to add you as a member; without a membership the server
answers *not found*. See
[Roles and Permissions](https://github.com/albertsdk/hsync-server/blob/main/docs/roles-and-permissions.md)
for the server side.

### Server mode · Certificates

This group appears only when **Show advanced options** is on (in the Shares window).

<img src="assets/screens/07b-connection-certificates.png" alt="Shares window, Connection tab: the Certificates section" width="616" style="background: #f0f0f0;">

A fresh server answers with a **self-signed certificate** unless you installed a
real one. Two options cover that:

- **Skip certificate check (insecure)** — stop verifying TLS. It removes the
  protection against a machine impersonating the server: keep it for a trusted
  network only, and prefer pinning the identity above. With an API key set, the
  app asks for confirmation first, because the key would be sent to a server
  whose identity is not verified.
- **Certificate authority file** — point the app at the certificate file the
  server uses (type the path or pick it with the folder button), so its chain
  verifies normally. This is the clean choice for a
  self-signed server on a network you control. If the file is missing or is not
  a certificate, **Test connection** says so and the sync does not start.

## Common mistakes

- **The API key is refused but the address is right.** The key must belong to the
  server administrator or to a member of that share.
- **`Test connection` succeeds and the sync still fails.** The test only proves
  the endpoint answers; a rejected key or a missing share shows up on the first
  run.
- **Devices on the same network are found, the remote one is not.** In Direct
  mode that is a search server problem: check **Search servers** above, then
  [Troubleshooting → Devices are not found in Direct mode](troubleshooting.md#devices-are-not-found-in-direct-mode).
- **The search server refuses the group after a password change.** Update the
  server's key file with the new **Show group key…** line, or restore the old
  password.

## Where to go next

- [The Sync settings](settings-sync.md) — the folder, the direction and the
  deletions.
- [Choose how your devices connect](choose-connection.md) — if you are still
  choosing between the two modes.
- [Configuration](configuration.md) — the Shares and Preferences windows, and where settings are kept.
