# Choose how your devices connect

HSYNC Desktop reaches your files in one of two ways, called **modes**. Pick the
one that matches where your devices are and who should hold the authoritative
copy. Both live in **Settings → Connection**, where the choice sits at the top of
the page and only the selected mode's settings are shown. The two modes are compatible with each other only in the sense that a device
can be switched later; a given setup uses one or the other.

| | **Server mode** | **Direct mode** |
| --- | --- | --- |
| Needs an always-on server | Yes — an HSYNC server | No |
| Authoritative copy lives | On the server | On one of your own devices (the *primary*) |
| Devices on the same network | Works | Works, with no server at all |
| Devices on different networks | Works | Works with a search server to find each other |
| Typical use | Backup, sharing a folder with a team | Keeping your own devices in sync |

<img src="assets/screens/10-wizard-purpose.png" alt="The wizard's Purpose step, where the two families are chosen" width="640">

## Which one should I pick?

- **One copy to protect, or several people editing the same folder** → **Server
  Mode**. The server is always reachable and holds the share.
- **Your own devices, mostly on the same Wi-Fi** → **Direct mode**. One device
  becomes the primary and serves the others; no server needed.
- **Your own devices on different networks** → **Direct mode plus a discovery
  server**. The search server only helps the devices find each other; it never
  carries or stores your files. If the server is protected, it also checks the
  group's shared password (no separate token) — see
  [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).
  On a network that filters UDP, pick **TLS/TCP only** in the discovery section:
  the rendezvous also speaks `rdv/1` over TLS/TCP, with the same certificate.
- **Not sure yet** → in the [Setup wizard](setup-wizard.md), press **Help me
  choose**: it asks a few short questions and preselects the matching mode for
  you.

## The words you will meet

- **Server mode** talks to a central **HSYNC server** using an account key.
- **Direct mode** connects your devices directly. In a group, one device is the
  **primary** (it serves the files) and the others are **secondary**.
- A **search server** (an *HSYNC Rendezvous*) is the optional helper that lets
  devices on different networks find each other.

See [Key concepts](concepts.md) for these terms in more detail.

## Where the mode is chosen

The mode is the first thing the [Setup wizard](setup-wizard.md) asks. To change it
later, use the wizard again or the **Direct mode** / **Server mode** choice in
**Settings → Connection** — every field is documented in
[The Connection settings](settings-connection.md).

## Where to go next

- [Your first sync](first-sync.md) — the guided path, end to end.
- [Set up with the wizard](setup-wizard.md) — the four common cases, step by step.
- [The Connection settings](settings-connection.md) — every setting of both modes.
- [Trust, fingerprints and identity checks](choose-trust.md) — how devices prove
  who they are.
