---
name: opencode-session-cleanup
description: List, filter, and safely delete old OpenCode sessions on both OpenCode v1 and v2 (auto-detected from the database schema), handle legacy v1 rows left behind by v2 deletes when present, and reclaim SQLite disk space. Use when asked to clean up or prune OpenCode session history, delete sessions older than a date, or shrink opencode.db.
---

# OpenCode Session Cleanup

Works on **both OpenCode v1 and OpenCode v2** devices. Never assume which version a machine
runs — detect mode from the live SQLite schema (`session_v2` table present = `v2`; otherwise
`v1`) and follow that mode's rules. `plan["mode"]` from Step 1 records the detected mode.

| | **v1 mode** (`session` is live) | **v2 mode** (`session_v2` is live; audited on v2.6.6) |
|---|---|---|
| Live session table | `session` (+ `message` -> `part`, `todo`, `session_share`, `event`/`event_sequence`) | `session_v2` (+ `session_message` -> `session_part`, inbox/assets/instructions/blobs, `event`/`event_sequence`) |
| Pre-v2 sessions | Already live in `session` | Migrated copies in `session_v2` + `session_message`, **plus** original legacy `session`/`message`/`part` rows |
| `opencode session delete <id>` removes | All of the above (`session` and cascades + events) | `session_v2` cascades + blobs + `event`/`event_sequence` — **NOT** legacy `session`/`message`/`part`/`todo` |
| `opencode db` | Available on v1 | Removed in v2 — **never run in v2 mode** |
| Top-level `opencode export` / `import` | v1 syntax (`opencode export <id>`) | Removed — use `opencode session export` / `opencode session import` |
| `opencode api` (`session.active`, `session.list`, `project.list`) | May not exist — code falls back safely to SQLite | Available |
| Step 6 (legacy v1 SQL cleanup) | **Never run in v1 mode** (Step 6 guard refuses anyway) | Optional, only with explicit user approval and `migration.v1-v2` phase `completed` |

## Hard safety rules

- **Ask before acting.** Never delete until cutoff, basis, project scope, protections, legacy
  cleanup choice (v2 only), and the exact session list are explicitly confirmed.
- **Live sessions: CLI only.** Always use `opencode session delete <id>`. NEVER run SQL `DELETE`
  on the live session table (`session` in v1, `session_v2` in v2) or its live message/part
  tables — that bypasses CLI/server cascades, event cleanup, and (on v2) job/shell interruption.
- **Only one SQL exception (v2 mode only, opt-in).** Step 6's guarded `DELETE FROM session` on
  legacy v1 rows absent from `session_v2`, only with user approval, `foreign_keys=ON` verified
  before `BEGIN`, and `migration.v1-v2` phase `completed`. Never on v1, never on live IDs.
- **Protect live work, downward-closed.** Never delete directly or via child cascade: current
  session + ancestors, active/busy/compacting sessions + ancestors (from `session.active` when
  available, plus DB flags where present), user-protected items. Only approve a set `S` closed
  under descendants (`Desc(s) ⊆ S` for all `s ∈ S`), and delete **only minimal roots**
  (`parent_id not in S`) so subtrees partition `S` with no overlap and no `Session not found`.
- **Never stop your own server.** Never run `opencode service stop`/`restart` (or kill server
  processes) from inside an agent session — if that service hosts you, you kill your own turn.
  Offline VACUUM/log work is for the *user* in an external terminal. (Also `opencode service`
  itself only exists on v2.)
- **Secrets & permissions.** `opencode.db` can hold tokens in `account`/`control_account`/
  `credential`/`env_secret` — never print them. Backups use `0700` dir / `0600` files. Never
  touch or print `auth.json` or `service.json` (server password).
- **Hands off by default:**
  - `snapshot/<projectId>/` — shared per-project git snapshots; leave unless 0 live sessions
    and explicit per-project confirmation.
  - `tool-output/` — on **v2** auto-cleaned after 7 days (leave alone); on **v1** sweep only
    unreferenced files if explicitly requested, checking `part` references (v1 stores tool
    outputs there).
  - `shell/` — v2 shell output auto-cleaned after 7 days (skip running jobs); filenames are not
    message references, so leave alone on both.
  - `log/` — auto-trimmed on v2; report size on both, leave alone unless explicitly requested.
  - `storage/session_diff/*.json` — v1 active diff cache, stale cache on v2; only ever sweep
    files whose session ID is absent from the **live** session table (`session` on v1,
    `session_v2` on v2). Default opt-in hygiene sweep is scoped to this.
- **Paths & portability (no machine assumptions):**
  - Never hardcode a username, hostname, home directory, or OS-specific user path.
  - Resolve data dir via `opencode debug paths` (`data` line) with fallback to
    `${XDG_DATA_HOME:-~/.local/share}/opencode` (`Path.home()` based in Python).
  - Temp helper/plan files go in `tempfile.gettempdir()` (never hardcode `/tmp` in code).
  - Backups default to `~/opencode-backup-<timestamp>` (`os.path.expanduser` / `Path.home()`).
  - Keep skill-internal references **relative to this skill's base directory**: this skill is
    self-contained in `SKILL.md`; if adding sibling files, reference them as `scripts/foo.py`,
    never absolute home paths.

## Storage notes for both modes

- `session_v2.parent_id` (v2) and `session.parent_id` (both) have no DB foreign key: `opencode
  session delete` recursion is implemented by OpenCode itself. Deleting a parent deletes its
  whole descendant subtree; re-deleting a cascade-deleted child exits `1` (`Session not found`).
- On v1, `session` lacks columns like `time_busy`/`time_idle`/`time_suspended`/`fork_session_id`,
  and pure v1 lacks tables like `session_v2`/`session_message`/`kv`. All library queries below
  check table/column existence and pad missing columns with `NULL`, so the same code runs on v1 and v2.

## Shared library (`oc_clean_lib.py` in temp dir)

