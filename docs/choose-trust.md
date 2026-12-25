# Trust, fingerprints and identity checks

When HSYNC Desktop connects to another device, a search server or a sync
server, it first checks **that it is talking to the right one**. Each proves its
identity with a certificate, and the app remembers the "fingerprint" of that
certificate — a short code that uniquely names it.

## What a fingerprint is, and why you are asked

A fingerprint is like a serial number for a device's identity: if it changes,
the app can no longer be sure it is the same machine you trusted before. So the
first time the app meets a device or server it may ask you to **trust** the
fingerprint it sees, and later it warns you if the same name presents a
*different* one.

Verifying a fingerprint **out of band** (reading it on the other device, in
person, or over a channel you trust) is what makes the trust meaningful. A
changed fingerprint is always treated as suspicious — possibly a
man-in-the-middle — and is never accepted silently.

The prompts and the list of trusted devices show a device's **name** next to its
full **device ID**. The name is chosen by the device's owner and proves nothing:
decide on the fingerprint.

## The prompts you may see

<img src="assets/screens/16-trust-prompt.png" alt="A trust prompt asking whether to trust a fingerprint that was refused" width="520">

- **Confirm new device** — strict pairing refused a device seen for the first
  time. Choose **Trust** (after checking the fingerprint) or **Don't trust**.
  The fingerprint is shown in a fixed-width font, split into four short lines,
  so you can compare it line by line with what the other device shows; you can
  also select and copy it.
- **Fingerprint changed** — a device you had trusted now presents a different
  fingerprint. You can **Trust** the new one, **Forget key** (the stored one),
  or choose **Don't trust** to change nothing.
- **Server identity** and **Search server identity** — at the start of a sync,
  a server or search server the app has not trusted yet shows its fingerprint
  the same way, with **Trust** and **Don't trust**.

Accepting pins the fingerprint in the shared store, so the app and the `hsync`
command line agree on what is trusted.

## Choosing how strict to be

The three identity checks — **server**, **search server** and **primary
device** — use the same names and idea. The last row is not offered everywhere:
**Don't verify (insecure)** exists only for the search server, **Don't check
(not recommended)** only for the server, and the primary device check has no
such option.

| Behaviour | What it means | Good for |
| --------- | ------------- | -------- |
| **Automatic (recommended)** (default) | Use the best check available: a saved fingerprint, else a certificate the operating system trusts (a real CA), else remember the first fingerprint. A later change is always refused. | Most people: works with public-CA and self-signed endpoints without a question. |
| **Ask on first use** | Show the fingerprint and ask on first contact; refuse later changes. | Confirming every new endpoint yourself. |
| **Require the saved identity** | Only accept a fingerprint you have already pinned. | Strict setups: nothing new is trusted by chance. |
| **Don't verify (insecure)** / **Don't check (not recommended)** | Accept any fingerprint. | Never, unless you fully control the network. |

**Automatic** is the right choice for almost everyone. For a self-signed server
or search server it remembers the first fingerprint and shows a non-blocking
notice with the code; verify it under **Manage trusted servers & devices…** when
you can. A later change is still refused.

The same rule applies when you save the settings and in the setup wizard's
**Test connection** and **Create the share on the server** actions: the key is
only sent over a verified or pinned connection, and a certificate that no longer
matches the one you remembered is refused.

The Debian package of the HSYNC Server generates a self-signed certificate; its
fingerprint is shown by `sudo hsync-server admin tls fingerprint` on the server
host.

The **search server** is optional, so its identity check never blocks a sync: if
it cannot be reached when a sync starts, the app warns you and keeps syncing on
the local network, and stops using the server until you pin its fingerprint. The
**sync server** has no alternative path, so an unreachable or refused one keeps
the sync from starting.

## Where to review what is trusted

<img src="assets/screens/15-trusted-keys.png" alt="Manage trusted servers and devices dialog with tabs per mode" width="640">

Open **Shares → Connection** and press **Manage trusted servers &
devices…** (in both Direct mode and Server mode). It lists the fingerprints
stored for the current mode — **Search servers** and **Devices** in Direct mode,
**HSYNC servers** in Server mode — with the date they were added, and lets you
add or remove entries. A device whose name is not known yet shows `—`.

## Related

- [Choose how your devices connect](choose-connection.md) — server vs Direct mode.
- [Warnings and notifications](warnings.md) — the runtime security prompts.
- [Troubleshooting](troubleshooting.md) — when authentication fails.

## Temporary shares

A [temporary share](temporary-sharing.md) trusts only the creator named by the
invite: the joining device accepts exactly that creator's fingerprint. There is
no first-use prompt and no unauthenticated mode. Because the pin and the session
key come from the invite, deliver it over a channel you trust; the pin proves
the creator, not the individual participants.
