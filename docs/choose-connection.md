# Choose how your devices connect

HSYNC Desktop reaches your files in one of two **modes**. Pick the one that
matches where your devices are and who should hold the authoritative copy. The
choice sits at the top of **Shares → Connection**, which shows only the
selected mode's settings.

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
  mode**. The server is always reachable and holds the share.
- **Your own devices, mostly on the same Wi-Fi** → **Direct mode**. One device
  becomes the primary and serves the others; no server needed.
- **Your own devices on different networks** → **Direct mode plus a search
  server**. The search server helps the devices find each other and never
  stores your files; when they cannot connect directly, it can relay their
  encrypted data without being able to read it (for groups with a shared
  password, or for any group if its operator allows it). A protected search
  server also checks the group's shared password — see
  [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).
  On a network that filters UDP, set **Connection to the search server** to
  **Compatible only (TCP)** (**Shares → Connection → Direct mode → Finding
  devices**; turn on **Show advanced options** in the Shares window first).
- **Not sure yet** → in the [Setup wizard](setup-wizard.md), press **Not sure? Help me
  choose**: it asks a few short questions and preselects the matching mode.

The words used here (primary, secondary, search server) are explained in
[Key concepts](concepts.md).

## Where the mode is chosen

The [Setup wizard](setup-wizard.md) asks first. To change it later, use the
wizard again or the mode choice at the top of **Shares → Connection** — every
field is documented in [The Connection settings](settings-connection.md).

## Where to go next

- [Your first sync](first-sync.md) — the guided path, end to end.
- [Set up with the wizard](setup-wizard.md) — the four common cases, step by step.
- [Trust, fingerprints and identity checks](choose-trust.md) — how devices prove
  who they are.