Save the following block as `oc_clean_lib.py` inside `tempfile.gettempdir()` once per run
(`chmod 600`; find the dir with `python3 -c 'import tempfile; print(tempfile.gettempdir())'`).
All step snippets import it from there; nothing hardcodes `/tmp` or a user home.

```python
# oc_clean_lib.py
import calendar, json, os, re, shutil, sqlite3, subprocess, tempfile, time
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta
from pathlib import Path

TMP_DIR = Path(tempfile.gettempdir())

def oc_data():
    try:
        out = subprocess.check_output(["opencode", "debug", "paths"], text=True, timeout=30)
        for line in out.splitlines():
            p = line.split()
            if len(p) >= 2 and p[0] == "data":
                cand = os.path.expanduser(p[1])
                if os.path.isdir(cand):
                    return cand
    except Exception:
        pass
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(str(Path.home()), ".local", "share"), "opencode")

OC_DATA = oc_data()
OC_DB = os.path.join(OC_DATA, "opencode.db")
PLAN_FILE = TMP_DIR / f"oc_cleanup_plan_{os.getuid()}.json"
RESULT_FILE = TMP_DIR / f"oc_cleanup_result_{os.getuid()}.json"

def save_json_0600(path, obj):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)

def ro_connect(db_path=None):
    db_path = db_path or OC_DB
    try:
        return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30.0)
    except sqlite3.OperationalError:
        return sqlite3.connect(db_path, timeout=30.0)  # WAL -shm absent when server stopped

def existing_tables(con):
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}

def detect_mode(db_path=None):
    con = ro_connect(db_path)
    tables = existing_tables(con)
    con.close()
    return "v2" if "session_v2" in tables else "v1"

def select_dicts(con, table, cols):
    """Select cols from table, padding absent columns with None (v1/v2 schema differences)."""
    have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    sel = ", ".join(c if c in have else f"NULL AS {c}" for c in cols)
    return [dict(zip(cols, r)) for r in con.execute(f"SELECT {sel} FROM {table}")]

def api_json(op, *params):
    cmd = ["opencode", "api", op] + [x for k, v in params for x in ("--param", f"{k}={v}")]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"{op} failed ({p.returncode}): {p.stderr.strip()[:300]}")
    return json.loads(p.stdout)

def get_active_ids():
    try:
        return set((api_json("session.active").get("data") or {}).keys())
    except Exception:
        return set()  # v1 without session.active API

def project_map(db_path=None):
    pm = {}
    try:
        resp = api_json("project.list")
        rows = resp if isinstance(resp, list) else (resp.get("data") or [])
        pm.update({r["id"]: r.get("canonical", "") for r in rows})  # never print raw: base64 icons
    except Exception:
        pass  # v1 without opencode api
    con = ro_connect(db_path)
    try:
        for r in select_dicts(con, "project", ["id", "worktree"]):
            if r["id"] not in pm or not pm[r["id"]]:
                pm[r["id"]] = r["worktree"] or ""
    except Exception:
        pass
    finally:
        con.close()
    return pm

def list_all_sessions_api(page_limit=500):
    # v2 only; session.list defaults to limit=50 and cursor.next is NON-NULL on the last
    # non-empty page, and cursor carries its own filters/order.
    items, seen, cursor = [], set(), None
    for _ in range(2000):
        params = [("limit", page_limit), ("order", "desc")] if cursor is None else [("cursor", cursor)]
        resp = api_json("session.list", *params)
        data = resp.get("data") or []
        if not data:
            break
        items.extend(data)
        cursor = (resp.get("cursor") or {}).get("next")
        if not cursor or cursor in seen:
            break
        seen.add(cursor)
    return items

def parse_cutoff_ms(spec):
    now = datetime.now()
    m = re.fullmatch(r"(\d+)\s+(hour|day|week|month)s?\s+ago", spec.strip().lower())
    if m:
        n, unit = int(m.group(1)), m.group(2)
        if unit in ("hour", "day", "week"):
            secs = n * {"hour": 3600, "day": 86400, "week": 7 * 86400}[unit]
            return int((now - timedelta(seconds=secs)).timestamp() * 1000)
        idx = now.year * 12 + (now.month - 1) - n
        y, mo = divmod(idx, 12)
        day = min(now.day, calendar.monthrange(y, mo + 1)[1])
        return int(now.replace(year=y, month=mo + 1, day=day).timestamp() * 1000)
    return int(datetime.fromisoformat(spec.strip()).timestamp() * 1000)

def ancestor_chain(sid, parent):
    out, cur = set(), sid
    while cur is not None and cur not in out:
        out.add(cur)
        cur = parent.get(cur)
    return out

def compute_deletion_plan(all_rows, candidates, protected):
    """Unique maximal downward-closed subset S* of (candidates - protected)."""
    V = set(all_rows)
    parent = {sid: r["parent_id"] for sid, r in all_rows.items()}
    children = defaultdict(list)
    for sid, pid in parent.items():
        if pid in V:
            children[pid].append(sid)

    state, cycle_nodes = {}, set()
    for sid in V:
        if sid in state:
            continue
        path, idx, cur = [], {}, sid
        while cur in V and cur not in state:
            idx[cur] = len(path)
            path.append(cur)
            state[cur] = 0
            cur = parent[cur]
        if cur in idx:
            cycle_nodes.update(path[idx[cur]:])
        for n in path:
            state[n] = 1

    protected = (set(protected) | cycle_nodes) & V
    K = (V - set(candidates)) | protected
    blocked, q = set(K), deque(K)  # Anc(K): keep items + all their ancestors
    while q:
        pid = parent.get(q.popleft())
        if pid in V and pid not in blocked:
            blocked.add(pid)
            q.append(pid)

    S = V - blocked
    roots = sorted(sid for sid in S if parent.get(sid) not in S)
    assert S.isdisjoint(protected)
    covered = set()
    for r in roots:
        stack = [r]
        while stack:
            u = stack.pop()
            assert u not in covered
            covered.add(u)
            stack.extend(children[u])
    assert covered == S

    reasons = {}
    for sid in sorted(set(candidates) - S):
        reasons[sid] = (
            "parent_id cycle (DB anomaly)" if sid in cycle_nodes else
            "protected by active/user/automation/fork filter" if sid in protected else
            "ancestor of protected, newer, or otherwise excluded session"
        )
    return S, roots, reasons

def _sum_col(con, tables, table, col, keycol, ids):
    if table not in tables:
        return 0
    nb, ids = 0, sorted(ids)
    for i in range(0, len(ids), 500):
        r = con.execute(
            f"SELECT sum(length({col})) FROM {table} WHERE {keycol} IN (SELECT value FROM json_each(?))",
            (json.dumps(ids[i:i+500]),)).fetchone()
        nb += r[0] or 0
    return nb

def recon(params, db_path=None):
    con = ro_connect(db_path)
    tables = existing_tables(con)
    mode = "v2" if "session_v2" in tables else "v1"
    live_tbl = "session_v2" if mode == "v2" else "session"

    cols = ["id","parent_id","fork_session_id","project_id","title","time_created","time_updated",
            "time_archived","share_url","time_busy","time_idle","time_suspended","time_compacting","version","directory"]
    all_rows = {r["id"]: r for r in select_dicts(con, live_tbl, cols)}
    parent = {sid: r["parent_id"] for sid, r in all_rows.items()}
    V = set(all_rows)
    legacy_ids = {r["id"] for r in select_dicts(con, "session", ["id"])} if "session" in tables else set()

    current_id = os.environ.get("OPENCODE_SESSION_ID") or params.get("confirmed_current_id") or ""
    active_ids = get_active_ids()
    if mode == "v2":
        try:
            api_ids = {x["id"] for x in list_all_sessions_api()}
            if api_ids != V and (db_path or OC_DB) == OC_DB:
                print(f"WARN: session.list API returned {len(api_ids)} IDs vs {len(V)} in {live_tbl}")
        except Exception as e:
            print("WARN: opencode api session.list unavailable, using SQLite recon only:", str(e)[:120])
    pm = project_map(db_path)

    protected = set(active_ids)
    if current_id:
        protected |= ancestor_chain(current_id, parent)
    for sid, r in all_rows.items():
        if (r["time_suspended"] is not None or r["time_compacting"] is not None
                or (r["time_busy"] is not None and (r["time_idle"] is None or r["time_busy"] > r["time_idle"]))):
            protected |= ancestor_chain(sid, parent)
    auto_targets = set()
    if "automation" in tables:
        auto_targets = {r[0] for r in con.execute("SELECT DISTINCT session_id FROM automation WHERE session_id IS NOT NULL")}
    if params.get("protect_automation_targets", True):
        for aid in auto_targets:
            protected |= ancestor_chain(aid, parent)
    if params.get("protect_fork_origins", True):
        protected |= {r["fork_session_id"] for r in all_rows.values() if r["fork_session_id"]} & V

    # User protections (do NOT ancestor-expand user protections: protected parent + deletable child is fine)
    protected |= set(params.get("keep_ids", [])) & V
    for sid, r in all_rows.items():
        if params.get("protect_archived", False) and r["time_archived"] is not None:
            protected.add(sid)
        if params.get("protect_shared", True) and r["share_url"]:
            protected.add(sid)
        if any(p.lower() in (r["title"] or "").lower() for p in params.get("title_patterns", [])):
            protected.add(sid)

    cutoff_ms = params.get("cutoff_ms") or parse_cutoff_ms(params.get("cutoff_spec", "1 month ago"))
    basis = params.get("basis", "time_updated")
    pids = params.get("project_ids")
    vscope = params.get("version_scope", "all")  # "all" | "legacy_v1" | "native_v2"
    cands = set()
    for sid, r in all_rows.items():
        if r[basis] >= cutoff_ms or (pids is not None and r["project_id"] not in pids):
            continue
        is_v1_session = (sid in legacy_ids) if mode == "v2" else True
        if vscope == "legacy_v1" and not is_v1_session:
            continue
        if vscope == "native_v2" and (mode == "v1" or is_v1_session):
            continue
        cands.add(sid)
    S, roots, reasons = compute_deletion_plan(all_rows, cands, protected)

    mig_phase = None
    if mode == "v2" and "kv" in tables:
        try:
            mig_row = con.execute("SELECT value FROM kv WHERE key='migration.v1-v2'").fetchone()
            mig_phase = json.loads(mig_row[0]).get("phase") if mig_row and mig_row[0] else None
        except Exception:
            mig_phase = None

    # v2-only: legacy session rows not in session_v2 (CLI cannot delete them; reads session_v2 only).
    leg_s = (S & legacy_ids) if mode == "v2" else set()
    if mode == "v2":
        raw_orphans = (legacy_ids - V) - {current_id} - set(params.get("keep_ids", []))
        pre_orphans, pending_legacy = (raw_orphans, set()) if mig_phase == "completed" else (set(), raw_orphans)
        legacy_rows = {r["id"]: r for r in select_dicts(con, "session", ["id","parent_id","project_id","directory","title","time_updated"])}
    else:
        pre_orphans, pending_legacy, legacy_rows = set(), set(), {}

    rem = Counter(r["project_id"] for r in all_rows.values())
    for sid in S:
        rem[all_rows[sid]["project_id"]] -= 1

    rows_table = {}
    for sid in sorted(cands):
        r = all_rows[sid]
        rows_table[sid] = {"parent_id": r["parent_id"], "project_id": r["project_id"],
                           "worktree": pm.get(r["project_id"], "") or r.get("directory", ""),
                           "time_updated": r["time_updated"], "title": r["title"],
                           "version": r["version"], "is_v1": (sid in legacy_ids) if mode == "v2" else True}
    for sid in sorted(pre_orphans | pending_legacy):
        r = legacy_rows[sid]
        rows_table[sid] = {"parent_id": r["parent_id"], "project_id": r["project_id"],
                           "worktree": pm.get(r["project_id"], "") or r["directory"],
                           "time_updated": r["time_updated"], "title": r["title"],
                           "version": "legacy-v1", "is_v1": True}

    v2m = _sum_col(con, tables, "session_message", "data", "session_id", S)
    v2p = _sum_col(con, tables, "session_part", "data", "session_id", S)
    v1m = _sum_col(con, tables, "message", "data", "session_id", S)
    v1p = _sum_col(con, tables, "part", "data", "session_id", S)
    cli_freed = (v2m + v2p) if mode == "v2" else (v1m + v1p)
    leg_for_s = (v1m + v1p) if mode == "v2" else 0  # on v1 CLI already deletes message/part
    leg_pre = (_sum_col(con, tables, "message", "data", "session_id", pre_orphans)
               + _sum_col(con, tables, "part", "data", "session_id", pre_orphans))

    count_tables = ("session", "session_v2", "message", "part", "session_message", "session_part", "event", "event_sequence")
    plan = {
        "mode": mode, "live_table": live_tbl, "cutoff_ms": cutoff_ms, "basis": basis,
        "current_id_at_recon": current_id, "params": params,
        "S": sorted(S), "minimal_roots": roots,
        "excluded": {sid: reasons.get(sid, "protected") for sid in sorted(cands - S)},
        "protected_snapshot": sorted(protected & V),
        "pre_existing_legacy_orphans": sorted(pre_orphans),
        "blocked_pending_migration_legacy": sorted(pending_legacy),
        "legacy_ids_in_S": sorted(leg_s), "migration_phase": mig_phase,
        "base_fk_errors": len(con.execute("PRAGMA foreign_key_check").fetchall()),
        "base_counts": {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in count_tables if t in tables},
        "freelist_bytes": con.execute("PRAGMA freelist_count").fetchone()[0] * con.execute("PRAGMA page_size").fetchone()[0],
        "sizes": {"cli_freed_payload": cli_freed, "legacy_leftover_for_S": leg_for_s,
                  "legacy_pre_existing": leg_pre, "v2_message": v2m, "v2_part": v2p, "v1_message": v1m, "v1_part": v1p},
        "zero_projects_after": sorted(pid for pid, n in rem.items() if n == 0),
        "project_map": pm, "rows_table": rows_table,
    }
    con.close()
    save_json_0600(PLAN_FILE, plan)
    return plan

def run_backup(mode, rows_meta, all_S, db_path=None):
    mode = mode or "none"
    if mode == "none":
        return None
    db_path = db_path or OC_DB
    bdir = Path(os.path.expanduser("~")) / f"opencode-backup-{time.strftime('%Y%m%d-%H%M%S')}"
    os.umask(0o077)
    bdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(bdir, 0o700)

    if mode in ("export", "both"):
        manifest = {}
        is_v1 = detect_mode(db_path) == "v1"
        for sid in all_S:  # export EVERY ID in S, including cascade-deleted children
            p = subprocess.run(["opencode", "session", "export", sid], capture_output=True, text=True, timeout=120)
            if p.returncode != 0 and is_v1:
                p = subprocess.run(["opencode", "export", sid], capture_output=True, text=True, timeout=120)
            if p.returncode != 0:
                raise RuntimeError(f"ABORT: export failed for {sid}: {p.stderr[:300]}")
            doc = json.loads(p.stdout)
            if doc.get("info", {}).get("id") != sid or not isinstance(doc.get("messages"), list):
                raise RuntimeError(f"ABORT: bad export format for {sid}")
            save_json_0600(bdir / f"{sid}.json", doc)
            manifest[sid] = {
                "directory": doc["info"].get("location", {}).get("directory") or rows_meta.get(sid, {}).get("worktree", ""),
                "parent_id": rows_meta.get(sid, {}).get("parent_id"),
            }
        save_json_0600(bdir / "manifest.json", manifest)

    if mode in ("db", "both"):
        # WARNING: full DB backup can include OAuth tokens & credentials stored in SQLite!
        dst_db = bdir / "opencode.db"
        src = sqlite3.connect(db_path, timeout=30.0)
        dst = sqlite3.connect(str(dst_db))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        os.chmod(dst_db, 0o600)
        chk_con = sqlite3.connect(f"file:{dst_db}?mode=ro", uri=True)
        try:
            chk = chk_con.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            chk_con.close()
        if chk != "ok":
            raise RuntimeError(f"ABORT: backup quick_check failed: {chk}")
    return str(bdir)

def _live_subtree(rows, root):
    by_id = {r[0]: r for r in rows}
    if root not in by_id:
        return None, by_id
    kids = defaultdict(list)
    for r in rows:
        kids[r[1]].append(r[0])
    sub, stack = set(), [root]
    while stack:
        u = stack.pop()
        if u in sub:
            raise RuntimeError(f"cycle under {root} at {u}")
        sub.add(u)
        stack.extend(kids.get(u, ()))
    return sub, by_id

def delete_approved(plan, db_path=None):
    db_path = db_path or OC_DB
    S = set(plan["S"])
    cutoff_ms, basis = plan["cutoff_ms"], plan["basis"]
    current_id = os.environ.get("OPENCODE_SESSION_ID") or plan.get("confirmed_current_id") or ""
    if not current_id and not plan.get("allow_without_current_id"):
        raise RuntimeError("Current session ID unknown (OPENCODE_SESSION_ID unset). Set plan['confirmed_current_id'] "
                           "from conversation context, or get explicit user approval for plan['allow_without_current_id']=True")
    if current_id and current_id in S:
        raise RuntimeError("Refusing: current session in target set")

    mode = detect_mode(db_path)
    live_tbl = "session_v2" if mode == "v2" else "session"
    lcols = ["id", "parent_id", "time_created", "time_updated", "time_busy", "time_idle", "time_suspended", "time_compacting"]

    deleted_roots, skipped, failed = [], [], []
    for r in plan["minimal_roots"]:
        con = ro_connect(db_path)
        have = {x[1] for x in con.execute(f"PRAGMA table_info({live_tbl})")}
        sel_dyn = ", ".join(c if c in have else "NULL" for c in lcols)
        rows = con.execute(f"SELECT {sel_dyn} FROM {live_tbl}").fetchall()
        con.close()
        active = get_active_ids()  # returns set() gracefully if API absent
        try:
            sub, by_id = _live_subtree(rows, r)
        except RuntimeError as e:
            skipped.append((r, str(e)))
            continue
        if sub is None:
            skipped.append((r, f"already absent from {live_tbl}"))
            continue
        bi = 2 if basis == "time_created" else 3
        extra = sub - S
        busy = [u for u in sub if u in active or (current_id and u == current_id)
                or by_id[u][6] is not None or by_id[u][7] is not None
                or (by_id[u][4] is not None and (by_id[u][5] is None or by_id[u][4] > by_id[u][5]))]
        fresh = [u for u in sub if by_id[u][bi] >= cutoff_ms]
        if extra or busy or fresh:
            skipped.append((r, {"unapproved": sorted(extra), "busy": busy, "updated_since_recon": fresh}))
            continue
        p = subprocess.run(["opencode", "session", "delete", r], capture_output=True, text=True, timeout=180)
        if p.returncode == 0:
            deleted_roots.append(r)
        else:
            failed.append((r, p.returncode, (p.stderr or p.stdout).strip()[:300]))

    # Verification (Step 5) — checks only tables that exist and match mode semantics
    con = ro_connect(db_path)
    tables = existing_tables(con)
    j = json.dumps(sorted(S))
    still_live = {x[0] for x in con.execute(
        f"SELECT id FROM {live_tbl} WHERE id IN (SELECT value FROM json_each(?))", (j,))}
    deleted = sorted(S - still_live)
    jd = json.dumps(deleted)

    if mode == "v2":
        strict = [("session_v2", "id"), ("session_message", "session_id"), ("session_part", "session_id"),
                  ("session_inbox", "session_id"), ("session_asset", "session_id"),
                  ("instruction_state", "session_id"), ("instruction_entry", "session_id"),
                  ("codemode_repl_session", "session_id"), ("codemode_repl_blob_ref", "session_id"),
                  ("blob_ref", "session_id"), ("blob_ref_v2", "session_id"),
                  ("event", "aggregate_id"), ("event_sequence", "aggregate_id")]
    else:
        strict = [("session", "id"), ("message", "session_id"), ("part", "session_id"),
                  ("todo", "session_id"), ("session_share", "session_id"),
                  ("event", "aggregate_id"), ("event_sequence", "aggregate_id")]

    leftovers = {}
    for tbl, col in strict:
        if tbl not in tables:
            continue
        n = con.execute(f"SELECT count(*) FROM {tbl} WHERE {col} IN (SELECT value FROM json_each(?))", (jd,)).fetchone()[0]
        if n:
            leftovers[tbl] = n

    prot_missing = [r[0] for r in con.execute(
        f"SELECT value FROM json_each(?) WHERE value NOT IN (SELECT id FROM {live_tbl})",
        (json.dumps(plan.get("protected_snapshot", [])),))]

    side_refs = {}
    for tbl, col in [("job", "session_id"), ("job", "child_session_id"), ("blob_v2", "session_id"),
                     ("automation", "session_id"), ("artifact", "session_id")]:
        if tbl not in tables:
            continue
        have = {x[1] for x in con.execute(f"PRAGMA table_info({tbl})")}
        if col not in have:
            continue
        n = con.execute(f"SELECT count(*) FROM {tbl} WHERE {col} IN (SELECT value FROM json_each(?))", (jd,)).fetchone()[0]
        if n:
            side_refs[f"{tbl}.{col}"] = n

    legacy_left = {}
    if mode == "v2":
        for tbl, col in [("session", "id"), ("message", "session_id"), ("part", "session_id"),
                         ("todo", "session_id"), ("session_share", "session_id")]:
            if tbl not in tables:
                continue
            n = con.execute(f"SELECT count(*) FROM {tbl} WHERE {col} IN (SELECT value FROM json_each(?))", (jd,)).fetchone()[0]
            if n:
                legacy_left[tbl] = n
    fk_now = len(con.execute("PRAGMA foreign_key_check").fetchall())
    con.close()

    res = {"mode": mode, "deleted_ids": deleted, "still_in_S_not_deleted": sorted(still_live),
           "deleted_roots": deleted_roots, "skipped": skipped, "failed": failed,
           "live_event_leftovers": leftovers, "protected_missing": prot_missing,
           "side_table_refs": side_refs, "legacy_leftovers": legacy_left,
           "fk_errors_before": plan["base_fk_errors"], "fk_errors_now": fk_now}
    save_json_0600(RESULT_FILE, res)
    return res

def cleanup_legacy(ids, db_path=None):
    """v2 ONLY: clean legacy v1 session rows already absent from session_v2. Refuses on v1 DBs."""
    db_path = db_path or OC_DB
    ids = sorted({str(x) for x in ids if x})
    if not ids:
        return {"deleted_legacy_session_rows": 0}
    cur_env = os.environ.get("OPENCODE_SESSION_ID") or ""
    assert not cur_env or cur_env not in ids, "current session ID in legacy cleanup list"
    con = sqlite3.connect(db_path, timeout=30.0, isolation_level=None)
    try:
        cur = con.cursor()
        cur.execute("PRAGMA busy_timeout = 30000")
        cur.execute("PRAGMA foreign_keys = ON")
        assert cur.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign_keys not active"
        assert "session_v2" in existing_tables(con), "Refusing legacy cleanup on a v1 database (session_v2 absent)"
        mig = cur.execute("SELECT value FROM kv WHERE key='migration.v1-v2'").fetchone() if "kv" in existing_tables(con) else None
        assert mig and json.loads(mig[0]).get("phase") == "completed", "v1->v2 migration not completed"
        cur.execute("SELECT id FROM session_v2 WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))
        live = cur.fetchall()
        assert not live, f"Refusing: IDs still in session_v2: {live[:5]}"

        cur.execute("BEGIN IMMEDIATE")
        try:
            cur.execute("DELETE FROM session WHERE id IN (SELECT value FROM json_each(?)) "
                        "AND id NOT IN (SELECT id FROM session_v2)", (json.dumps(ids),))
            deleted_n = cur.rowcount
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise

        tables = existing_tables(con)
        residuals = {}
        for tbl in ("message", "part", "todo", "session_share"):
            if tbl not in tables:
                continue
            n = cur.execute(f"SELECT count(*) FROM {tbl} WHERE session_id IN (SELECT value FROM json_each(?))",
                            (json.dumps(ids),)).fetchone()[0]
            if n:
                residuals[tbl] = n
        return {"deleted_legacy_session_rows": deleted_n, "residuals": residuals,
                "fk_errors": len(cur.execute("PRAGMA foreign_key_check").fetchall())}
    finally:
        con.close()

def vacuum_db(db_path=None, data_dir=None):
    db_path = db_path or OC_DB
    data_dir = data_dir or OC_DATA
    db_size = os.path.getsize(db_path)
    wal_path = db_path + "-wal"
    wal_size = os.path.getsize(wal_path) if os.path.exists(wal_path) else 0
    tmp_dir = tempfile.gettempdir()
    free_data = shutil.disk_usage(data_dir).free
    free_tmp = shutil.disk_usage(tmp_dir).free
    if free_data < 1.6 * db_size + wal_size:
        raise RuntimeError("Insufficient free space in data dir for VACUUM+WAL; skipping VACUUM")
    if free_tmp < 1.3 * db_size:
        raise RuntimeError(f"Temp fs {tmp_dir} too small for VACUUM; re-run with SQLITE_TMPDIR on a roomy fs")

    con = sqlite3.connect(db_path, timeout=60.0, isolation_level=None)
    try:
        cur = con.cursor()
        cur.execute("PRAGMA busy_timeout = 60000")
        cp_before = cur.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()  # (busy, log, checkpointed)
        cur.execute("VACUUM")
        cp_after = cur.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        ok = cur.execute("PRAGMA integrity_check").fetchone()[0]
        assert ok == "ok", f"integrity_check failed: {ok}"
    finally:
        con.close()
    new_size = os.path.getsize(db_path)
    return {"db_before": db_size, "db_after": new_size, "reclaimed_bytes": db_size - new_size,
            "checkpoint_before": cp_before, "checkpoint_after": cp_after}

def sweep_session_diff(oc_data_dir=None, db_path=None):
    oc_data_dir = oc_data_dir or OC_DATA
    sd = Path(oc_data_dir) / "storage" / "session_diff"
    removed, freed = 0, 0
    if sd.is_dir():
        con = ro_connect(db_path)
        tables = existing_tables(con)
        live_tbl = "session_v2" if "session_v2" in tables else "session"  # live session table for this mode
        live_ids = {r[0] for r in con.execute(f"SELECT id FROM {live_tbl}")}
        con.close()
        for e in os.scandir(sd):
            if e.is_file(follow_symlinks=False) and e.name.endswith(".json"):
                sid = e.name[:-5]
                if sid and sid not in live_ids:
                    freed += e.stat().st_size
                    os.unlink(e.path)
                    removed += 1
    return {"removed_files": removed, "freed_bytes": freed}
```

