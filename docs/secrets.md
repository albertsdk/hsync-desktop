# Secrets and credentials

Your account key (Server mode) and your shared group password (Direct mode) are
secrets. You enter them through dedicated dialogs, never on a command line, and
they never appear in logs or process listings.

<img src="assets/screens/17-credentials.png" alt="The dialog for entering a password or account key, with masked fields" width="480">

## How they are stored and used

- Entered in a **dedicated dialog** (see
  [The Connection settings](settings-connection.md)), masked by default, with a
  **show/hide (eye) toggle** to check or copy the value. It is masked again the
  next time you open the share in **Shares**.
- Stored in your **operating system's credential store** — Secret Service on
  Linux, Keychain on macOS, Credential Manager on Windows. The settings file
  keeps only a reference, so a copied profile or backup carries no usable key.
- The credential store is **required**. Without one (for example a minimal Linux
  desktop with no Secret Service running) saving a secret fails with a
  *Credential store unavailable* message and nothing is written. Start a
  credential store service (such as GNOME Keyring or KWallet), then save again.
  Other settings save normally.
- A saved value that cannot be read back (a damaged entry, an unavailable store
  or a hand-edited settings file) opens as an empty field, and the sync does not
  start: unlock the store or enter the secret again. It never runs without the
  password or key you configured.
- Handed to the sync engine directly: it never appears on the command line, in
  the log or in **Help → Engine command…**.
- Replaceable at any time: reopen the dialog and enter a new value. It applies
  to the **next** run — stop the running sync and start it again. After an
  authentication failure the app stops the engine, shows the dialog and retries
  with what you save there.

## Direct mode: the shared password

The shared password is what authorises changes in a group. The group key comes
from the password and the share name, so **every device in the group must use
the exact same password and share name**.

- A **shared password** must be at least **12 characters**; 16 or more is
  safer.
- A password that is too easy to guess is refused: choose another one.

To generate a strong one on the command line (the one case where a terminal
helps):

```bash
openssl rand -hex 16
```

Copy the result to every device in the group.

### The search server uses the same password

If your devices find each other across networks, your setup may include a
**search server** (an *HSYNC Rendezvous*). Its operator can run it
**protected** — a *private* node, or a node that protects its buckets — and a
protected search server only introduces devices that know the group's key.

There is **no separate token to type**: the app derives the key from the
**Shared password** in **Shares → Connection** (Direct mode). It only has to
match the key the operator configured on the server:

- The password and the share name must be the **same ones used when the server's
  key was created** (the ones the rest of the group uses).
- To get the value to give the operator, use **Shares → Connection → Direct
  mode → Group → Show group key…** (shown only when a search server
  is configured). The `bucket=<key>` line stays **masked** until you reveal it
  with the eye icon, and the Copy button puts it on the clipboard.
- Changing the **Shared password** or the **share name** derives a different key,
  so the server needs the new line. For a password change the app warns you under
  the field and asks before applying, offering to show the new line.
- The operator should create the key from the shared password with
  `hsync derive-group-key --bucket NAME` — see the
  [client's cross-network guide](https://github.com/albertsdk/hsync-client/blob/main/docs/p2p-rendezvous.md).
- A key the operator generated at random (for example with
  `openssl rand -hex 32`) cannot match any password. Ask the operator to set up
  the server with a key derived from your password.

If the password does not match, the app shows a warning that names
`token_required` — see
[Troubleshooting → The search server refuses the shared password](troubleshooting.md#the-search-server-refuses-the-shared-password-token_required).

## Server mode: the account key

The server account key looks like `hs_<id>_<secret>`; your HSYNC server issues
it. Enter it in **Shares → Connection** (Server mode) with the **API key**
dialog.

Paste **only the token**: the `Token (save now, not recoverable):` label the
server prints next to it is not part of the value. When the operator rotates the
key, the previous one stops working (immediately, or at the end of the grace
window): enter the new token and restart the sync.

## Keyless Direct mode runs

If the shared password is empty, devices are **not authenticated** and reads are
open to anyone who can reach this device. The app warns you before starting and
asks you to confirm; setting a password stops the prompt. See
[Warnings and notifications](warnings.md#warnings-before-a-sync).

## Related

- [Trust, fingerprints and identity checks](choose-trust.md) — how devices prove
  who they are, beyond the password.
- [The Connection settings](settings-connection.md) — the Direct mode and Server groups.

## Temporary shares

A [temporary share](temporary-sharing.md) generates its own session key and
carries it only in the invite; it never touches your saved shares or the normal
credential store. Send the invite only to the people you choose: whoever holds
it can join. Ending the share discards the session state; copies already held
by other devices are not removed.
