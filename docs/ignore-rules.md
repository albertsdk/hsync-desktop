# Ignore files you do not want to sync

Some files should stay on this computer: build output, caches, a `.DS_Store`, a
local log. You exclude them with a pattern file, and HSYNC treats an excluded file
as if it were not there — it is never uploaded, downloaded or deleted.

Patterns come from two places, applied together:

- the folder's **`.hsyncignore`** file, edited from **Settings → Sync →
  What to sync → Shared ignore rules…** (or with any text editor, at the root of
  the shared folder). The file is synced with the folder, so **every device**
  applies its rules;
- the **Ignore on this device only** field in the same group, for patterns only
  this computer should skip. They stay in the app settings and never reach the
  other devices.

## The patterns

The syntax is the one `.gitignore` uses:

| Pattern | Matches |
| ------- | ------- |
| `*.log` | every file ending in `.log`, in any folder |
| `/build/` | the `build` folder at the root of the shared folder only |
| `cache/` | a `cache` folder at any depth |
| `secret.txt` | that name, at any depth |
| `**/*.tmp` | every `.tmp` file, at any depth |
| `!important.log` | re-include a file an earlier pattern excluded |

Rules of thumb:

- a pattern without `/` matches a **name** anywhere in the tree;
- a leading `/` anchors it to the root of the shared folder;
- a trailing `/` matches **folders** only, so `cache/` never matches a file called
  `cache`;
- `#` starts a comment and a blank line is ignored;
- once a file is excluded, `!` can bring it back — the last matching pattern wins.

In the editor every line is numbered (the gutter is display-only, so the number
cannot be edited), which is exactly what a report entry such as "line 4" points at.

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
  list's own **Show hidden** toggle (see [The file list](file-list.md)).
- It does not stop a file from being **restored** where the other devices already
  have it — an exclusion is not a deletion.

## Check what the rules exclude

A pattern that matches too much (or nothing) looks exactly like one that works:
the file is either stale on this computer or missing on the others, and the rule
itself says nothing. Two places answer the question.

- **Before you save**, **Check what these rules exclude…** in the rules editor
  reports what the text you are editing would leave out — unsaved lines
  included, so you can try a pattern before committing to it.
- **At any time**, **What is excluded…** in the file list's header menu reports
  the same thing for the rules in force, including entries in folders you have
  not opened.

Both the editor and the report's **Edit ignore rules…** button are disabled while
a sync runs (*Settings → Sync → Shared ignore rules…* shows the banner that explains
it): the plan already computed describes the rules as they were, so changing
them mid-run would leave the window disagreeing with the disk. The report itself
stays readable.

If the folder's `.hsyncignore` cannot be read (permissions, or a file that is not
UTF-8), the editor opens read-only with **Save** disabled: it will not overwrite
rules it was unable to show you.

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

The **Size** column on each rule row is the total bytes that rule excludes; a
folder's content is not measured, so a rule that only excludes folders shows `—`.
Groups open **collapsed**: click a rule to unfold its entries, or type in the
filter, which unfolds the rules that have a match. The Size column is narrow by
default; drag its edge to size it, and that width is remembered next time.

Two things it is careful about: it never walks *into* an excluded folder (the
whole subtree is excluded with it, so the folder is one row), and excluded folders
are reported without measuring their contents.

To see the excluded entries in place, with the rule on hover, turn on
**Show excluded items** in the file list's header menu (see
[The file list](file-list.md#excluded-items)).

The same two directions are one right-click away in the list itself: **Exclude
from sync…** on a row writes that anchored rule for you, and **Include in sync
again…** on an excluded row writes its `!` re-include (disabled while a sync
runs). See [The file list](file-list.md#excluding-a-row-and-taking-it-back) for
what the menu refuses and why.

## When to re-check it

A pattern takes effect at the next sync start. If a file you expected to stay
local was transferred, the pattern did not match: run
**Sync → Compare** after the change to see what the engine still plans to do, and
remember that a folder is matched by its name, not by its contents.

## Related

- [The Sync settings](settings-sync.md) — the group the editor is opened from.
- [The file list](file-list.md) — what the window shows, and hidden files.
- [Reset the sync state](reset-sync-state.md) — when the history, not the rules,
  is what needs rebuilding.