## Step 0 — Ask the user (`question` tool)

State defaults plainly; collect before querying:
1. **Cutoff & basis**: default `"1 month ago"`, basis `time_updated` (last activity; alternative `time_created`).
2. **Project scope**: all projects (default), current project, or specific project IDs. (Current
   project ID = match `os.path.realpath(os.getcwd())` against `lib.project_map()` values — never
   `opencode session list[0]`, which fails or is empty when a project has 0 sessions.)
3. **Session version scope** (useful on upgraded v2 machines): `all` (default), `legacy_v1` (v1-origin
   sessions; on v2 = migrated sessions with a legacy `session` row), or `native_v2` (only on v2).
4. **Extra protections**: default recommend protecting shared (`share_url`); optional protect
   archived, title patterns, explicit keep-list. (Current + ancestors, active/busy/compacting +
   ancestors, fork origins, and automation targets where present are protected automatically.)
5. **Backup**: `none` (default), `export` (per-session JSON), `db` (full SQLite online backup), or
   `both`. Warn: on v2 `opencode session export` is a flat single-session transcript (no child
   sessions, `parentID` not preserved on import); full DB backups may contain tokens/secrets.
6. **Legacy v1 leftovers (v2 mode only — skip asking on pure v1 devices)**:
   `none`, `this_run` (recommended for space from pre-v2 sessions), or `both` (also clean pre-existing
   unreferenced legacy orphans not in `session_v2`, only when `migration.v1-v2` is `completed`).
