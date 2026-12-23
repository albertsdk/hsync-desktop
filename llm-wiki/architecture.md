# HSYNC Desktop — Architecture

A thin Qt (PySide6) front-end over the `hsync` client binary. The GUI owns
**presentation + configuration**; all sync logic lives in the subprocess.

## Map

| Layer | Entry points | Role |
| --- | --- | --- |
| Entry | `hsync_desktop/main.py::main` | early `--version`/`--help` without Qt, platform hardening, single-instance guard, theme/i18n, builds `MainWindow`, Ctrl+C → clean quit |
| Window | `hsync_desktop/main_window/window.py::MainWindow` | menus, log view, file panel; wires engine signals → slots (`MainWindow._connect_signals`) |
| File panel | `hsync_desktop/file_panel/panel.py::FilePanel`, `hsync_desktop/file_panel/transfer_table.py::FileTransferTable` | live transfer table (model/view), detail pane, file actions |
| Engine | `hsync_desktop/engine/process.py::HsyncEngine` | spawn/stop the binary, bridge its event stream to Qt signals (see [engine.md](modules/engine.md)) |
| Settings | `hsync_desktop/settings/share_editor.py::ShareEditor`, `hsync_desktop/preferences/dialog.py::PreferencesDialog`, `hsync_desktop/settings/cli_args.py::build_hsync_args` | edit/persist per-share and app-wide config (QSettings), translate it to CLI flags (see [settings.md](modules/settings.md)) |
| Presentation | `themes.py`, `fonts.py`, `icons.py`, `i18n.py`, `system_tray.py`, `notifications.py` | look, localization, tray, OS notifications |
| Host tools | `hsync_desktop/host_env.py::host_env` | environment for spawned *host* binaries: process env minus the bundled-library overrides |
| Startup | `hsync_desktop/autostart.py` | launch-at-login entry per OS |

## Runtime flow

```
ShareEditor / PreferencesDialog ─save─► QSettings (secrets → OS credential store)
MainWindow ─start─► build_hsync_args ─► HsyncEngine.start ─► QProcess(hsync)
                                          secrets: pipe FDs   events: --events-json-fd
Qt slots ◄── Signals ◄── HsyncEngine._handle_event ◄── JSON Lines
```

Binary discovery, version/capability probes and their cache are in
`hsync_desktop/engine/cli.py`; the share editor and Preferences gate controls from the
capability document at first paint.

## Boundaries

- **No client imports**: the only coupling to the binary is flags + event stream
  + stdin commands (ADR 0004). Shared vocabulary (`UiEventName`, `CapabilitiesDoc`,
  protocol versions) comes from `hsync_common.protocol.*`, never redefined here.
- **Threading**: blocking work (directory scans, probes, trust subprocesses) runs
  off the UI thread (`hsync_desktop/file_panel/workers.py::DirectoryScanWorker`,
  `hsync_desktop/engine/async_probe.py::AsyncProbe`); UI mutations stay on the Qt
  main thread, fed by signals.

## Build & packaging

`compile.sh` exposes the uniform target interface shared with `hsync-client` and
`hsync-rendezvous` (option surface in `agents/build.md`; targets are listed by
`compile.sh --help`): `native`, `deb`/`deb-all`, `rpm`/`rpm-all`, `appimage`,
`dmg`, `rpi`, `windows`; plus the snap in `snap/snapcraft.yaml`. Release flow:
`.github/workflows/release.yml`; credentials in the
[contributor guide](../CONTRIBUTING.md#github-actions-credentials). User install
paths: `docs/getting-started.md`. There is **no Docker/server deployment mode**.

Invariants:

- **The client is bundled** in every artifact (`compile.sh::_add_data_args`), so
  packages are self-contained and declare no `hsync-client` dependency. Cross-built
  containers compile the per-arch client inside the same container (same glibc).
- **arm64 only for rpi/Linux cross builds**: PySide6 publishes no armv7 wheels
  (`deb-all` = amd64 + arm64). The per-arch builder base images are pinned to the
  glibc PySide6's wheel requires (`packaging/*/Dockerfile.builder`).
- **deb `Depends:` is computed**, not hand-maintained
  (`packaging/deb/deb-depends.sh::_inject_shlib_depends`), and `deb-all` runs it
  inside the target container so binutils/dpkg match the payload.
- **macOS**: onedir `--windowed` `.app`; `compile.sh::_macos_sign_app` signs after
  every write (the `Info.plist` merge invalidates PyInstaller's signature and a
  stale seal makes Gatekeeper report the app as damaged). Not notarized.
- **Snap** is classic-confined on `core24`; the release workflow pins Linux builds
  to Ubuntu 24.04 and asserts no GLIBC symbol above what the base supplies
  (`tests/test_snap_packaging.py`). `hsync_desktop/autostart.py::_snap_launch_command`
  writes `snap run …` so the login entry survives refreshes.
- **Windows installer kills a running instance** instead of asking it to close:
  closing the window only hides it to the tray
  (`hsync_desktop/main_window/lifecycle.py::LifecycleMixin.closeEvent`), so a
  Restart Manager request would loop on "file in use"
  (`packaging/windows/hsync-desktop.iss::CurStepChanged`).
- Docker is needed only by `rpi`, `deb-all` and `rpm-all`.

## Temporary sharing

An ephemeral session on the same engine/transport, launched through
`EngineLaunchProfile` (no QSettings). See [temporary-share.md](modules/temporary-share.md);
the client-side direction enforcement is `hsync-client/hsync_client/sync/temporary.py::temporary_operation_allowed`.
