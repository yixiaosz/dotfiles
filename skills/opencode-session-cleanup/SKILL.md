---
name: opencode-session-cleanup
description: List, filter, and safely delete old OpenCode sessions on both OpenCode v1 and v2 (auto-detected from the database schema), handle legacy v1 rows left behind by v2 deletes when present, and reclaim SQLite disk space. Use when asked to clean up or prune OpenCode session history, delete sessions older than a date, or shrink opencode.db.
---

# OpenCode Session Cleanup

Supports **both OpenCode v1 and v2** by auto-detecting the live SQLite schema
(`session_v2` present = `v2`, else `v1`). Use the bundled helper script
`scripts/oc_clean_lib.py` (relative to this skill's directory) for all recon,
backup, deletion, verification, legacy cleanup, VACUUM, and diff-sweep steps.

| Aspect | **v1 mode** (`session` is live) | **v2 mode** (`session_v2` is live) |
|---|---|---|
| `opencode session delete <id>` | Removes live `session` cascades + events | Removes `session_v2` cascades + blobs + events — leaves legacy `session`/`message`/`part`/`todo` rows behind |
| `opencode db` | Available (not needed) | Removed — never run |
| Export / import | `session export`, fallback `opencode export` | `opencode session export` / `session import` only |
| Step 6 (legacy v1 SQL cleanup) | **Never run** | Opt-in only, requires `migration.v1-v2` phase `completed` |

## Safety rules

- **Confirm before acting.** Never delete until scope, protections, backup,
  legacy cleanup (v2 only), and the exact session list are confirmed by the user.
- **Live sessions: CLI only.** Always delete live sessions via
  `opencode session delete <id>` (done by `scripts/oc_clean_lib.py delete`).
  Never run SQL `DELETE` on the live session table (`session` on v1,
  `session_v2` on v2) or its live message/part tables.
- **Single SQL exception (v2 only, opt-in):** `cleanup-legacy` deletes legacy
  v1 `session` rows already absent from `session_v2` once migration is
  `completed` and `foreign_keys=ON` is verified.
- **Protect live work, downward-closed.** Never delete (directly or via parent
  cascade) the current session, active/busy/compacting sessions, automation
  targets, fork origins, or user-protected sessions. Delete only minimal roots
  of the downward-closed approved set `S` (enforced by `scripts/oc_clean_lib.py`).
- **Never stop your own server.** Never run `opencode service stop`/`restart`
  or kill server processes from inside an agent session. Offline VACUUM or log
  truncation is for the user in an external terminal.
- **Secrets & permissions.** Never print tokens/credentials from `opencode.db`
  (`account`/`control_account`/`credential`/`env_secret`), and never touch or
  print `auth.json` or `service.json`. Backups use `0700`/`0600`.

## Workflow

Let `SCRIPT` be `scripts/oc_clean_lib.py` in this skill's directory.

### Step 0 — Agree on scope & defaults

Confirm any options not already specified by the user:
- **Cutoff & basis:** default `"1 month ago"`, basis `time_updated` (alt: `time_created`).
- **Project scope:** all projects (default), current project (match
  `realpath(cwd)` against `python3 "$SCRIPT" projects`), or specific IDs.
- **Version scope (v2 only):** `all` (default), `legacy_v1`, or `native_v2`.
- **Extra protections:** default protect shared sessions (`share_url`); optional
  archived, title patterns, or explicit keep IDs.
- **Backup:** `none` (default), `export` (per-session JSON; on v2 exports are
  flat transcripts without child sessions or `parentID`), `db` (full SQLite
  online backup — warn it can contain tokens/secrets), or `both`.
- **Legacy v1 leftovers (v2 only; skip on v1):** `none`, `this_run`
  (recommended to reclaim space from pre-v2 sessions), or `both` (also clean
  pre-existing legacy orphans absent from `session_v2`).
- **Reclaim & hygiene:** `VACUUM now` (default) vs delete-only; sweep orphan
  `storage/session_diff/*.json` (default on; on v1 optionally ask about
  `tool-output/`).

### Step 1 — Recon (read-only)

```sh
python3 "$SCRIPT" recon --cutoff "1 month ago" --basis time_updated
# Optional: --project-id <id> --version-scope <scope> --protect-archived
#           --no-protect-shared --title-pattern <pat> --keep-id <id>
#           --confirmed-current-id <id>
```

- If `S` is empty (and no approved v2 legacy orphans), report plainly and stop.
- Never touch `blocked_pending_migration_legacy` — tell the user to open
  OpenCode v2 and let migration finish first.
- If `current_id_at_recon` is empty (`OPENCODE_SESSION_ID` unset, common on v1),
  pass `--confirmed-current-id` from this conversation's session ID in Step 2
  (or obtain explicit user approval for `--allow-without-current-id`).

### Step 2 — Confirm (mandatory gate)

Run `python3 "$SCRIPT" show-plan` and present to the user for explicit approval:
1. **Approved sessions (`S`):** ID, v1/v2 + version, last active, worktree,
   root vs cascade-via-parent marker, and title.
2. **Excluded sessions:** IDs and reasons they were spared.
3. **(v2 only) Pre-existing legacy orphans:** explicit ID table (never just a
   count) + `sizes.legacy_pre_existing` as a separate opt-in, plus any
   `blocked_pending_migration_legacy` skipped.
4. **Space estimates:** `cli_freed_payload`, `legacy_leftover_for_S`,
   `legacy_pre_existing`, and SQLite `freelist_bytes`.

After confirmation, record the approved choices:

```sh
python3 "$SCRIPT" confirm --backup-mode none --do-vacuum --sweep-diff
# Add as confirmed: --clean-legacy-this-run --clean-legacy-pre-existing
#                   --confirmed-current-id <id> | --allow-without-current-id
```

### Step 3 — Backup (skip if `backup_mode == "none"`)

```sh
python3 "$SCRIPT" backup
```

Hard gate: aborts before deletion on any error. Restore note: on v2,
`opencode session import <file> --directory "<dir from manifest.json>"` restores
as a top-level session (omitting `--directory` overwrites with cwd; existing IDs
exit `0`). On v1, check `opencode session import --help` before restoring.

### Step 4 & 5 — Delete via CLI & verify

```sh
python3 "$SCRIPT" delete
```

Deletes minimal roots via `opencode session delete` after re-checking each live
subtree for unapproved/busy/fresh descendants, then verifies tables and FKs.
Report `still_in_S_not_deleted`, `skipped`, and `failed` honestly. **Stop** (do
not run Step 6 or 7) if `live_event_leftovers` or `protected_missing` is
non-empty, or if `fk_errors_now > fk_errors_before`.

### Step 6 — Optional legacy v1 cleanup (v2 only)

Run only if `mode == "v2"`, approved in Step 2, and Step 5 passed cleanly:

```sh
python3 "$SCRIPT" cleanup-legacy
```

Report any non-zero `residuals` without force-deleting.

### Step 7 — Reclaim space / VACUUM (if approved)

Online VACUUM blocks writers briefly. Check `python3 "$SCRIPT" active` first; if
other sessions besides current are active, warn the user and offer to defer.

```sh
python3 "$SCRIPT" vacuum
```

Note partial WAL truncation if `checkpoint_after` has `busy != 0` or
`0 <= checkpointed < log` (`log == -1` means non-WAL mode, normal on some v1
DBs). Report before/after `opencode.db` and data-dir sizes (`du -sh`).

### Step 8 — Data hygiene (optional, after session cleanup)

- **`storage/session_diff/*.json`:** `python3 "$SCRIPT" sweep-diff` (sweeps only
  files whose session ID is absent from the live session table).
- **`tool-output/`:** Leave alone on **v2** (7-day auto-clean; never run v1's
  `part`-only check on v2). On **v1** only if explicitly requested: extract
  referenced `tool_<id>` tokens from `part.data` in one Python pass (never a
  per-file SQL `LIKE`) and delete only unreferenced files.
- **`shell/`:** Leave alone (v2 auto-cleans after 7 days; filenames aren't
  message references).
- **`log/`:** Report sizes only (v2 auto-trims). Truncate manually (`: > file`,
  not `rm`) only when OpenCode is stopped.
- **`snapshot/<projectId>/`:** Leave alone unless a project has **0** remaining
  live sessions and the user explicitly confirms that directory (warn revert
  history is lost).

## Runtime gotchas

- `opencode session list` differs across versions (v1 may paginate or lack
  `--format json`; v2 shows current project top-level only) — rely on
  `scripts/oc_clean_lib.py` recon rather than CLI listing.
- `--standalone` runs an in-process server whose sessions may not appear in the
  background service's `session.active` (DB busy flags still help cover v2).
- On v1, `session.active` may be unavailable — rely on `confirmed_current_id`,
  cutoff/compacting checks, and explicit user confirmation.
