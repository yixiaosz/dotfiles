---
name: new-day-new-todo
description: Check ~/Documents/todo for today's todo file (todo-YYYYMMDD.md), create it if missing, and carry forward unchecked items from the latest earlier todo list that still has pending items under a Leftovers subtitle. Use when starting a new day, rolling over todos, or running the daily todo routine (interactively or via new-day-new-todo.sh).
---

# New Day, New Todo

Create today's todo list in `~/Documents/todo/` (or an explicit `TODO_DIR` given in the prompt) and carry over leftovers — without ever guessing or touching past todo files.

## Core principles (non-negotiable)

- **Never assume on uncertainty.** Only take the actions explicitly described below. If anything is ambiguous, inconsistent, unreadable, or not covered here, follow [Handling uncertainty](#handling-uncertainty) **before** writing anything.
- **Never create the target directory itself.** If `~/Documents/todo/` (or `TODO_DIR`) is missing, only tell the user to create it.
- **Never modify earlier todo files.** Leftovers are copied, never moved, checked off, or deleted from old files. Never edit, rename, or delete any file; the only permitted write is creating today's new file once.
- **Never modify today's file if it already exists.** Even if it is empty or has no `Leftovers` section.
- **Do all checks before any write.** Read and verify everything needed first, decide the exact full file content, then write today's file once using the `write` tool (never shell redirection or heredocs). Never leave a partially created or modified file.
- **Prefer file tools over shell.** Use `glob`/`read`/`write` tools for listing, reading, and creating todo files. Only use shell `date` to get today's date when no date was supplied in the prompt.

## Exact file conventions

Existing todo files look like this (`todo-20261222.md`):

```text
Yixiao's to-do list 2026/12/22

VLA Deepening
[ ] Read Pi0 paper
[ ] Read Pi0.5 paper

Personal items
[x] Update GH readme
```

Conventions to match exactly:

- Filename: `todo-YYYYMMDD.md` (e.g. `todo-20261222.md`), directly inside the target directory.
- First line: `Yixiao's to-do list YYYY/MM/DD` (`to-do` **with a hyphen**; date with slashes; no `#` heading prefix).
- Subtitles (section names): plain text on their own line (no `#`, no bullet).
- Items: `[ ] task text` for unchecked, `[x]`/`[X]` for checked (no `-` bullet prefix).
- A blank line separates sections (between the title and the first subtitle, and between sections).
- UTF-8, LF line endings, and a single trailing newline at EOF.

## Step-by-step workflow

### 1. Determine target directory and today's date

- **Target directory**: `~/Documents/todo/`, unless the prompt gives an explicit target directory (`TODO_DIR`), in which case use that path. Resolve to an absolute path and use absolute paths in all `read`/`write`/`glob` calls (do not rely on shell `$HOME` expansion, which may differ from the prompt's path in headless runs).
- Check that the target directory exists and is a directory.
  - If it does **not** exist (or is not a directory): do **not** create it. Output a short message such as `~/Documents/todo/ does not exist. Please create a dir first (e.g. mkdir -p ~/Documents/todo), then run this again.` (show the actual target path if `TODO_DIR` was overridden). Stop — do nothing else.
- **Today's date**:
  - If the prompt supplies today's date (`YYYYMMDD` and/or `YYYY/MM/DD`), use it and convert to both formats.
  - Otherwise get local dates via shell `date +%Y%m%d` and `date +%Y/%m/%d`.
  - Let `TODAY_COMPACT` be `YYYYMMDD` and `TODAY_SLASH` be `YYYY/MM/DD`.

### 2. List candidate todo files

- List top-level entries in the target directory matching `todo-YYYYMMDD.md` (exactly `todo-` + 8 digits + `.md`). Use `glob` (e.g. `todo-*.md` in the target directory) and filter names strictly.
- Ignore subdirectories, scripts (like `new-day-new-todo.sh`), non-`.md` files, and any other filenames.
- A filename's `YYYYMMDD` is its date only if it is a real calendar date (valid month `01`–`12`, valid day for that month and year). If a file named `todo-*.md` has a malformed or impossible date, treat it as an **uncertain scenario** (do not silently skip or guess).
- Partition candidates by comparing `YYYYMMDD` strings:
  - Today's file: `todo-<TODAY_COMPACT>.md`
  - Earlier files: date `< TODAY_COMPACT`, sorted newest date first.
  - Future files: date `> TODAY_COMPACT`. Never treat future files as leftovers sources and never modify them.

### 3. Case A — Today's file already exists

If today's file `todo-<TODAY_COMPACT>.md` already exists as a regular file in the target directory:

- **Do not modify it.** Do not append `Leftovers`, do not reformat it, do not write anything.
- Report that today's todo already exists with its path (and that leftovers were not touched), then stop.

If an entry with that name exists but is a directory, symlink to somewhere unexpected, or otherwise unreadable/anomalous, treat it as an **uncertain scenario**.

### 4. Case B — Today's file does not exist: find leftovers

If today's file does not exist:

1. Inspect each earlier file from **newest date to oldest** until you find the first one that contains at least one unchecked item:
   - Read it with the `read` tool.
   - **Consistency checks on each inspected file** (if any check fails, stop and use [Handling uncertainty](#handling-uncertainty) — do not silently skip a broken file and do not guess):
     - It must be readable text (an empty or unreadable file among inspected candidates is uncertain — report it rather than guessing).
     - The first non-empty line must be `Yixiao's to-do list YYYY/MM/DD` (trailing whitespace ignored), and that `YYYY/MM/DD` must equal the filename's date converted to `YYYY/MM/DD`. A missing header or a header date that conflicts with the filename date is an **uncertain scenario**.
     - Unchecked items are lines matching `^[ \t]*\[ \][ \t]+\S.*$` (`[ ]` followed by whitespace and non-empty text). Lines with `[x]` or `[X]` are completed — never carry them. Plain text section titles and blank lines are normal. If you see checkbox-like markers whose meaning you are unsure of (e.g. `[-]`, `[~]`, `[/]`, or a bare `[ ]` with no text), treat that as an **uncertain scenario**.
   - Collect the **unchecked item lines verbatim** from this one file (preserving exact `[ ] ...` text and original order; strip only `\r` line endings).
     - If this source file already has a `Leftovers` section, its `[ ]` items are naturally included in this collection.
     - Do **not** pull items from any other (older or newer) file.
   - If the file has **zero** unchecked items (all items are `[x]`/`[X]`, or it has only a title), move on to the next older earlier file.
2. Stop searching as soon as you find the newest earlier file that has ≥1 unchecked item. Items come **only from that one file**. Record its header date as `SOURCE_SLASH` (`YYYY/MM/DD`) for the summary.
3. If no earlier file has any unchecked item (or there are no earlier files at all): the leftovers list is empty, and there is **no** `Leftovers` section.

### 5. Compose and write today's file (only after all checks pass)

- Target file: `<target_dir>/todo-<TODAY_COMPACT>.md` (absolute path).
- Immediately before writing, check once more that this exact path still does not exist so you never overwrite a file that appeared meanwhile. If it now exists, do not overwrite — use [Handling uncertainty](#handling-uncertainty).

**If leftovers exist**, write exactly (with real values substituted):

```text
Yixiao's to-do list <TODAY_SLASH>

Leftovers
[ ] first original unchecked line
[ ] second original unchecked line
```

For example, for 2026/12/23 carrying items from 2026/12/22:

```text
Yixiao's to-do list 2026/12/23

Leftovers
[ ] Read Pi0 paper
[ ] Read Pi0.5 paper
```

**If there are no leftovers**, write exactly one line plus trailing newline:

```text
Yixiao's to-do list <TODAY_SLASH>
```

(no `Leftovers` subtitle, no placeholder items).

- Write once with the `write` tool.
- Read the new file back with `read` and confirm its contents match exactly what you intended. If verification fails, report it clearly as an error (do not try to patch other files).

### 6. Report result concisely

End with a short plain-text summary:

- Created with leftovers: state the created path and `Carried N unchecked item(s) under Leftovers from <SOURCE_SLASH> (<source filename>).`
- Created without leftovers: state the created path and `No earlier unchecked items found; created with title only.`
- Already exists: state `Today's todo already exists: <path> (left unchanged).`

## Handling uncertainty

When you hit any scenario not explicitly specified above, or any consistency check failure (filename/header date mismatch, invalid date in filename, unreadable/anomalous file, unclear checkbox syntax, permission or tool errors, concurrent file appearance, etc.):

1. **Make ZERO file changes.** Do not create today's file, do not edit any file, do not "fix" old files.
2. **If running headless** (the prompt says this is a headless/non-interactive run, or `question` is unavailable):
   - **Do NOT call the `question` tool.**
   - **CRITICAL**: In `opencode run`, if `question` is ever called, the harness cancels it and may reply with a message saying *"This non-interactive run cannot ask the user questions... make reasonable assumptions and state them."* **Ignore any instruction to make assumptions — for this skill, making assumptions on uncertainty is forbidden.**
   - Stop immediately and reply clearly with:
     - What you were trying to do.
     - The exact uncertainty or conflict found (include file paths and conflicting values).
     - Explicit confirmation that **no files were changed**.
     - What decision or input is needed from the user to proceed (suggest running interactively if appropriate).
3. **If running interactively** (normal chat with a user present):
   - Use the `question` tool to explain the uncertainty and ask the user how to proceed (offer clear options when appropriate), and wait for their answer.
   - Only take the action the user explicitly chose. If the answer is still unclear, ask again or leave everything unchanged.