7. **Reclaim timing**: `VACUUM now` (default, subject to disk/concurrency checks) or `delete only`.
8. **Hygiene**: sweep orphan `session_diff/` against the live session table (default) vs none. On v1
   optionally ask about orphan `tool-output/` too (off by default); snapshots, `shell/`, logs left alone.

If recon finds no candidates (and no approved pre-existing legacy orphans in v2), report plainly and stop.

## Step 1 — Recon (read-only)

First write `oc_clean_lib.py` from the Shared library block into `tempfile.gettempdir()` and `chmod 600` it, then:

```python
import json, sys, tempfile
sys.path.insert(0, tempfile.gettempdir())
import oc_clean_lib as lib

params = {
    "cutoff_spec": "1 month ago",  # or frozen integer "cutoff_ms" when re-running
    "basis": "time_updated",
    "project_ids": None,           # None = all, or list of project IDs
    "version_scope": "all",        # "all" | "legacy_v1" | "native_v2"
    "protect_archived": False,
    "protect_shared": True,
    "title_patterns": [],
    "keep_ids": [],
    # Set only if OPENCODE_SESSION_ID is unset in env (common on v1):
    # "confirmed_current_id": "<current session id from this conversation's context>",
}
plan = lib.recon(params)
print(json.dumps({k: plan[k] for k in ("mode", "live_table", "cutoff_ms", "S", "minimal_roots",
                                      "excluded", "sizes", "pre_existing_legacy_orphans",
                                      "blocked_pending_migration_legacy", "migration_phase",
                                      "zero_projects_after", "freelist_bytes")}, indent=2))
```

