# Trust, fingerprints and identity checks

When HSYNC Desktop connects to another device, a search server or a sync
server, it first checks **that it is talking to the right one**. Each of them
proves its identity with a certificate, and the app remembers the "fingerprint" of
that certificate — a short code that uniquely names it. This page explains the
choices in plain language.

## What a fingerprint is, and why you are asked

A fingerprint is like a serial number for a device's identity: if it changes, the
app can no longer be sure it is the same machine you trusted before. So the first
time the app meets a device or server it may ask you to **trust** the fingerprint
it sees, and later it will warn you if the same name presents a *different* one.

Verifying a fingerprint **out of band** (reading it on the other device, in
person, or over a channel you trust) is what makes the trust meaningful. A changed
fingerprint is always treated as suspicious — possibly a man-in-the-middle — and is
never accepted silently.

## The prompts you may see

<img src="assets/screens/16-trust-prompt.png" alt="A trust prompt asking whether to trust a fingerprint that was refused" width="520">

- **Pairing required** — strict pairing refused a device seen for the first time.
  Trust it (after checking the fingerprint) or ignore it. The prompt splits the
  fingerprint into four short lines of the same characters, so you can compare it
  line by line with what the other device shows.
- **Fingerprint changed** — a device you had trusted now presents a different
  fingerprint. You can trust the new one, **forget** the stored key, or ignore it.

Accepting pins the fingerprint in the shared store, so the app and the `hsync`
command line agree on what is trusted.

## Choosing how strict to be

The three identity checks — **server**, **search server** and **primary
device** — use the same names and the same idea:

| Behaviour | What it means | Good for |
| --------- | ------------- | -------- |
| **Automatic (recommended)** (default) | Use the best check the endpoint supports: an already-saved fingerprint, else a certificate the operating system trusts (a real CA), else remember the first fingerprint. A later change is always refused. | Most people: works with public-CA and self-signed endpoints without a question. |
| **Ask on first use** | Show the fingerprint and ask on first contact; refuse later changes. | When you want to confirm every new endpoint yourself. |
| **Require the saved identity** | Only accept a fingerprint you have already pinned. | Strict setups: nothing new is trusted by chance. |
| **Don't verify** | Accept any fingerprint. | Never, unless you fully control the network. |

**Automatic** is the right choice for almost everyone. For a self-signed server or
search server it remembers the first fingerprint and shows a non-blocking
notice with the code; verify that code under **Manage trusted servers &
devices…** when you can, and a later change is still refused.

The share and API-key check made when you save the settings — and the setup
wizard's **Test connection** and **Create the share on the server** actions —
follows the same rule: the key is only sent over a verified or pinned
connection, so a self-signed server is checked against its certificate and
remembered only once that check passes, and a certificate that no longer matches
the one you remembered is refused instead of accepted.

The `hsync` command line offers two extra modes for scripts — **Standard
verification** (a public CA only, nothing remembered) and **Accept automatically**
(remember the first fingerprint without a notice). They are not part of the
desktop menus.

The **sync server** uses the same **Automatic** default: it prefers a certificate
the operating system trusts (a reverse proxy with a real CA) and only falls back
to remembering the fingerprint when the server presents its own self-signed
certificate — which the HSYNC Server Debian package generates. Its fingerprint is
shown by `sudo hsync-server admin tls fingerprint` on the server host.

The **search server** is optional, so its identity check never blocks a sync: if
it cannot be reached when a sync starts, the app warns you and keeps syncing on
the local network, and it stops using the server until you pin its fingerprint.
The **sync server** has no alternative path, so an unreachable or refused one keeps
the sync from starting.

## Where to review what is trusted

<img src="assets/screens/15-trusted-keys.png" alt="Manage trusted servers and devices dialog with tabs per mode" width="640">

Open **Settings → Direct mode → Manage trusted servers & devices…** (in Server mode
the dialog shows the **Server HSYNC** store). It lists the search servers, sync
servers and devices whose fingerprints are stored, with the date they were added,
and lets you add or remove entries. There is no separate setting: this dialog
edits the same store the engine uses.

## Related

- [Choose how your devices connect](choose-connection.md) — server vs Direct mode.
- [Warnings and notifications](warnings.md) — the runtime security prompts.
- [Troubleshooting](troubleshooting.md) — when authentication fails.


## Temporary shares

A [temporary share](temporary-sharing.md) pins only the creator named by the
invite: the join device runs with strict trust and accepts exactly that
`(CID, bucket, fingerprint)` in the session's isolated state. There is no
first-use prompt and no unauthenticated mode. Because the pin and the session key
come from the invite, deliver it over a channel you trust; the pin proves the
creator, not the individual participants.
