# Screenshots

Pictures used across the user documentation live here. They are captures of the
real application, taken with an English interface (`appearance/language = en`) and
the Light theme, with **sample data only** (share `my-share`, group `my-group`,
server `my-nas:9753`, search servers `rdv.example.net`, a generic path
`/home/user/...`) so no personal information is published.

## Keeping them current

A screenshot is documentation: when a screen changes, update the picture in the
same change. A stale capture is treated as a documentation defect, like a broken
link.

When you re-capture, keep the **file name** the page already references, use the
Light theme and the English interface, size the window so no scrollbar cuts the
content, and **redact** anything private (user names, host names, local paths,
account ids, keys or passwords).

## Shot list

| File | What it shows |
| ---- | ------------- |
| `01-main-window.png` | The main window during a sync (log panel hidden, its default): toolbar, path bar, file list, status bar. Rendered by `scripts/dev/capture_main_window.py`. |
| `02-status-bar.png` | Close-up of the status bar during a transfer: `Transferring…`, the pending counts (a direction with nothing to do is left out) with the amount left, **Details ▾**. |
| `03-menu-bar.png` | The menu bar on GNOME: **File** (New share…, Manage shares…, the file actions, Preferences, Quit), **Sync**, **Help**. |
| `04-tray-menu.png` | The tray icon menu (Show, Open synced folder, Start, Stop, Compare, Notifications, Manage shares…, Preferences, Setup wizard, About, Quit). |
| `05-settings-sync.png` | **Shares → my-share → Sync**, the whole Shares window with two shares (`my-share` active, `photos`). |
| `06-settings-p2p.png` | **Shares → my-share → Connection → Direct mode**, the whole Shares window. |
| `07-settings-server.png` | **Shares → photos → Connection → Server mode**, the whole Shares window. |
| `09-settings-advanced.png` | **Shares → my-share → Advanced**, the whole Shares window (the tab appears once *Show advanced options* is on). |
| `09d-settings-deleted-files.png` | **Shares → my-share → Deleted files**, the whole Shares window. |
| `10-wizard-purpose.png` | Wizard **Purpose** step, including **Help me choose**. |
| `11-wizard-folder.png` | Wizard **Folder** step. |
| `12-wizard-connection.png` | Wizard **Connection** step (Share ID, device name, group, password, when-to-run). |
| `13-wizard-review.png` | Wizard **Review** step. |
| `14-preview-summary.png` | The plan-confirmation dialog: the deletion banner, deletions listed first. |
| `15-trusted-keys.png` | **Manage trusted servers & devices**. |
| `16-trust-prompt.png` | A trust prompt: *Confirm new device*. |
| `17-credentials.png` | The password prompt after a p2p authentication failure. |
| `18-notifications.png` | A persistent warning banner in the main window. |
| `19-file-context-menu.png` | The right-click menu on a file row. |
| `20-wizard-invite.png` | The wizard success screen with the *Use these details …* invite. |

`scripts/dev/capture_wizard.py` renders the wizard captures (`10` to `13` and `20`).
`scripts/dev/capture_settings.py` renders `04`, the whole Shares window captures
and every settings group capture below. The Preferences window
(**General**, **Notifications**, **Network**, **Advanced** pages, GNOME labels)
has no whole-window capture yet; add one per page as
`08-preferences-<page>.png` and link it from `docs/preferences.md` in the same
change.

### Settings groups (the tab and page guides)

One capture per `QGroupBox`, used by `docs/settings-{sync,connection,deleted-files,advanced}.md`
and `docs/preferences.md`
so the reader sees the group the paragraph talks about instead of hunting it in a
full-tab picture. Same rules as above (English UI, Light theme, sample data:
share `my-share`, group `my-group`, server `my-nas:9753`, search server
`rdv.example.net`, folder `/home/user/Documents`).

| File | What it shows |
| ---- | ------------- |
| `05a-sync-share-path.png` | **Sync → Folder and Share ID**. |
| `05b-sync-mode.png` | **Sync → Sync mode**. |
| `05c-sync-timing.png` | **Sync → Timing and intervals** (needs *Show advanced options*). |
| `05d-sync-advanced.png` | **Sync → Transfers** (needs *Show advanced options*). |
| `05e-sync-what-to-sync.png` | **Sync → What to sync**. |
| `05f-sync-trash.png` | **Deleted files → Trash**. |
| `06a-connection-mode.png` | **Connection → Connection mode**. |
| `06b-connection-group.png` | **Connection → Direct mode → Group**. |
| `06c-connection-finding-devices.png` | **Connection → Direct mode → Finding devices**. |
| `06d-connection-role-security.png` | **Connection → Direct mode → Role and security** (needs *Show advanced options*). |
| `06e-connection-direct-advanced.png` | **Connection → Direct mode → Sharing with devices** (needs *Show advanced options*). |
| `07a-connection-server.png` | **Connection → Server mode → Server**. |
| `07b-connection-certificates.png` | **Connection → Server mode → Certificates** (needs *Show advanced options*). |
| `07c-connection-server-advanced.png` | **Connection → Server mode → Server** (the *Request timeout* advanced row). |
| `08a-general-appearance.png` | **Preferences → General → Appearance**. |
| `08b-general-notifications.png` | **Preferences → Notifications → Notifications**. |
| `08c-general-window-startup.png` | **Preferences → General → Window and startup**. |
| `09a-advanced-performance.png` | **Advanced → Performance**. |
| `09b-advanced-changed-parts.png` | **Advanced → Changed parts only**. |
| `09c-advanced-deletion-protection.png` | **Deleted files → Deletion protection**. |
| `09e-advanced-logging.png` | **Advanced → Logging** (the log file). |
| `09f-advanced-maintenance.png` | **Advanced → Maintenance** (Reset sync history). |

These are `QWidget.grab()` renders of the real windows on `QT_QPA_PLATFORM=offscreen`,
with `appearance/language = en`, `appearance/theme = light` and the sample values
above set on the widgets before grabbing, so they never contain real host data.
Re-capture them the same way and keep the file names.