Branch on `plan["mode"]`:
- **`"v1"`**: live table is `session`. Step 4 deletes everything via CLI. **Skip Step 6 completely.**
  `session_diff` orphans are checked against `session`. Note if `get_active_ids()` returned empty
  because `session.active` isn't available on v1: rely on `time_compacting`/cutoff protections,
  `confirmed_current_id`, and explicit user confirmation.
- **`"v2"`**: live table is `session_v2`. Migrated v1 sessions (`is_v1: true`) also have legacy
  `session` rows that Step 4 leaves behind; Step 6 cleans those only if approved. Legacy-only rows
  absent from `session_v2` (`pre_existing_legacy_orphans`) are cleaned solely by Step 6.
- **Both modes**: never touch `blocked_pending_migration_legacy` rows — tell the user to open
  OpenCode v2 and let migration finish first. If `plan["current_id_at_recon"]` is `""`
  (`$OPENCODE_SESSION_ID` unset), set `confirmed_current_id` from the conversation's own session
  ID in Step 2 (or ask the user to explicitly confirm `allow_without_current_id=True`).

## Step 2 — Confirm (mandatory gate)

Show the user and require explicit `question` confirmation:
1. **Approved table** for every ID in `plan["S"]`: ID, type (`v1` if `rows_table[id]["is_v1"]` else
   `v2`, plus `version`), last active (`datetime.fromtimestamp(ms/1000)`), project worktree, parent
   marker (mark children cascade-deleted via minimal roots — not in `minimal_roots`), and title.
