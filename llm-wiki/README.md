# HSYNC Desktop — Agent Wiki (index)

PySide6/Qt desktop GUI. It does **not** reimplement sync: it launches the
`hsync` client binary as a subprocess, feeds it CLI args built from the settings
UI, and renders the structured event stream the binary emits.

This wiki is a map, the invariants and their *why* — not a mirror of the code.
When wiki and code disagree, the code wins: fix the page. Read this index and the
relevant module page before touching code. End-user docs live in
[`../docs/`](../docs/README.md) and change in the same task as any user-facing
behavior (see `../AGENTS.md`).

**References.** Code refs are backticked `path/to/file.ext::Symbol` (methods
`Class.method`), relative to this repository root. Cross-repo refs start with the
sibling repo directory (`hsync-common/hsync_common/…`, `hsync-client/hsync_client/…`).
Never line numbers; point to the owning symbol instead of copying values.

## Map

| Page | Read it when working on | Code |
| --- | --- | --- |
| [architecture.md](architecture.md) | component map, runtime flow, threading, build/packaging targets | `hsync_desktop/main.py`, `compile.sh`, `packaging/` |
| [modules/engine.md](modules/engine.md) | the subprocess contract: launch, secrets, events, stop, probes, trust/trash helpers | `hsync_desktop/engine/` |
| [modules/temporary-share.md](modules/temporary-share.md) | ephemeral share sessions: isolation, direction policy, cleanup/recovery | `hsync_desktop/temporary_share/`, `hsync_desktop/main_window/temporary_share.py` |
| [modules/wizard.md](modules/wizard.md) | setup wizard: modes, draft, probes, apply | `hsync_desktop/wizard/` |
| [modules/ui.md](modules/ui.md) | main window, file panel, tray, themes, i18n, dialogs | `hsync_desktop/main_window/`, `file_panel/`, … |
| [modules/settings.md](modules/settings.md) | config keys, share editor and Preferences, named shares, config → CLI args, secrets at rest | `hsync_desktop/config.py`, `settings/`, `crypto.py` |
| [data-models.md](data-models.md) | view-state models and what is reused from `hsync-common` | `hsync_desktop/file_panel/models.py`, `engine/process.py` |
| [decisions.md](decisions.md) | ADR → desktop-code map; GUI-only rules | — |

## Quick facts

- The desktop is a **consumer**: event names, the capabilities document and
  protocol versions are owned by `hsync-common` ([wiki](../../hsync-common/llm-wiki/README.md));
  the CLI flags it emits and the events it reads are the contract owned by
  `hsync-client` ([wiki](../../hsync-client/llm-wiki/README.md)). Never redefine them here.
- **Subprocess contract only** (ADR 0004): CLI args + `--events-json-fd` JSON
  Lines + stdin commands. No imports of client internals.
- **Capability-gated UI**: probe `--capabilities-json`; disable controls the
  binary does not support.
- **Secrets never in argv**: pipe FDs (env on Windows); at rest in the OS
  credential store (`hsync_desktop/crypto.py::store_secret` / `::load_secret`).
- **i18n lock-step**: every user string exists in all locales
  (`hsync_desktop/locales/`); look up via `i18n.tr`, counted messages as
  `tr(key, count)`.
