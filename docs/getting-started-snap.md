# Getting Started — Snap package

The Snap installs HSYNC Desktop on any distribution with `snapd`. It is
**self-contained**: the matching `hsync` engine is bundled, so no separate
`hsync-client` install is required.

The Snap uses **classic confinement** because a file-sync application needs the
same filesystem access as the `.deb`/`.rpm`: it reads and writes the sync folder
you choose anywhere on disk, keeps settings and secrets under your home
directory, manages a login autostart entry, and runs its bundled engine, which
binds local TCP ports. Strict interfaces cannot express that.

> [!NOTE]
> The Snap Store listing is still in the one-time classic-confinement review.
> Until it is published, install the `.snap` from the GitHub release; that path
> always works. Once the listing is available, the store install below enables
> automatic updates.

## Prerequisites

- <img src="assets/os/ubuntu.svg" alt="Ubuntu" width="16" height="16"> Ubuntu
  **24.04 or later**, or another distribution with a current `snapd` that
  supports the `core24` base
- **amd64** or **arm64**
- `sudo` (installing or removing the snap)

The Snap ships its own runtime and glibc (`core24`), so the host's glibc version
does not matter.

## Install from the release asset

The GitHub release publishes the `.snap` files for both architectures:

```bash
curl -fLO "https://github.com/albertsdk/hsync-desktop/releases/latest/download/hsync-desktop-amd64.snap"
```

Install the downloaded file:

```bash
sudo snap install --dangerous --classic ./hsync-desktop-amd64.snap
```

Use `hsync-desktop-arm64.snap` on ARM (same URL with `arm64` instead of `amd64`).
`--dangerous` skips store signature verification, which is expected for a local
file: check it against the release's `SHA256SUMS` first. `--classic` is required:
without it `snapd` refuses a classic-confined snap.

## Install from the store (when listed)

If `snap info hsync-desktop` shows a published revision, install it with:

```bash
sudo snap install hsync-desktop --classic
```

If only `edge` is listed, opt into it explicitly:

```bash
sudo snap install hsync-desktop --classic --channel=edge
```

A store-installed snap updates automatically. A snap installed from a local
`.snap` file does not; replace it with a newer release asset when one is
published.

## Verify

```bash
hsync-desktop --version
snap connections hsync-desktop
```

The application-menu entry starts "HSYNC"; the tray icon appears while it runs.

## Update and uninstall

For a store installation, check or force an update:

```bash
snap refresh --time
sudo snap refresh hsync-desktop
```

For a local `.snap` install, download the newer asset and reinstall it with
`sudo snap install --dangerous --classic ./hsync-desktop-<arch>.snap`.

Remove it with:

```bash
sudo snap remove hsync-desktop
```

Your settings, saved secrets and sync folder live in your home directory and are
kept.

> Install **either** the Snap **or** the `.deb`/`.rpm`, not both: the packages
> share the same settings directory and single-instance socket.
