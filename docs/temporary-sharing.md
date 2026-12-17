# Share a folder temporarily

A temporary share moves files directly between devices for a short session. It
is not a saved share: it has its own identity and a session key carried only by
the invite, and the app removes the session state when you end it. By default a
temporary session is discovered over mDNS on the local network only; the wizard's
**Reach** step can instead use a discovery (rendezvous) server so the devices find
each other across networks.

You can share an existing folder **in place** — nothing is copied — or, when you
only send, select individual files that the app copies into a temporary session
folder. Receiving always goes to a folder you choose: a new one is suggested, and
you can point the wizard at an existing folder instead.

## Before you start

- Local network only: both devices must be on the same network (mDNS, the
  default). To reach across networks, pick a discovery server in the **Reach**
  step: one your saved configurations already use, or another one you type.
- The other device must run HSYNC Desktop with the same version.
- Decide what the other side may do: **Share your files**, **Receive files from
  others** or **Exchange**.

## Create a share

1. Choose **Sync → Temporary sharing → Create temporary share**.
2. In the wizard, pick one of the three direction cards.
3. Choose what to share:
   - **Share your files**: pick **Share a folder** (used in place, no copy) or
     **Send selected files** (copied directly into a temporary `HSYNC Sessions`
     snapshot that is removed at End).
   - **Receive files from others**: a new folder in your system **Downloads**
     folder is suggested (`HSYNC <date time>`; the folder is localized, for
     example `Scaricati` on an Italian system) and incoming files land there;
     there is no file/folder choice. Pick an existing folder with **Browse…** to
     receive into that one instead; if it already contains files, the app warns
     you that received files may conflict with them.
   - **Exchange**: a new folder in your system **Downloads** folder is suggested
     (`HSYNC <date time>`), each device with its own synchronized copy. Pick an
     existing folder with **Browse…** to share that one instead; if it already
     contains files, the app warns you that they will be shared.
   If the chosen folder belongs to a saved share, the page shows a notice and
   the share cannot start there: choose a folder outside saved shares.
4. Turn on **Add a verification code** if you want one, and adjust **End
   automatically after a successful sync** (on by default).
5. On **Reach**, choose one of:
   - **Local network only** (default).
   - **Use a saved discovery server**: pick it from the list of servers your
     saved configurations use (offered only when at least one does).
   - **Use another discovery server**: type it for this session only — it is
     never saved. When you continue, HSYNC checks that the server answers
     (the step shows **Checking…**); if it does not, the step tells you so and
     stays open so you can fix the address.
   The invite carries the chosen server; guests use exactly that one. If you
   pick **Local network only**, the invite tells the guest the same. The server
   certificate is accepted on first use for that session and not stored.
6. Review the summary, which shows the direction, the options and the reach, and
   choose **Start sharing**.

Starting a temporary share only asks for confirmation when a persistent sync
is actually running: the dialog says the running sync will stop and will not
restart automatically. Declining returns to the review step. With no sync
running the share starts without a prompt. An in-place folder receives the
engine's hidden `.hsyncfolder` sentinel; your files are not modified by the app.

While the share starts, a toast in the bottom-right corner says so, and the
banner reads **Starting…** until the share is ready for participants (for the
creator) or has reached the creator (for a participant); then only the
direction and the connected count remain. The count includes your own device
and follows devices joining and leaving; a participant that loses the creator —
because the creator ended the share or the connection dropped — counts only
itself again.

The banner shows the local path and connected participants, with **Invite**,
**Open folder** and **End**; there is no time limit. The log panel keeps the
visibility it had before the session started: a share hides the menu bar, not
the logs.

While the session runs, the window header names the session instead of the saved
share: **Temporary sharing** next to the folder icon, and the group as **HSYNC
users**. Hover either of them to see how the devices find each other — on the
local network, or through the discovery servers the invite names.

If the installed client does not advertise the temporary options and events
contract, the entry points are disabled with the missing capability named.
When the session is ready, the invite window opens; choose **Copy invite** (the
button confirms the copy) and send the invite text. The invite contains no
source path but it does contain the session key, so share it only with the
people you choose.

## Join a share

