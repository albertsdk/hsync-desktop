# Your first sync

This tutorial takes you from a freshly installed app to your first completed
sync. The field-by-field detail of each screen is in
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

<img src="assets/screens/12-wizard-connection.png" alt="Setup wizard, Connection step with address, key and Test connection" width="640">

The fields depend on your choice in step 2:

- **Back up** / **Share** — the server address, the API key and the **Share ID**.
  Press **Test connection** once the address and key are in.
- **Same network** — a group name and a generated password.
- **From anywhere** — the group, the password and the address of a search server
  (a helper that lets your devices find each other; it never stores your files).
  See [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).

For the two device-to-device choices, **Receive only (from other devices)**
turns this computer into a receiver instead of a two-way peer.

The optional **When should it run?** block sets real-time sync (**Watch for
changes**), syncing when the app starts and **Launch at login**; **Skip** keeps
the recommended values.

## 5. Review and finish

<img src="assets/screens/13-wizard-review.png" alt="Setup wizard, Review step and the Use these details panel with share, group and password" width="640">

Check the summary (passwords are masked) and the verification result, use
**Edit** to change any step, then press **Finish setup**.

For a device-to-device setup, the success screen shows the **Share ID**,
**group name** and **shared password** under *Use these details on another device
to connect it to this one*. Copy those three values into the same fields on your
other computer.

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

## Where to go next

- [Start, watch and stop a sync](sync-basics.md) — the everyday controls.
- [Choose your sync direction](choose-sync-direction.md) — send-only, receive-only, or both.
- [Warnings and notifications](warnings.md) — what the prompts and badges mean.
