# Your first sync

This tutorial takes you from a freshly installed app to your first completed
sync, then connects a second computer. The field-by-field detail of each screen is in
[Set up with the wizard](setup-wizard.md), and every setting is documented in
[Configuration](configuration.md).

Before you start, install the app with one of the methods in
[Getting Started](getting-started.md) and open it once.

## 1. Open the setup wizard

On the first launch, with no folder configured yet, the **Setup wizard** opens by
itself. If you closed it (**Do this later**), the empty file list says that no
folder is synced yet and offers **Set up sync…**; the wizard is also in
**Help → Setup wizard**, in the tray menu, and behind the folder placeholder in
the main window.

## 2. Choose what you want to do

<img src="assets/screens/10-wizard-purpose.png" alt="Setup wizard, Purpose step with the four choices and the Not sure? Help me choose button" width="640">

| Choice | Pick it when |
| ------ | ------------ |
| **Back up my files** | You want a copy of your files on a server. |
| **Sync devices on the same network** | Your devices share a Wi-Fi/LAN and need no server. |
| **Sync devices from anywhere** | Your devices are on different networks. |
| **Share a folder with my team** | Several people edit the same folder on a server. |

**Back up my files** only sends your files to the server and never deletes
anything on this computer; the other three keep every device the same.

Press **Not sure? Help me choose** and answer a few short questions; the wizard
selects the right option. [Choose how your devices connect](choose-connection.md)
compares the two families.

## 3. Pick the folder

<img src="assets/screens/11-wizard-folder.png" alt="Setup wizard, Folder step with suggested locations and free space" width="640">

Choose the folder to protect or share. The suggestions use your own **Documents**,
**Pictures**, **Music** and **Videos** folders and show the free space, or
**Create an HSYNC folder in my home** makes a new one.

## 4. Enter the connection details

<img src="assets/screens/12-wizard-connection.png" alt="Setup wizard, Connection step for devices on the same network: Share ID, device name, group name and shared password" width="640">

The fields depend on your choice in step 2:

- **Back up** / **Share** — the server address, the API key and the **Share ID**.
  Press **Test connection** once the address and key are in.
- **Same network** — the **Share ID**, a group name and a generated password.
- **From anywhere** — the same three values and the address of a search server
  (a helper that lets your devices find each other; it never stores your files).
  See [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).

For the two device-to-device choices, **Receive only (from other devices)**
turns this computer into a receiver instead of a two-way peer.

The optional **When should it run?** block sets real-time sync (**Watch for
changes**), syncing when the app starts and **Launch at login**; **Skip** keeps
the recommended values.

## 5. Review and finish

<img src="assets/screens/13-wizard-review.png" alt="Setup wizard, Review step with the summary of every choice and the Edit buttons" width="640">

Check the summary (passwords are masked) and the verification result, use
**Edit** to change any step, then press **Finish setup**.

For a device-to-device setup, the success screen shows the **Share ID**,
**group name** and **shared password** under *Use these details on another device
to connect it to this one*. Keep those three values:
[step 7](#7-connect-the-second-computer) enters them on your other computer.

<img src="assets/screens/20-wizard-invite.png" alt="The wizard success screen with the Use these details invite and Start syncing" width="640">

## 6. Start and watch

Press **Start syncing** on the wizard's last screen, or **Start** (`F9`) in the
main window. A confirmation shows the plan — how many
changes and how much data, with any deletions listed first. **Cancel** is the
default; press **Synchronize** to apply it.

You are done when the status bar reads **All files in sync**. Files in progress
show a percentage and a speed, and turn **Synced** when they are done. Along the
way the status bar shows `Connecting…` (or `Transferring…`), then `Connected`.
In Direct mode a role appears once the devices have agreed who serves the files
(see [Key concepts](concepts.md)).

## 7. Connect the second computer

This step is for **Sync devices on the same network** and **Sync devices from
anywhere**. Leave the first computer on, with its sync started.

On the second computer:

1. Install HSYNC Desktop ([Getting Started](getting-started.md)) and open it. The
   Setup wizard starts.
2. **Purpose** — choose the same option as on the first computer.
3. **Folder** — choose an empty folder; **Create an HSYNC folder in my home**
   makes one. Its name and location can differ from the first computer's.
4. **Connection** — the wizard suggests a new Share ID, group name and password.
   **Replace all three** with the values from the first computer, exactly as
   shown there. For *From anywhere*, enter the same search server address too.
   Leave **Receive only** off to sync in both directions.
5. **Review** — press **Finish setup**, then **Start syncing**, and confirm the
   plan if the app shows it.

No longer have the three values? On the first computer open **Help → Setup
wizard** and go to the **Connection** step; the eye button shows the password. The
app asks you to stop the sync first: start it again when you are done.

### Check that it works

1. On the first computer, save a small file, for example `test.txt`, in the
   synced folder. It appears in the folder on the second computer.
2. Change it on the second computer. The change appears on the first.

If nothing arrives, check that the sync is started on both computers and that the
three values match, then follow
[Devices are not found in Direct mode](troubleshooting.md#devices-are-not-found-in-direct-mode).

### If both folders already contain files

The first sync combines the two folders:

- a file that exists on one computer only is copied to the other;
- when a file has the same name but different content, one version keeps the name
  (normally the most recent) and the other is kept next to it as a
  [conflict copy](concepts.md#conflict-copy).

With **Receive only** on, files that exist only on that computer can be
**deleted**; the app warns you before it starts.

From then on the folders stay the same: deleting a file on one computer deletes
it on the other too. See
[Choose what happens to deleted files](choose-deletion-policy.md).

## Where to go next

- [Start, watch and stop a sync](sync-basics.md) — the everyday controls.
- [Choose your sync direction](choose-sync-direction.md) — send-only, receive-only, or both.
- [Warnings and notifications](warnings.md) — what the prompts and badges mean.
