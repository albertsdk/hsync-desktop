# Contributing to hsync-desktop

Thanks for your interest in contributing! This guide covers the development
workflow for the HSYNC desktop GUI (PySide6).

## Prerequisites

- Python `>=3.12,<3.15` (lint/CI target: **3.13**)
- [Poetry](https://python-poetry.org/docs/#installation) 2.4.1 (the version CI uses)
- A checkout of [`hsync-common`](../hsync-common) as a **sibling directory**
  (declared as a Poetry path dependency)

## Setup

Create the project's virtualenv at `.venv/`:

```bash
poetry config virtualenvs.in-project true
poetry install
```

All tooling is then invoked through it as `.venv/bin/python -m <tool>`.

## Running

```bash
.venv/bin/python -m hsync_desktop
```

## GitHub Actions credentials

CI checks out the public `albertsdk/hsync-common` repository at `main`. Release
builds also fetch the public `albertsdk/hsync-client` repository when bundling
the engine. Tag builds use the matching tag in each dependency and manual builds
use `main`. GitHub supplies the job's temporary `GITHUB_TOKEN` for these
checkouts, so a fork needs no `HSYNC_COMMON_PAT` secret, and the dependency
checkouts do not persist credentials for later Git commands.

CI and release builds request `contents: read` and keep `persist-credentials`
off; only the job that publishes the GitHub Release receives `contents: write`.
Publishing to the Snap Store uses the separate `SNAPCRAFT_STORE_CREDENTIALS`
secret when enabled.

## Building the Binary

```bash
./compile.sh                    # native host binary (PyInstaller onefile)
./compile.sh --clean            # clean and rebuild
./compile.sh --target deb       # Debian/Ubuntu .deb for the host arch
./compile.sh --target deb-all   # .deb for amd64 + arm64 (Docker + qemu)
./compile.sh --target rpi       # Raspberry Pi OS 64-bit (arm64) via Docker
./compile.sh --target windows   # Windows x64 installer + portable zip
```

The native build bundles the `hsync` client binary from
`../hsync-client/dist/<os>-<arch>/hsync[.exe]` when present. The `rpi` target
cross-builds arm64 only and requires Docker with `qemu-user-static` (binfmt)
configured; run `./compile.sh --help` for the full option list. PySide6 publishes
no armv7 Linux wheels, so 32-bit Raspberry Pi OS (armhf) is not supported for the
GUI.

The `windows` target builds the per-user Inno Setup installer and a portable
`.zip` for **x64** Windows 10 (version 1809 or later) or Windows 11; it runs on an
x64 Windows host and needs Inno Setup 6 (`ISCC`) and ImageMagick.

The `deb` target builds `dist/deb/hsync-desktop_<ver>_<arch>.deb` for the host
architecture (needs `dpkg-deb`); `deb-all` cross-builds amd64 + arm64 inside
Docker. The package installs the GUI under `/usr/lib/hsync-desktop` with a
`.desktop` launcher and icons, and bundles the `hsync` client engine so it is
self-contained; see [docs/README.md](docs/README.md).

## Code Style

This project uses [ruff](https://docs.astral.sh/ruff/) for linting and
formatting (line length 100, target `py313`), enforced via pre-commit hooks.

```bash
.venv/bin/python -m ruff check --fix .
.venv/bin/python -m ruff format .
```

## Pre-commit Workflow

Pre-commit hooks run ruff (and an end-of-file fixer) on commit. When a hook
auto-fixes files, the commit aborts because files changed — **this is expected,
not a failure**. Re-stage and commit again:

```bash
.venv/bin/python -m ruff check --fix .
.venv/bin/python -m ruff format .
git add -A
git commit -m "type(scope): message"
# if hooks modified files and the commit aborted, re-stage and retry:
git add -A
git commit -m "type(scope): message"
```

## Tests & Type Checking

GUI tests use pytest-qt and need a display: always set
`QT_QPA_PLATFORM=offscreen` (this is what `make test-python` does).

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest \
    --cov=hsync_desktop --cov-report=term-missing
.venv/bin/python -m mypy hsync_desktop
```

## Documentation

The end-user technical documentation lives in `docs/` and must stay in sync with
the code. Any change that affects architecture, contracts, configuration, or
behavior must update the relevant `docs/` files within the same change.

## Commit Messages

Follow [Conventional Commits](https://www.conventionalcommits.org/):
`type(scope): summary` (`feat`, `fix`, `docs`, `refactor`, `test`, `chore`, …).

## Pull Requests

- Keep changes focused and covered by tests.
- Ensure `ruff`, `pytest` and `mypy` pass locally before opening a PR.
