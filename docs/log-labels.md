# Log Labels

> **For advanced users.** You do not need this page for normal use: the log panel
> is optional and most messages are shown to you as toasts and banners. Come here
> when you are reading the log to diagnose something — see
> [Troubleshooting](troubleshooting.md).

The in-app **Log** panel shows the output of the sync engine plus a few markers
of the app itself. Both write the **same line**:

```
<timestamp> - [<pid>] [<source>] LEVEL: <message>
```

- `<timestamp>` is UTC with milliseconds (`2026-10-29T10:46:23.187Z`).
- `[<source>]` is the engine's device id (`[a1b2c3d4]`), or `[desktop]` for the
  app itself.
- `LEVEL` is one of `DEBUG`, `INFO`, `SUCCESS`, `WARNING`, `ERROR`,
  `CRITICAL`.

Example, with the two origins one after the other:

```
2026-10-29T10:46:23.187Z - [41234] [desktop] INFO: --- Updating file status... ---
2026-10-29T10:46:23.190Z - [12345] [a1b2c3d4] INFO: [READY] Client ready for sync
```

> The cross-project catalog of labels lives in
> [`hsync-common/docs/log-labels.md`](https://github.com/albertsdk/hsync-common/blob/main/docs/log-labels.md).

## Client labels (engine subprocess)

Every label the engine emits can appear in the panel; see
[the client label reference](https://github.com/albertsdk/hsync-client/blob/main/docs/log-labels.md)
for the full list and meanings. These are the engine's own strings: what the app
calls the **primary** role appears in them as `MASTER`, so `[NO MASTER]` means no
primary device.

The panel's colours adapt to the light or dark theme.

These labels are the engine's wording for conditions the app also reports as a
warning toast and a desktop notification (the latter only while the window is in
the background). The toast follows your interface language; the label stays the
reference for what the log line means:

| Label | Desktop behavior |
|-------|------------------|
| `[NO MASTER]` | No master elected — shows a "no node will serve files" warning notification |
| `[FINGERPRINT CHANGED]` | Master cert changed — security warning notification |
| `[PAIRING NEEDED]` | Strict pairing required — notification |
| `[INSECURE MASTER]` | A primary that does not serve HTTPS with a certificate fingerprint was refused — shown as the **Insecure device refused** warning |
| `[MASTER CONFLICT]` | Two devices both prefer the primary role — warning notification |
| `[MASTER TAKEOVER]` | A peer that prefers the primary role took over — expected handover, logged only (no notification) |
| `[MASTER UNREACHABLE]` | The primary device answered no transport any more — logged only: the election runs at once |

## Desktop-only markers

These are emitted by the app itself, with `[desktop]` as the source:

| Marker | Meaning |
|--------|---------|
| `[EVENT ERROR]` | An error event from the engine that the app could not read; a diagnostic, not a user-facing error |
| `[ENGINE COMMAND]` | The redacted command line the engine is about to start; logged at DEBUG, so it appears when the **Verbose** level is enabled in the log level menu |
| `--- … ---` | Phase markers: a run starting (`--- Sync started ---`; in Simulation mode `--- Simulation: … ---`), a comparison starting (`--- Updating file status... ---`) or finishing (`--- File status updated ---`), the plan being prepared, a Send/Receive of a selection, and the engine exiting (`--- Process finished (…, exit code N) ---`) |

Most markers follow the app language; the file-status and process-finished
markers are always in English. The panel keeps the lines of previous
runs: each new sync appends its marker instead of clearing it. **Clear log** —
the toolbar's clear button, or the right-click menu — empties it.

## Related

- [Start, watch and stop a sync](sync-basics.md)
- [Warnings and notifications](warnings.md)
- [Client label reference](https://github.com/albertsdk/hsync-client/blob/main/docs/log-labels.md)
- [Canonical label catalog](https://github.com/albertsdk/hsync-common/blob/main/docs/log-labels.md)