2. **Excluded/unsafe table**: IDs from `plan["excluded"]` and why they were spared.
3. **(v2 only) Pre-existing legacy orphans** (`plan["pre_existing_legacy_orphans"]`): explicit ID
   table (ID, last active, worktree, title from `rows_table`) plus `sizes["legacy_pre_existing"]`
   — never just a count — as a separate opt-in checkbox. Report `blocked_pending_migration_legacy`
   (if non-empty) as skipped because migration is not completed.
4. **Space estimates**: `sizes["cli_freed_payload"]` freed by CLI delete, `sizes["legacy_leftover_for_S"]`
   freed ONLY if legacy cleanup approved, and current SQLite freelist (`freelist_bytes`) reclaimable by VACUUM.
5. Confirm `backup_mode`, legacy cleanup flags (`clean_legacy_this_run`/`clean_legacy_pre_existing` —
   always `False` in v1 mode), `do_vacuum`, `sweep_diff`, and (when `OPENCODE_SESSION_ID` was unset)
   `confirmed_current_id` or explicit `allow_without_current_id`.

Record confirmed choices into the plan file before proceeding:

```python
import json, sys, tempfile
sys.path.insert(0, tempfile.gettempdir())
import oc_clean_lib as lib
plan = json.loads(lib.PLAN_FILE.read_text())
plan.update(backup_mode="none", do_vacuum=True, sweep_diff=True)
# Legacy cleanup flags: keep False on v1; set from user answers on v2 only.
plan["clean_legacy_this_run"] = False     # set True on v2 only if user approved
plan["clean_legacy_pre_existing"] = False # set True on v2 only if user approved and migration completed
# If OPENCODE_SESSION_ID was unset: plan["confirmed_current_id"] = "<confirmed session ID>"
lib.save_json_0600(lib.PLAN_FILE, plan)
```

