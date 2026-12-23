# Set up HSYNC Desktop with the wizard

The **Setup wizard** configures HSYNC Desktop for one of four persistent use
cases in four steps. A separate **Temporary sharing** card starts a one-off
session instead (see [Share a folder temporarily](temporary-sharing.md)). For
the guided path see [Your first sync](first-sync.md); [Configuration](configuration.md)
links the guide of every share tab and of the preferences.

## When it opens

On the first launch (no folder configured yet) the wizard opens once. You can
reopen it later:

- **Help → Setup wizard**
- **Tray icon → Setup wizard…**
- Click the folder placeholder in the main window when no folder is set.
- **Set up sync…** in the empty file list, shown while no folder is set.

## The four steps

### 1. Purpose — what do you want to do?

<img src="assets/screens/10-wizard-purpose.png" alt="Purpose step with the four choices and the Not sure? Help me choose button" width="640">

| Choice | Use it when |
| ------ | ----------- |
| Back up my files | You want a copy of your files on a server. |
| Sync devices on the same network | Your devices share a Wi-Fi/LAN and need no server. |
| Sync devices from anywhere | The devices are on different networks (needs a search server address). |
| Share a folder with my team | Several people edit the same folder on a server. |

Nothing is selected at first: choose one to continue. **Not sure? Help me
choose** asks a few short questions and selects the right option; questions that
do not apply stay visible but disabled. The two families are compared in
[Choose how your devices connect](choose-connection.md).

### 2. Folder — what do you want to protect or share?

<img src="assets/screens/11-wizard-folder.png" alt="Folder step with suggested locations and free space" width="640">

Pick the folder. The suggestions use your own system folders (Documents,
Pictures, Music, Videos) and show the free space. A folder that does not exist,
a file, or a system root is refused.

### 3. Connection — how does this device reach the others?

<img src="assets/screens/12-wizard-connection.png" alt="Connection step with address, API key and Test connection" width="640">

The fields depend on the purpose:

- *Back up* / *Share* — server address, API key, **Share ID**. *Share* also has a
  **Sync direction** choice, and a missing share can be created with **Create the
  share on the server**. **Test connection** becomes available once the address
  and key are entered; its result appears below the button.
- *Same network* — a group name and a generated shared password.
- *From anywhere* — the group and password plus a search server address.
  **Test connection** becomes available once the address is entered and shows the
  server's fingerprint. See
  [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).

For the two device-to-device setups, **Receive only (from other devices)** turns
this device into a receiver; it is the same **Sync direction** as on a share's **Sync** tab in **Shares**.

An optional block sets real-time sync, start with the app and launch at login;
**Skip** keeps the defaults.

### 4. Review — check and finish

<img src="assets/screens/13-wizard-review.png" alt="Review step and the Use these details panel with share, group and password" width="640">

Check the summary (secrets are masked) and the verification result, use **Edit**
to change any step, then **Finish setup**.

## After finishing

For Direct mode setups the success screen shows the Share ID, group name and
shared password under *Use these details on another device to connect it to this
one*. Enter the same values in the Connection step of your other devices; the
invite can be copied with one click.

<img src="assets/screens/20-wizard-invite.png" alt="The wizard success screen with the invite details and the copy action" width="640">

If a search server's certificate was not saved during setup, the app asks for
confirmation the first time you connect (a one-time security check — see
[Trust, fingerprints and identity checks](choose-trust.md)). A search server
that cannot be reached never blocks the sync: the app warns you and keeps working
on the local network, and you can pin the server later from **Manage trusted
servers & devices**.

## Changing things later

Reopen the wizard any time (it pre-fills your current configuration) or use
**File → Manage shares…** for every advanced option of the share. If you close the wizard before finishing,
it reopens at the step you had reached. **Do this later** is offered only on the
first step, while no folder is configured.

## Temporary sharing card

Above the four permanent modes (under **Permanent sync**), the **Temporary
sharing** card opens the one-off share wizard instead of saving a mode. It never
appears selected; pick a mode to enable **Continue**. If the installed client
does not support temporary sharing, the card is disabled and explains why.
