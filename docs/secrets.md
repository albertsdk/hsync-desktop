# Secrets and credentials

Your account key (Server mode) and your shared group password (Direct mode) are
secrets. The app treats them that way: you enter them through dedicated dialogs,
never on a command line, and they never appear in logs or process listings.

<img src="assets/screens/17-credentials.png" alt="The dialog for entering a password or account key, with masked fields" width="480">

## How they are stored and used

- Entered in a **dedicated dialog** (see
  [The Connection settings](settings-connection.md)).
- Stored in your **operating system's credential store** — Secret Service on
  Linux, Keychain on macOS, Credential Manager on Windows. The settings file
  keeps only a reference to the entry, so a copied profile or machine backup
  carries no usable key.
- The credential store is **required**. On a host without one (for example a
  minimal Linux desktop with no Secret Service running) saving a secret fails
  with a *Credential store unavailable* message, and nothing is written. Start
  or install a credential store service (such as GNOME Keyring or KWallet),
  then save again. Other settings save normally.
- A saved value that cannot be read back — a damaged entry, a store that is
  unavailable on this machine, or a hand-edited settings file — opens as an
  empty field, so you can simply enter the secret again instead of being unable
  to load the settings.
- Handed to the sync engine over a **private channel**, so they are not visible as
  command-line arguments or in the log.
- Never shown in **Help → Engine command…**: the last-run view never shows a
  value (`****` when the transport uses the environment), and the portable
  template carries an ALL-CAPS placeholder instead.
- Masked by default, with a **show/hide (eye) toggle** on the right of every
  secret field: reveal the value only on demand to check or copy it. The field is
  masked again the next time you open Settings.
- Replaceable at any time: reopen the dialog and enter a new value. The new value
  applies to the **next** run — a sync that is already running keeps the key it
  started with, so stop it and start it again. After an authentication failure
  the app stops the engine itself, shows the dialog and retries with what you
  save there.

## Direct mode: the shared password

The shared password is what authorises changes in a group. The same password on every
device yields the same group key, so **every device in the group must use the exact
same string**.

- A **shared password** must be at least **12 characters**.
- A **raw group key** must be at least
  **32 characters**.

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

There is **no separate token to type**: the app derives the key automatically
from the **Shared password** in the Connection tab (direct mode). The only thing that matters is
that the password matches the key the operator configured on the server:

- The password you enter here must be the **same one used when the server's key
  was created** (ideally the same password as the rest of the group).
- To get the exact value to give the server operator, use **Settings →
  Direct mode → Finding devices → Show group key…** (the action only appears when
  a search server is configured): it opens a dialog where the whole
  `bucket=<key>` line stays **masked** until you reveal it with the eye icon,
  and the Copy button puts that line on the clipboard. There is no terminal
  involved — the app computes the key from your Shared password.
- Changing the **Shared password** later derives a different key, so the
  server's key file no longer matches: the app shows a warning under the
  password field and asks before applying, offering to show the new line.
- The operator should create that key from the shared password with
  `hsync derive-group-key` (the output is the same 64-hex key) — see the
  [client's cross-network guide](https://github.com/albertsdk/hsync-client/blob/main/docs/p2p-rendezvous.md).
- If the operator instead generated a random raw key (for example with
  `openssl rand -hex 32`), the desktop's password field cannot be made to match
  it: the field always treats what you type as a shared password. Ask the
  operator to reconfigure the server with a key derived from the password your
  devices use (or use **Show group key…** to prove the password's key to them).

If the password does not match, the app shows a warning that names
`token_required` — see
[Troubleshooting → The search server refuses the shared password](troubleshooting.md#the-search-server-refuses-the-shared-password-token_required).

## Server mode: the account key

The server account key looks like `hs_<id>_<secret>`; it is issued by your HSYNC
server. Enter it in the Server tab's **API key** dialog.

Paste **only the token**: the `Token (save now, not recoverable):` label the
server prints next to it is not part of the value. When the operator rotates the
key, the previous one stops working (immediately, or at the end of the rotation's
grace window): enter the new token and restart the sync (see *How they are
stored and used* above).

## Keyless Direct mode runs

If the shared password is empty, devices are **not authenticated** and reads are open
to anyone who can reach this device. The app warns you before starting and asks
you to confirm; setting a password stops the prompt. See
[Warnings and notifications](warnings.md#warnings-before-a-sync).

## Related

- [Trust, fingerprints and identity checks](choose-trust.md) — how devices prove
  who they are, beyond the password.
- [The Connection settings](settings-connection.md) — the Direct mode and Server groups.


## Temporary shares

A [temporary share](temporary-sharing.md) generates its own session key and
carries it only in the invite; it never touches your saved shares or the normal
credential store. The Desktop passes it to the short-lived client through the
platform secret transport and never writes it to argv, logs or settings. Send
the invite only to the people you choose: whoever holds it can join. Ending the
share discards the ephemeral state; copies already held by other devices are not
removed.
