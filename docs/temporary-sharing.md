# Share a folder temporarily

A temporary share moves files directly between devices for a short session. It
is not a saved share: it has its own identity and a session key carried only by
the invite, and the app removes the session state when you end it. By default
devices find each other over mDNS on the local network only; the wizard's
**Reach** step can instead use a discovery server (the helper called *search
server* on a share's **Connection** tab) so they find each other across networks.

You can share an existing folder **in place** — nothing is copied — or, when you
only send, select individual files that the app copies into a temporary session
folder. Receiving always goes to a folder you choose: a new one is suggested,
or you can point the wizard at an existing folder.

## Before you start

- Both devices must run HSYNC Desktop.
- By default both must be on the same network. To reach across networks, pick a
  discovery server in the **Reach** step.
- Decide what the other side may do: **Share your files**, **Receive files from
  others** or **Exchange**.
- While a session runs, **Manage shares…** and the setup wizard are locked, and
  starting a session closes an open Shares window. The preferences stay
  available: nothing in them affects the session.

## Create a share

1. Choose **Sync → Temporary sharing → Create temporary share…**.
2. In the wizard, pick one of the three direction cards.
3. Choose what to share:
   - **Share your files**: pick **Share a folder** (used in place, no copy) or
     **Send selected files** (copied into a temporary `HSYNC Sessions`
     snapshot that is removed at End).
   - **Receive files from others**: a new folder in your system **Downloads**
     folder is suggested (`HSYNC <date time>`) and incoming files land there.
     Pick an existing folder with **Choose…** to receive into that one instead;
     if it already contains files, the app warns you that received files may
     conflict with them.
   - **Exchange**: a new folder in **Downloads** is suggested, each device with
     its own synchronized copy. Pick an existing folder with **Choose…** to
     share that one instead; if it already contains files, the app warns you
     that they will be shared.

   If the chosen folder belongs to a saved share, the page shows a notice and
   the share cannot start there: choose a folder outside saved shares.
4. Turn on **Add a verification code** if you want one, and adjust **End
   automatically** (on by default: the share closes once every connected device
   is up to date). When it is off, the app tells you when everything is
   synchronized and offers **End now** or **Keep running**.
5. On **Reach**, choose one of:
   - **Local network only** (default).
   - **Use a saved discovery server**: pick one from the servers your saved
     Direct-mode configurations use or that this device already trusts (see
     **Manage trusted servers & devices…**); offered only when there is at
     least one. A server that a server-mode configuration still holds from
     before its mode changed is not listed.
   - **Use another discovery server**: type it for this session only — it is
     never saved. When you continue, HSYNC checks that the server answers
     (**Checking…**); if it does not, the step stays open so you can fix the
     address.

   The invite carries the chosen server and guests use exactly that one. Its
   identity is checked as with **Automatic (recommended)**: a saved fingerprint,
   else a certificate the system trusts, else the first one it presents.
6. Review the summary and choose **Start sharing**.

If a persistent sync is running, the app asks for confirmation first: it will
stop and will not restart automatically. Declining returns to the review step.

While the share starts, the banner reads **Starting…**. Then it shows the local
path, the direction and the connected count (including your own device), with
**Invite**, **Open folder** and **End share**; there is no time limit. The window
header names the session (**Temporary sharing**, group **HSYNC users**); hover
either to see how devices find each other.

If the installed client does not support temporary shares, the entry points are
disabled and name the missing capability.

When the session is ready, the invite window opens. Choose **Copy invite** and
send the invite text. The invite contains no source path but it does contain the
session key, so share it only with the people you choose.

## Join a share

1. Choose **Sync → Temporary sharing → Join temporary share…**.
2. In the wizard, paste the invite and continue.
3. Choose your local folder (or selected files when the share makes you a
   sender). The default is a new `HSYNC <date time>` folder inside your system
   **Downloads** folder; you can choose another existing folder, and the app
   warns you if you are receiving into one that already contains files. If the
   folder belongs to a saved share, a notice appears and the join cannot start
   there.
4. Review the summary and choose **Join**. If the invite carries a safety code,
   a dialog asks for its five digits: type the code shown on the creator's
   screen. A wrong or incomplete code keeps you in the dialog and nothing
   starts. When a persistent sync is running, joining then asks for
   confirmation.

The other devices see this one under its usual
[device name](preferences.md#this-device).

The wizard shows the direction the creator assigned you and trusts only the
creator's fingerprint. If the invite reports how much data it offers and that
does not fit the free space of your folder, the wizard warns you and does not
let you start until you choose a folder with enough space. The size is an
estimate taken when the invite was made, so a share that grew afterwards can
still fill the disk.

Received files stay in the folder after End; when the app created that folder
and nothing arrived, End removes it again. Empty generated `HSYNC <date time>`
folders left by an interrupted session are removed at the next launch; a folder
with content or one you chose is kept.

## Send and receive

- **Send only**: the creator's folder or files are sent; the participant
  receives into the suggested folder (or one they pick).
- **Receive only**: participants send a folder or selected files; the creator
  receives into the suggested folder (or one they pick). Existing files are
  never replaced; a different version is reported as a conflict.
- **Exchange**: both sides use their own local folder. Additions and content
  changes flow both ways; **delete, trash, rename and permission changes are
  disabled** in a temporary session. This applies to all three directions.

Dropping files into the list always copies; links and special files are
refused, and a receive-only device cannot drop files.

Selected files are copied once at start (a snapshot). Later edits to the
originals are not shared; edits to the snapshot are. The snapshot is removed at
End; the originals are untouched.

## End the share

Choose **End share** in the banner (or **Stop**). A toast says the share is
ending and confirms when it has ended. The app then removes only:

- the hidden session state (identity, pins, sync database, locks, trash);
- the recovery marker;
- the selected-files snapshot, if you used one;
- the receive/Exchange folder the app created, when nothing was received into
  it.

Copying the selected files and removing a session run in the background; the
copy can be cancelled, which leaves nothing behind.

**A folder you chose is never deleted by End.** Quit follows the same rule, and
so do the end of your desktop session and a termination signal, which end the
share without asking. If
the client exits unexpectedly, the banner offers **Start** to restart the same
session or **End**; an authentication or trust failure offers only End.

If the app crashed, the next launch offers recovery. Cleanup runs only when you
confirm it, and a folder that no longer matches the session record is left in
place. A host session can be **continued** with the same folder and identity and
a new invite and session key; a participant session cannot be continued without
an invite.

## Limits

- A session lasts until the creator ends it or its auto-end (on by default)
  fires after every connected participant has synced; a participant can always
  end their own side. Auto-end keeps your files.
- The app never deletes a folder you chose, nor any of your files.
- Only regular files and folders travel; symlinks and special files are refused.
- The invite is the only credential: whoever holds it can join, so send it over
  a channel you trust and only to the people you choose.