1. Choose **Sync → Temporary sharing → Join temporary share**.
2. In the wizard, paste the invite and continue.
3. Choose your local folder (or selected files when the share makes you a
   sender). The default receive folder is a new `HSYNC <date time>` inside your
   system **Downloads** folder (localized, for example `Scaricati`); you can
   choose another existing folder; if it already contains files and you are
   receiving, the app warns you that received files may conflict with them. If
   the folder belongs to a saved share, a notice appears and the join cannot
   start there: choose another folder. An Exchange join also starts from a new
   `HSYNC <date time>` folder.
4. Review the summary and choose **Join**. If the invite
   carries a safety code, a dialog asks for its five digits at that point: type
   the code shown on the creator's screen. A wrong or incomplete code keeps you
   in the dialog (or, if you cancel, on the review page) and nothing starts.
   When a persistent sync is running, joining then asks for confirmation;
   declining returns to the review step.

The app verifies the invite, shows the assigned direction in the wizard and
pins exactly the creator's fingerprint. The wizard never displays the safety
code: it is asked when you press **Join** and must match the one shown on the
creator's screen. If the creator's invite reports how much data it offers and
that does not fit the free space of the folder you receive into, the wizard
warns you and does not let you start until you choose a folder with enough
space. The size is an estimate taken
when the invite was made, so a share that grew afterwards can still fill the
disk. Received files stay in the folder after End; when the app created that
folder and nothing arrived, End removes it again. Empty generated `HSYNC <date
time>` folders left behind by an interrupted session are removed at the next
launch; a folder with content or a folder you chose is kept.

## Send and receive

- **Send only**: the creator's folder/files are sent; the participant receives
  into the new folder suggested for it (or one they pick).
- **Receive only**: participants send a folder or selected files; the creator
  receives into the new folder suggested for it (or one they pick). Existing
  files are never replaced; a different version is reported as a conflict. The
  wizard warns when the target folder already holds files.
- **Exchange**: both sides use their own local folder, a new one by default
  (an existing folder only if deliberately chosen). Additions and
  content changes flow both ways; **delete, trash, rename and permission
  changes are disabled** in a temporary session.

The no-destructive policy is independent of `--sync-direction`: it applies to
all three temporary directions, not only to one-way shares.

Dropping files always copies; links and special files are refused. Drops and
staging are never visible as partial files: a temporary import is staged next to
the destination and published only when complete. A receiving-only role cannot
drop or mutate.

Selected files are copied once at start (a snapshot). Later edits to the
originals are not shared; edits to the snapshot are. The snapshot is removed at
End; the originals are untouched.

## End the share

Choose **End share** in the banner (or **Stop**). A toast says the share is
ending while the engine and any import worker stop, and confirms when it has
ended. The app then removes only:

- the hidden session state (identity, pins, sync DB, locks, trash);
- the recovery marker;
- the app-owned selected-files snapshot, if you used one;
- the receive/Exchange folder the app created for the session, when nothing was
  received into it (it is empty once the engine's hidden `.hsyncfolder` and
  `.hsynckeep` root markers are left aside; a received empty subdirectory still
  keeps the folder).

**A folder you chose is never deleted by End.** The app-owned `HSYNC Sessions`
parent remains, but its session folder is removed. Quit follows the same rule.
If the client exits unexpectedly, the banner offers **Start** to restart the
same session or **End**; an authentication/trust failure offers only End.

If the app crashed, the next launch offers recovery. Cleanup only runs when you
confirm it, only for a record whose phase and free client lock prove no writer is
alive, and a folder that no longer matches the record is left in place. A host
record can be **continued** with the same folder/identity and a new invite and
session key; a participant record cannot be continued without an invite.

## Limits

- A session lasts until the creator ends it or its auto-end (on by default) fires after every connected participant has converged; a participant can always end its own side manually. Auto-end belongs to the creator.
- The app never deletes a folder you chose, nor any of your files.
- Auto-end closes only after a verified successful sync and keeps your files.
- Only regular files and folders travel; symlinks and special files are refused.
- The invite is the only credential: whoever holds it can join, so send it over a
  channel you trust and only to the people you choose.
