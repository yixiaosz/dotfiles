#!/usr/bin/env python3
"""Shared library and CLI for safe OpenCode v1/v2 session cleanup."""
import argparse
import calendar
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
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
    return os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.join(str(Path.home()), ".local", "share"),
        "opencode",
    )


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
            (json.dumps(ids[i:i + 500]),),
        ).fetchone()
        nb += r[0] or 0
    return nb


def recon(params, db_path=None):
    con = ro_connect(db_path)
    tables = existing_tables(con)
    mode = "v2" if "session_v2" in tables else "v1"
    live_tbl = "session_v2" if mode == "v2" else "session"

    cols = [
        "id", "parent_id", "fork_session_id", "project_id", "title", "time_created", "time_updated",
        "time_archived", "share_url", "time_busy", "time_idle", "time_suspended", "time_compacting",
        "version", "directory",
    ]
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
                print(
                    f"WARN: session.list API returned {len(api_ids)} IDs vs {len(V)} in {live_tbl}",
                    file=sys.stderr,
                )
        except Exception as e:
            print("WARN: opencode api session.list unavailable, using SQLite recon only:", str(e)[:120], file=sys.stderr)
    pm = project_map(db_path)

    protected = set(active_ids)
    if current_id:
        protected |= ancestor_chain(current_id, parent)
    for sid, r in all_rows.items():
        if (
            r["time_suspended"] is not None
            or r["time_compacting"] is not None
            or (r["time_busy"] is not None and (r["time_idle"] is None or r["time_busy"] > r["time_idle"]))
        ):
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
        legacy_rows = {
            r["id"]: r
            for r in select_dicts(con, "session", ["id", "parent_id", "project_id", "directory", "title", "time_updated"])
        }
    else:
        pre_orphans, pending_legacy, legacy_rows = set(), set(), {}

    rem = Counter(r["project_id"] for r in all_rows.values())
    for sid in S:
        rem[all_rows[sid]["project_id"]] -= 1

    rows_table = {}
    for sid in sorted(cands):
        r = all_rows[sid]
        rows_table[sid] = {
            "parent_id": r["parent_id"],
            "project_id": r["project_id"],
            "worktree": pm.get(r["project_id"], "") or r.get("directory", ""),
            "time_updated": r["time_updated"],
            "title": r["title"],
            "version": r["version"],
            "is_v1": (sid in legacy_ids) if mode == "v2" else True,
        }
    for sid in sorted(pre_orphans | pending_legacy):
        r = legacy_rows[sid]
        rows_table[sid] = {
            "parent_id": r["parent_id"],
            "project_id": r["project_id"],
            "worktree": pm.get(r["project_id"], "") or r["directory"],
            "time_updated": r["time_updated"],
            "title": r["title"],
            "version": "legacy-v1",
            "is_v1": True,
        }

    v2m = _sum_col(con, tables, "session_message", "data", "session_id", S)
    v2p = _sum_col(con, tables, "session_part", "data", "session_id", S)
    v1m = _sum_col(con, tables, "message", "data", "session_id", S)
    v1p = _sum_col(con, tables, "part", "data", "session_id", S)
    cli_freed = (v2m + v2p) if mode == "v2" else (v1m + v1p)
    leg_for_s = (v1m + v1p) if mode == "v2" else 0
    leg_pre = (
        _sum_col(con, tables, "message", "data", "session_id", pre_orphans)
        + _sum_col(con, tables, "part", "data", "session_id", pre_orphans)
    )

    count_tables = ("session", "session_v2", "message", "part", "session_message", "session_part", "event", "event_sequence")
    plan = {
        "mode": mode,
        "live_table": live_tbl,
        "cutoff_ms": cutoff_ms,
        "basis": basis,
        "current_id_at_recon": current_id,
        "params": params,
        "S": sorted(S),
        "minimal_roots": roots,
        "excluded": {sid: reasons.get(sid, "protected") for sid in sorted(cands - S)},
        "protected_snapshot": sorted(protected & V),
        "pre_existing_legacy_orphans": sorted(pre_orphans),
        "blocked_pending_migration_legacy": sorted(pending_legacy),
        "legacy_ids_in_S": sorted(leg_s),
        "migration_phase": mig_phase,
        "base_fk_errors": len(con.execute("PRAGMA foreign_key_check").fetchall()),
        "base_counts": {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in count_tables if t in tables},
        "freelist_bytes": con.execute("PRAGMA freelist_count").fetchone()[0] * con.execute("PRAGMA page_size").fetchone()[0],
        "sizes": {
            "cli_freed_payload": cli_freed,
            "legacy_leftover_for_S": leg_for_s,
            "legacy_pre_existing": leg_pre,
            "v2_message": v2m,
            "v2_part": v2p,
            "v1_message": v1m,
            "v1_part": v1p,
        },
        "zero_projects_after": sorted(pid for pid, n in rem.items() if n == 0),
        "project_map": pm,
        "rows_table": rows_table,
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
        raise RuntimeError(
            "Current session ID unknown (OPENCODE_SESSION_ID unset). Set plan['confirmed_current_id'] "
            "from conversation context, or get explicit user approval for plan['allow_without_current_id']=True"
        )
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
        busy = [
            u for u in sub
            if u in active
            or (current_id and u == current_id)
            or by_id[u][6] is not None
            or by_id[u][7] is not None
            or (by_id[u][4] is not None and (by_id[u][5] is None or by_id[u][4] > by_id[u][5]))
        ]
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
    still_live = {
        x[0] for x in con.execute(f"SELECT id FROM {live_tbl} WHERE id IN (SELECT value FROM json_each(?))", (j,))
    }
    deleted = sorted(S - still_live)
    jd = json.dumps(deleted)

    if mode == "v2":
        strict = [
            ("session_v2", "id"), ("session_message", "session_id"), ("session_part", "session_id"),
            ("session_inbox", "session_id"), ("session_asset", "session_id"),
            ("instruction_state", "session_id"), ("instruction_entry", "session_id"),
            ("codemode_repl_session", "session_id"), ("codemode_repl_blob_ref", "session_id"),
            ("blob_ref", "session_id"), ("blob_ref_v2", "session_id"),
            ("event", "aggregate_id"), ("event_sequence", "aggregate_id"),
        ]
    else:
        strict = [
            ("session", "id"), ("message", "session_id"), ("part", "session_id"),
            ("todo", "session_id"), ("session_share", "session_id"),
            ("event", "aggregate_id"), ("event_sequence", "aggregate_id"),
        ]

    leftovers = {}
    for tbl, col in strict:
        if tbl not in tables:
            continue
        n = con.execute(f"SELECT count(*) FROM {tbl} WHERE {col} IN (SELECT value FROM json_each(?))", (jd,)).fetchone()[0]
        if n:
            leftovers[tbl] = n

    prot_missing = [
        r[0] for r in con.execute(
            f"SELECT value FROM json_each(?) WHERE value NOT IN (SELECT id FROM {live_tbl})",
            (json.dumps(plan.get("protected_snapshot", [])),),
        )
    ]

    side_refs = {}
    for tbl, col in [
        ("job", "session_id"), ("job", "child_session_id"), ("blob_v2", "session_id"),
        ("automation", "session_id"), ("artifact", "session_id"),
    ]:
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
        for tbl, col in [
            ("session", "id"), ("message", "session_id"), ("part", "session_id"),
            ("todo", "session_id"), ("session_share", "session_id"),
        ]:
            if tbl not in tables:
                continue
            n = con.execute(f"SELECT count(*) FROM {tbl} WHERE {col} IN (SELECT value FROM json_each(?))", (jd,)).fetchone()[0]
            if n:
                legacy_left[tbl] = n
    fk_now = len(con.execute("PRAGMA foreign_key_check").fetchall())
    con.close()

    res = {
        "mode": mode,
        "deleted_ids": deleted,
        "still_in_S_not_deleted": sorted(still_live),
        "deleted_roots": deleted_roots,
        "skipped": skipped,
        "failed": failed,
        "live_event_leftovers": leftovers,
        "protected_missing": prot_missing,
        "side_table_refs": side_refs,
        "legacy_leftovers": legacy_left,
        "fk_errors_before": plan["base_fk_errors"],
        "fk_errors_now": fk_now,
    }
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
            cur.execute(
                "DELETE FROM session WHERE id IN (SELECT value FROM json_each(?)) "
                "AND id NOT IN (SELECT id FROM session_v2)",
                (json.dumps(ids),),
            )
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
            n = cur.execute(
                f"SELECT count(*) FROM {tbl} WHERE session_id IN (SELECT value FROM json_each(?))",
                (json.dumps(ids),),
            ).fetchone()[0]
            if n:
                residuals[tbl] = n
        return {
            "deleted_legacy_session_rows": deleted_n,
            "residuals": residuals,
            "fk_errors": len(cur.execute("PRAGMA foreign_key_check").fetchall()),
        }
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
        cp_before = cur.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        cur.execute("VACUUM")
        cp_after = cur.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        ok = cur.execute("PRAGMA integrity_check").fetchone()[0]
        assert ok == "ok", f"integrity_check failed: {ok}"
    finally:
        con.close()
    new_size = os.path.getsize(db_path)
    return {
        "db_before": db_size,
        "db_after": new_size,
        "reclaimed_bytes": db_size - new_size,
        "checkpoint_before": cp_before,
        "checkpoint_after": cp_after,
    }


def sweep_session_diff(oc_data_dir=None, db_path=None):
    oc_data_dir = oc_data_dir or OC_DATA
    sd = Path(oc_data_dir) / "storage" / "session_diff"
    removed, freed = 0, 0
    if sd.is_dir():
        con = ro_connect(db_path)
        tables = existing_tables(con)
        live_tbl = "session_v2" if "session_v2" in tables else "session"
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


def _load_plan():
    return json.loads(PLAN_FILE.read_text())


def _fmt_ts(ms):
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M") if ms else "-"


def main():
    p = argparse.ArgumentParser(description="Safe OpenCode v1/v2 session cleanup helper")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("projects", help="Print project_id -> worktree map")
    sub.add_parser("active", help="Print active session IDs")

    pr = sub.add_parser("recon", help="Read-only recon; writes plan JSON")
    pr.add_argument("--params", help="JSON object overriding recon params")
    pr.add_argument("--cutoff", default="1 month ago", help="Cutoff spec (e.g. '1 month ago' or ISO date)")
    pr.add_argument("--basis", choices=("time_updated", "time_created"), default="time_updated")
    pr.add_argument("--project-id", action="append", dest="project_ids")
    pr.add_argument("--version-scope", choices=("all", "legacy_v1", "native_v2"), default="all")
    pr.add_argument("--protect-archived", action="store_true")
    pr.add_argument("--no-protect-shared", action="store_true")
    pr.add_argument("--title-pattern", action="append", dest="title_patterns", default=[])
    pr.add_argument("--keep-id", action="append", dest="keep_ids", default=[])
    pr.add_argument("--confirmed-current-id", default="")

    sub.add_parser("show-plan", help="Print confirmation view from saved plan")

    pc = sub.add_parser("confirm", help="Record user-confirmed flags into saved plan")
    pc.add_argument("--backup-mode", choices=("none", "export", "db", "both"), default="none")
    pc.add_argument("--do-vacuum", action=argparse.BooleanOptionalAction, default=True)
    pc.add_argument("--sweep-diff", action=argparse.BooleanOptionalAction, default=True)
    pc.add_argument("--clean-legacy-this-run", action="store_true")
    pc.add_argument("--clean-legacy-pre-existing", action="store_true")
    pc.add_argument("--confirmed-current-id")
    pc.add_argument("--allow-without-current-id", action="store_true")

    sub.add_parser("backup", help="Run confirmed backup (hard gate)")
    sub.add_parser("delete", help="Delete approved minimal roots via CLI and verify")
    sub.add_parser("cleanup-legacy", help="v2 only: delete confirmed legacy v1 rows absent from session_v2")
    sub.add_parser("vacuum", help="Run SQLite VACUUM if approved in plan")
    sub.add_parser("sweep-diff", help="Sweep orphan storage/session_diff/*.json if approved in plan")

    args = p.parse_args()

    if args.cmd == "projects":
        print(json.dumps({"data_dir": OC_DATA, "projects": project_map()}, indent=2))
    elif args.cmd == "active":
        print(json.dumps(sorted(get_active_ids()), indent=2))
    elif args.cmd == "recon":
        params = {
            "cutoff_spec": args.cutoff,
            "basis": args.basis,
            "project_ids": args.project_ids,
            "version_scope": args.version_scope,
            "protect_archived": args.protect_archived,
            "protect_shared": not args.no_protect_shared,
            "title_patterns": args.title_patterns,
            "keep_ids": args.keep_ids,
        }
        if args.confirmed_current_id:
            params["confirmed_current_id"] = args.confirmed_current_id
        if args.params:
            params.update(json.loads(args.params))
        plan = recon(params)
        keys = (
            "mode", "live_table", "cutoff_ms", "current_id_at_recon", "S", "minimal_roots",
            "excluded", "sizes", "pre_existing_legacy_orphans", "blocked_pending_migration_legacy",
            "migration_phase", "zero_projects_after", "freelist_bytes",
        )
        print(json.dumps({k: plan[k] for k in keys}, indent=2))
    elif args.cmd == "show-plan":
        plan = _load_plan()
        roots = set(plan["minimal_roots"])
        rt = plan["rows_table"]
        out = {
            "mode": plan["mode"],
            "plan_file": str(PLAN_FILE),
            "current_id_at_recon": plan["current_id_at_recon"],
            "migration_phase": plan["migration_phase"],
            "approved": [
                {
                    "id": sid,
                    "type": "v1" if rt[sid]["is_v1"] else "v2",
                    "version": rt[sid]["version"],
                    "last_active": _fmt_ts(rt[sid]["time_updated"]),
                    "worktree": rt[sid]["worktree"],
                    "delete_via": "root" if sid in roots else f"cascade(parent={rt[sid]['parent_id']})",
                    "title": rt[sid]["title"],
                }
                for sid in plan["S"]
            ],
            "excluded": plan["excluded"],
            "pre_existing_legacy_orphans": [
                {
                    "id": sid,
                    "last_active": _fmt_ts(rt[sid]["time_updated"]),
                    "worktree": rt[sid]["worktree"],
                    "title": rt[sid]["title"],
                }
                for sid in plan["pre_existing_legacy_orphans"]
            ],
            "blocked_pending_migration_legacy": plan["blocked_pending_migration_legacy"],
            "sizes": plan["sizes"],
            "freelist_bytes": plan["freelist_bytes"],
        }
        print(json.dumps(out, indent=2))
    elif args.cmd == "confirm":
        plan = _load_plan()
        if (args.clean_legacy_this_run or args.clean_legacy_pre_existing) and plan.get("mode") != "v2":
            raise SystemExit("Refusing legacy cleanup flags in v1 mode")
        plan.update(
            backup_mode=args.backup_mode,
            do_vacuum=args.do_vacuum,
            sweep_diff=args.sweep_diff,
            clean_legacy_this_run=args.clean_legacy_this_run,
            clean_legacy_pre_existing=args.clean_legacy_pre_existing,
        )
        if args.confirmed_current_id:
            plan["confirmed_current_id"] = args.confirmed_current_id
        if args.allow_without_current_id:
            plan["allow_without_current_id"] = True
        save_json_0600(PLAN_FILE, plan)
        print(json.dumps({
            "plan_file": str(PLAN_FILE),
            "mode": plan["mode"],
            "backup_mode": plan["backup_mode"],
            "do_vacuum": plan["do_vacuum"],
            "sweep_diff": plan["sweep_diff"],
            "clean_legacy_this_run": plan["clean_legacy_this_run"],
            "clean_legacy_pre_existing": plan["clean_legacy_pre_existing"],
        }, indent=2))
    elif args.cmd == "backup":
        plan = _load_plan()
        print("Backup verified at:", run_backup(plan.get("backup_mode", "none"), plan["rows_table"], plan["S"]))
    elif args.cmd == "delete":
        plan = _load_plan()
        res = delete_approved(plan)
        summary = {k: res[k] for k in res if k != "deleted_ids"}
        summary["deleted_count"] = len(res["deleted_ids"])
        print(json.dumps(summary, indent=2))
    elif args.cmd == "cleanup-legacy":
        plan = _load_plan()
        if plan.get("mode") != "v2":
            raise SystemExit("Refusing Step 6 on v1 mode")
        ids = []
        if plan.get("clean_legacy_this_run"):
            res = json.loads(RESULT_FILE.read_text())
            ids += res["deleted_ids"]
        if plan.get("clean_legacy_pre_existing"):
            ids += plan.get("pre_existing_legacy_orphans", [])
        print(json.dumps(cleanup_legacy(ids), indent=2))
    elif args.cmd == "vacuum":
        plan = _load_plan()
        if plan.get("do_vacuum"):
            print(json.dumps(vacuum_db(), indent=2))
        else:
            print("Skipped: do_vacuum is False in plan")
    elif args.cmd == "sweep-diff":
        plan = _load_plan()
        if plan.get("sweep_diff"):
            print(json.dumps(sweep_session_diff(), indent=2))
        else:
            print("Skipped: sweep_diff is False in plan")


if __name__ == "__main__":
    main()
