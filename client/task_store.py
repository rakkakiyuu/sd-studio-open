"""Persists task snapshots, drawing a fresh random seed for new tasks and reusing the saved seed on retry."""
from __future__ import annotations

import json
import secrets
import threading

import gallery

MAX_SEED = 2**32 - 1
_schema_lock = threading.Lock()
_ready = False


def init() -> None:
    global _ready
    with _schema_lock:
        if _ready:
            return
        with gallery.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS generation_tasks (
                    id TEXT PRIMARY KEY, params TEXT NOT NULL, state TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS generation_tasks_request_id
                    ON generation_tasks(json_extract(state, '$.request_id'));
            """)
        _ready = True


def public(job: dict, conn=None) -> dict:
    state = {key: value for key, value in job.items() if key != "params"}
    images = state.get("images") or []
    live = (gallery._existing_image_ids(conn, images) if conn is not None
            else gallery.existing_image_ids(images))
    state["images"] = [image_id for image_id in images if image_id in live]
    return state


def create(job: dict, *, reuse: bool = False) -> None:
    """Persist to disk before enqueuing without scanning history, deduplicating, or maintaining seed exclusions."""
    init()
    params = job["params"]
    with gallery.connect() as conn:
        if job["kind"] in ("txt2img", "img2img") and not reuse:
            count = int(params.get("batch_count", 1))
            base = int(params.get("seed", -1))
            if base == -1:
                base = secrets.randbelow(MAX_SEED - count + 2)
            if base + count - 1 > 2**53 - 1:
                raise ValueError("种子超出支持范围，无法分配连续种子")
            plan = list(range(base, base + count))
            params.update(seed=base, _seed_plan=plan,
                          _group_id=job["id"], _group_size=count)
        plan = params.get("_seed_plan") or []
        job.update(seeds=plan, group_id=params.get("_group_id", ""),
                   group_size=int(params.get("_group_size", 1)))
        conn.execute("INSERT INTO generation_tasks(id,params,state) VALUES(?,?,?)",
                     (job["id"], json.dumps(params, ensure_ascii=False),
                      json.dumps(public(job, conn), ensure_ascii=False)))


def save(job: dict) -> None:
    init()
    with gallery.connect() as conn:
        conn.execute("UPDATE generation_tasks SET state=? WHERE id=?",
                     (json.dumps(public(job, conn), ensure_ascii=False), job["id"]))


def load(limit: int = 200, *, include_failed: bool = False) -> list[dict]:
    init()
    with gallery.connect() as conn:
        if include_failed:
            # Failure history does not count toward the recent task limit, so recovery entries are not lost after consecutive successful generations and a restart.
            rows = conn.execute("""
                SELECT state FROM generation_tasks
                WHERE json_extract(state, '$.status') = 'failed'
                   OR rowid IN (SELECT rowid FROM generation_tasks ORDER BY rowid DESC LIMIT ?)
                ORDER BY rowid DESC
            """, (limit,)).fetchall()
        else:
            rows = conn.execute("SELECT state FROM generation_tasks ORDER BY rowid DESC LIMIT ?",
                                (limit,)).fetchall()
        restored = [dict(json.loads(row[0]), params={}) for row in reversed(rows)]
        live = gallery._existing_image_ids(conn, [i for job in restored for i in job.get("images", [])])
        for job in restored:
            images = job.get("images") or []
            job["images"] = [i for i in images if i in live]
            if job["images"] != images:
                conn.execute("UPDATE generation_tasks SET state=? WHERE id=?",
                             (json.dumps(public(job, conn), ensure_ascii=False), job["id"]))
    return restored


def snapshot(job_id: str) -> dict | None:
    init()
    with gallery.connect() as conn:
        row = conn.execute("SELECT params FROM generation_tasks WHERE id=?", (job_id,)).fetchone()
    return json.loads(row[0]) if row else None


def find_request(request_id: str) -> dict | None:
    """Restore persisted tasks by request number for retransmissions after service restarts or lost responses."""
    if not request_id:
        return None
    init()
    with gallery.connect() as conn:
        row = conn.execute("""
            SELECT state, params FROM generation_tasks
            WHERE json_extract(state, '$.request_id') = ?
            ORDER BY rowid DESC LIMIT 1
        """, (request_id,)).fetchone()
        if row is None:
            return None
        job = dict(json.loads(row[0]), params=json.loads(row[1]))
        job["images"] = public(job, conn)["images"]
        return job


def remove(ids: list[str]) -> None:
    init()
    with gallery.connect() as conn:
        conn.executemany("DELETE FROM generation_tasks WHERE id=?", [(i,) for i in ids])
