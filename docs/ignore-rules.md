# Ignore files you do not want to sync

Some files should stay on this computer: build output, caches, a local log. You
exclude them with a pattern file, and HSYNC treats an excluded
file as if it were not there — it is never uploaded, downloaded or deleted.

Patterns come from two places, applied together:

- the folder's **`.hsyncignore`** file, edited from **Shares → Sync →
  What to sync → Folder ignore rules…** (or with any text editor, at the root of
  the shared folder). HSYNC never sends this file to the other devices, so its
  rules apply **on this computer**: add them on each device that needs them;
- the **Ignore on this device only** field in the same group, for patterns kept
  in the app's settings instead of in the folder. They never reach the other
  devices either.

Common system and temporary files are always skipped, so you do not need to
list them: `.DS_Store`, `Thumbs.db`, `desktop.ini`, `*.tmp`, `*.bak`, partial
browser downloads and editor backup or lock files.

## The patterns

The syntax is the one `.gitignore` uses:

| Pattern | Matches |
| ------- | ------- |
| `*.log` | every file ending in `.log`, in any folder |
| `/build/` | the `build` folder at the root of the shared folder only |
| `cache/` | a `cache` folder at any depth |
| `secret.txt` | that name, at any depth |
| `**/*.iso` | every `.iso` file, at any depth |
| `!important.log` | re-include a file an earlier pattern excluded |

Rules of thumb:

- a pattern without `/` matches a **name** anywhere in the tree;
- a leading `/` anchors it to the root of the shared folder;
- a trailing `/` matches **folders** only, so `cache/` never matches a file
  called `cache`;
- `#` starts a comment and a blank line is ignored;
- the last matching pattern wins, so `!` can bring back an excluded file.

In the editor every line is numbered, which is what a report entry such as
"line 4" points at.

A minimal file looks like this:

```text
# Build output and local caches
/build/
*.log
!keep.log
```

## What it does not do

- It never **deletes** anything: an excluded file stays where it is, on this
  computer and on the others.
- It does not hide files from the file list. To hide dot-files there, use the
  list's own **Show hidden files** toggle (see [The file list](file-list.md)).

## Check what the rules exclude

A pattern that matches too much (or nothing) looks exactly like one that works,
so two places tell you what is excluded:

- **Before you save**, **Check what these rules exclude…** in the rules editor
  reports what the text you are editing would leave out — unsaved lines
  included.
- **At any time**, **What is excluded…** in the file list's header menu reports
  the same for the rules in force, including folders you have not opened.

The editor and the report's **Edit ignore rules…** button are disabled while a
sync runs (a banner in **Shares → Sync → Folder ignore rules…** explains it);
the report stays readable.

If the folder's `.hsyncignore` cannot be read (permissions, or a file that is
not UTF-8), the editor opens read-only with **Save** disabled, so it never
overwrites rules it could not show you.

The report groups every skipped entry under the rule that skipped it, naming the
file and line for a `.hsyncignore` rule, and separates your rules from the
built-in ones and from the engine's own files:

```text
Ignore rules, line 4: *.log · 12 entries        48.2 KB
  logs/app.log
  logs/debug.log
Built-in rule: *.tmp · 3 entries                  6.1 MB
  cache/render.tmp
Sync engine file: .hsyncignore · 1 entry          119 B
```

The **Size** column is the total bytes a rule excludes; folder contents are not
measured, so a rule that only excludes folders shows `—`. Groups open
**collapsed**: click a rule to unfold its entries, or type in the filter, which
unfolds the rules that match.

To see the excluded entries in place, with the rule on hover, turn on **Show
excluded items** in the file list's header menu (see
[The file list](file-list.md#excluded-items)).

In the list itself, **Exclude from sync…** on a row writes an anchored rule for
you, and **Include in sync again…** on an excluded row writes its `!`
re-include (disabled while a sync runs). See
[The file list](file-list.md#excluding-a-row-and-taking-it-back).

## When to re-check it

A pattern takes effect at the next sync start. If a file you expected to stay
local was transferred, the pattern did not match: run **Sync → Compare** after
the change to see what the engine still plans to do, and remember that a folder
is matched by its name, not by its contents.

## Related

- [The Sync settings](settings-sync.md) — the group the editor is opened from.
- [The file list](file-list.md) — what the window shows, and hidden files.
- [Reset the sync history](reset-sync-state.md) — when the history, not the rules,
  is what needs rebuilding.