## Step 3 — Backup (hard gate; skip if `backup_mode == "none"`)

```python
import json, sys, tempfile
sys.path.insert(0, tempfile.gettempdir())
import oc_clean_lib as lib
plan = json.loads(lib.PLAN_FILE.read_text())
print("Backup verified at:", lib.run_backup(plan.get("backup_mode", "none"), plan["rows_table"], plan["S"]))
```

Raises and stops before any deletion on failure. Export compatibility:
- `run_backup` uses `opencode session export <id>` and, in v1 mode, automatically falls back to
  v1 top-level `opencode export <id>` if `session export` is unsupported. Never use top-level
  `opencode export` on v2 (removed).
- On v2, `opencode session import <file> --directory "<dir from manifest.json>"` restores as a top-level
  session (`parentID` not preserved; `--directory` omitted = import overwrites directory with cwd).
  On an existing ID it prints `Session already exists` and exits **0**. Check `opencode session import --help` on v1 for its flags before restoring there.

## Step 4 — Delete via CLI & Step 5 — Verify

`delete_approved` deletes only minimal roots via `opencode session delete` (each subtree visited
once by CLI, avoiding `Session not found` exit-1 errors on cascade-deleted children). Immediately
before each root it re-reads the live session table and **skips the root** if any descendant is
unapproved, active/busy/suspended/compacting (per available signals), or updated since cutoff.
It then runs verification automatically, checking only tables that exist and applying v1 vs v2 rules.

