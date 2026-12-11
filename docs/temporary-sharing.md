# Share a folder temporarily

A temporary share copies files directly between devices on the same network for
a short session. It is not a saved share: it has its own folder, its own
identity and its own passphrase, and everything is removed when the share ends
(or after one hour).

Use it when you need to hand over or collect files once, not to keep two devices
in sync permanently.

## Before you start

- Both devices must be on the same local network. Temporary shares are found
  over mDNS; a discovery server is not used.
- The other device must run HSYNC Desktop with the same version.
- Decide what the other side may do: **Send only**, **Receive only** or
  **Exchange**.

## Create a share

1. Choose **File → Temporary share → Share temporarily**.
2. Pick one of the three directions. The text under each choice describes
   exactly what the other device may do.
3. Leave **Protect with a password** on and let the app generate the password,
   or type your own (at least 12 characters); use **Show** to reveal it. The
   optional 6-digit safety code is off by default.
4. Choose **Start sharing**, review the summary (direction, protection, code,
   folder location, free space) and confirm. Starting stops a running persistent
   sync; it is not restarted automatically when the share ends.

The app creates a new folder in your home directory and starts the session. The
banner at the top of the window shows the folder, who can connect and how much
time is left.

If the installed client does not advertise the temporary options and events
contract, the entry points are disabled with the missing capability named.
When the session is ready, the invite window opens. Send the invite text to the
other device (or let it scan the QR code). The
invite always carries the coordinates the other device needs; a protected share
also contains the session password, so share it only with the people you choose.
An open share's invite contains no password and anyone who can reach the network
may use it.

You can reopen the invite at any time with **Invite** in the banner.

## Join a share

1. Choose **File → Temporary share → Join temporary share**.
2. Paste the invite you received and choose **Join**.

The app creates its own folder, verifies the invite, shows the assigned
direction, pins exactly the creator's fingerprint and connects. Compare the
safety code shown after joining with the code on the creator's screen: they must
match.

## Add files

Drag files onto the file list. A temporary share always copies: a drag that
starts as a move is performed as a copy, and links or special files are refused.

Temporary imports are staged in the session's private state and published only
when the copy is complete; a receiving role (Send only participant or Receive
only creator) cannot drop or mutate at all. The direction limits what actually
travels:

- In a **Send only** share, only the creator's files are downloaded.
- In a **Receive only** share, only new files added by participants reach the
  creator; existing files are never replaced, and a different version of an
  existing file is reported as a conflict.
- In an **Exchange** share, both sides may add, change, rename and delete files
  under the usual deletion guards.

## End the share

Choose **End share** in the banner (or **File → Temporary share → End temporary
share**). The engine stops first, then the app asks what to do with the files:

- **Keep files** (default) stops the session, removes its private state and keeps
  the folder.
- **Delete files** removes the folder as well. This is the only action that
  deletes your data, and it is never the default.

If the client exits unexpectedly, the banner offers **Start** to restart the
same session or **End** to finish it; an authentication/trust failure offers only
End. Quitting the app while a share is active opens the same typed end choice:
**Keep files** stops the client and leaves the folder/state for recovery,
**Delete files** removes them, and cancelling the dialog cancels the quit. If the app itself crashed, the next launch offers recovery. Cleanup is only
performed when you confirm it, only for a record whose phase and free client lock
prove no writer is alive, and a folder that no longer matches the recorded
session is left in place for inspection. A host record can also be **continued**:
the same folder and identity are reused with a new invite and a new password
(the old password was never stored), so send the new invite to the devices that
should rejoin. A participant record cannot be continued without an invite.

## Limits

- One session lasts at most one hour.
- The folder and session state are private to this share and are not saved in
  your normal settings.
- Only regular files and folders travel. Symlinks and special files are refused,
  and peer-to-peer block sharing and delta transfer are not used.
- Open shares (no password) are available on the whole network; use them only on
  a network you trust.
