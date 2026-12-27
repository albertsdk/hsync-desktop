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

### 1. Purpose — What do you want to do?

<img src="assets/screens/10-wizard-purpose.png" alt="Purpose step with the four choices and the Not sure? Help me choose button" width="640">

| Choice | Use it when |
| ------ | ----------- |
| Back up my files | You want a copy of your files on a server. |
| Sync devices on the same network | Your devices share a Wi-Fi/LAN and need no server. |
| Sync devices from anywhere | The devices are on different networks (needs a search server address). |
| Share a folder with my team | Several people edit the same folder on a server. |

The choice also sets how the share behaves; you can change it later on the
share's **Sync** tab:

- **Back up my files** only sends: files go to the server (**Send only**),
  nothing is ever deleted on this computer (**Never delete files on this
  device**), and the app starts when you log in.
- The other three keep every device the same (**Keep aligned**), deletions
  included.

Nothing is selected at first: choose one, then **Continue**. **Not sure? Help me
choose** asks a few short questions and selects the right option; questions that
do not apply stay visible but disabled. The two families are compared in
[Choose how your devices connect](choose-connection.md).

### 2. Folder — Which folder do you want to sync?

<img src="assets/screens/11-wizard-folder.png" alt="Folder step with suggested locations and free space" width="640">

Pick the folder. The suggestions use your own system folders (Documents,
Pictures, Music, Videos) and show the free space; **Create an HSYNC folder in my
home** makes a new, empty `HSYNC` folder for you. A folder that does not exist, a
file, a system root or a folder another share already uses is refused; your
whole home folder or a system folder is accepted with a warning.

### 3. Connection — How should it connect?

<img src="assets/screens/12-wizard-connection.png" alt="Setup wizard, Connection step for devices on the same network: Share ID, device name, group name and shared password" width="640">

**Device name** is how your other devices and the server administrator see this
computer. It is filled in with the name in use (at first, the host name), so you
can leave it as it is; change it later in
[Preferences → General](preferences.md#this-device).

The other fields depend on the purpose:

- *Back up* / *Share* — server address, API key, **Share ID**. *Share* also has a
  **Sync direction** choice. **Test connection** becomes available once the
  address and key are entered; its result appears below the button. If the test
  finds that the share does not exist on the server yet, **Create the share on
  the server** appears: the share must exist before you can finish. Turn on
  **Trust this server's identity** when your server uses its own certificate
  instead of one from a known authority; the app then remembers that
  certificate.
- *Same network* — a group name and a generated shared password.
- *From anywhere* — the group and password plus a search server address.
  **Test connection** becomes available once the address is entered and shows the
  server's fingerprint; you then choose whether the app should **Require the
  saved identity** from now on (the default) or **Ask on first use**. See
  [Secrets → The search server uses the same password](secrets.md#the-search-server-uses-the-same-password).

For the two device-to-device setups, **Receive only (from other devices)** turns
this device into a receiver; it is the same **Sync direction** as on a share's **Sync** tab in **Shares**.

The **When should it run?** block has three switches: **Watch for changes
(continuous)**, **Auto-sync on startup** and **Launch at login**. **Skip** keeps
the recommended values and moves on.

### 4. Review — Check and confirm

<img src="assets/screens/13-wizard-review.png" alt="Setup wizard, Review step with the summary of every choice and the Edit buttons" width="640">

Check the summary (secrets are masked) and the verification result, use **Edit**
to change any step, then **Finish setup**.

## After finishing

For Direct mode setups the success screen shows the Share ID, group name and
shared password under *Use these details on another device to connect it to this
one*. Enter the same values in the Connection step of your other devices; the
invite can be copied with one click
([Connect the second computer](first-sync.md#7-connect-the-second-computer) goes
through it). **Start syncing** starts the first sync
right away; **Go to the main window** closes the wizard without starting.

<img src="assets/screens/20-wizard-invite.png" alt="The wizard success screen with the invite details and the copy action" width="640">

If a search server's certificate was not saved during setup, the app asks for
confirmation the first time you connect (a one-time security check — see
[Trust, fingerprints and identity checks](choose-trust.md)). A search server
that cannot be reached never blocks the sync: the app warns you and keeps working
on the local network, and you can pin the server later from **Manage trusted
servers & devices**.

## Changing things later

Reopen the wizard any time to set up the active share again: it fills in your
folder and connection details, and the purpose you confirm sets the sync
direction, deletions and **Launch at login** again as described in
[step 1](#1-purpose--what-do-you-want-to-do). A running sync must be stopped
first; the app asks. For every advanced option of the share use **File → Manage
shares…**. If you close the wizard before finishing,
it reopens at the step you had reached. **Do this later** is offered only on the
first step, while no folder is configured.

## Temporary sharing card

The **Temporary sharing** card sits above the four permanent modes (listed
under **Permanent sync**). It opens the one-off share wizard instead of saving a
mode, so it never appears selected. If the installed client does not support
temporary sharing, the card is disabled and explains why.