```python
import json, sys, tempfile
sys.path.insert(0, tempfile.gettempdir())
import oc_clean_lib as lib
plan = json.loads(lib.PLAN_FILE.read_text())
res = lib.delete_approved(plan)
print(json.dumps({k: res[k] for k in res if k != "deleted_ids"}, indent=2))
print(f"deleted session IDs: {len(res['deleted_ids'])}")
```

Inspect and report `res` honestly:
- `still_in_S_not_deleted` / `skipped` / `failed`: sessions NOT deleted — never claim they were.
- `live_event_leftovers` must be `{}` and `protected_missing` must be `[]` on both v1 and v2.
  If either is non-empty, **stop** and do not run legacy cleanup or VACUUM.
- `legacy_leftovers` is non-empty only in v2 mode (rows CLI left behind for Step 6); on v1 leftovers
  in `session`/`message`/`part`/`todo`/`session_share` appear in `live_event_leftovers` instead.
- `fk_errors_now` must not exceed `fk_errors_before`.

## Step 6 — Optional legacy v1 cleanup (v2 mode ONLY — never run on v1)

Only run in `mode == "v2"` with user approval recorded in Step 2, and only after `live_event_leftovers == {}`:

```python
import json, sys, tempfile
sys.path.insert(0, tempfile.gettempdir())
import oc_clean_lib as lib
plan = json.loads(lib.PLAN_FILE.read_text())
if plan.get("mode") != "v2":
    raise SystemExit("Refusing Step 6 on v1 mode")
ids = []
if plan.get("clean_legacy_this_run"):
    res = json.loads(lib.RESULT_FILE.read_text())
    ids += res["deleted_ids"]
if plan.get("clean_legacy_pre_existing"):
    ids += plan.get("pre_existing_legacy_orphans", [])
print(lib.cleanup_legacy(ids))
```

`cleanup_legacy` refuses on databases without `session_v2`, requires `migration.v1-v2` phase
`completed`, `foreign_keys == 1` before `BEGIN IMMEDIATE`, and `0` matching IDs in `session_v2`
(all verified before writing). FK cascade (`session -> message -> part` via `message_id`,
`session -> todo`/`session_share`) removes children in one transaction. Non-zero `residuals` are
reported, never force-deleted without further explicit confirmation and `NOT IN` guards on both
`session` and `message`.

## Step 7 — Reclaim space / VACUUM (only if `do_vacuum`)

Works on both v1 and v2 via Python's SQLite (on v1 `opencode db` also exists, but is not needed).
Online VACUUM blocks writers for seconds to tens of seconds. Check `lib.get_active_ids()` first:
if other sessions besides current are running, warn the user and offer to defer or run offline in an
external terminal. Never stop/restart a service yourself.

```python
import json, sys, tempfile
sys.path.insert(0, tempfile.gettempdir())
import oc_clean_lib as lib
plan = json.loads(lib.PLAN_FILE.read_text())
if plan.get("do_vacuum"):
    print(lib.vacuum_db())
```

`checkpoint_before`/`checkpoint_after` are `(busy, log, checkpointed)` tuples — if `busy != 0` or
(`log >= 0` and `checkpointed < log`), mention other connections held the WAL so truncation was
partial. (`log == -1` just means the DB is in non-WAL journal mode — normal on some v1 DBs; VACUUM
still ran.) Report before/after `opencode.db` and data dir sizes (`du -sh` on the resolved data dir).

## Step 8 — Data hygiene (optional; after session cleanup)

`session_diff/` orphans (safe on both modes; checked against `session` on v1 and `session_v2` on v2):

```python
import json, sys, tempfile
sys.path.insert(0, tempfile.gettempdir())
import oc_clean_lib as lib
plan = json.loads(lib.PLAN_FILE.read_text())
if plan.get("sweep_diff"):
    print(lib.sweep_session_diff())
```

Other areas:
- `tool-output/`:
  - **v2**: leave alone (7-day auto-clean). Never run v1's `part`-only orphan check on v2 — v2
    references live in `session_part`/`session_message`.
  - **v1** (only if user explicitly requested): orphan iff no row in `part` mentions the file's
    basename (`tool_<id>`). Batch-check efficiently in Python by extracting `tool_...` tokens with
    a regex from all `part.data` in ONE pass (never run a `LIKE '%id%'` SQL query per file — that is
    O(files × DB size) and painfully slow). Delete only unreferenced files and report bytes freed.
- `shell/`: leave alone (v2 7-day cleaner skips running jobs; filenames not message references).
- `log/`: report sizes only; v2 auto-trims. Only truncate manually when OpenCode is **stopped**
  (prefer `: > file` over `rm` — deleting an open log file leaves its inode allocated until exit).
- `snapshot/<projectId>/`: map project IDs via `project_map()` and count remaining sessions per
  project from the **live** session table (`session` on v1, `session_v2` on v2). Only offer a
  specific project's snapshot dir when it has **0** remaining live sessions and the user explicitly
  confirms that directory — warn that revert history for that project's deleted sessions is lost too.

## Gotchas summary

- `opencode session list` behavior differs across versions (v1 may show current + global and may
  lack `--format json` or page through a pager; v2 shows current project top-level only). This
  skill's recon uses direct read-only SQLite on the live session table, so it works on all versions.
- On v2 `opencode api session.list` defaults to `limit=50`, `order` accepts only `asc`/`desc`,
  `parentID=null` means root sessions only, and `cursor.next` is non-null on the last non-empty page.
  `opencode api project.list` returns a bare array with large base64 `icon` fields — never print raw.
- `--standalone` runs an in-process server outside a background service; its running sessions may
  not appear in the background service's `session.active` (DB busy checks help cover v2).
- `PRAGMA foreign_keys` defaults to **OFF** on new SQLite connections and is a no-op inside a transaction.
- Restart OpenCode after editing this skill so changes reload cleanly.
