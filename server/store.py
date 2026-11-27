#!/usr/bin/env python3
"""SQLite persistence for Easel Motion Studio."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import paths
except ImportError:  # running from server/ directly
    import paths  # type: ignore

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
DATA_DIR = paths.USER_ROOT / "data"
DB_PATH = DATA_DIR / "studio.db"

_write_lock = threading.RLock()
SCHEMA_VERSION = 1


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connection() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                template_id TEXT NOT NULL,
                template_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                script TEXT NOT NULL DEFAULT '',
                workflow TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                step TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending',
                progress INTEGER NOT NULL DEFAULT 0,
                message TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs(project_id);
            """
        )
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < SCHEMA_VERSION:
            # 目前只有 0 → 1；后续加列时在这里按版本号顺序 ALTER。
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


def create_project(project_id: str, name: str, template_id: str, template_name: str, workflow: list[str]) -> dict:
    with _write_lock, connection() as conn:
        timestamp = now()
        conn.execute(
            "INSERT INTO projects (id, name, template_id, template_name, status, script, workflow, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'draft', '', ?, ?, ?)",
            (project_id, name, template_id, template_name, json.dumps(workflow, ensure_ascii=False), timestamp, timestamp),
        )
    return get_project(project_id)


def get_project(project_id: str) -> dict | None:
    with connection() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return dict(row) if row else None


def list_projects() -> list[dict]:
    with connection() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
    return [dict(row) for row in rows]


def update_project_script(project_id: str, script: str) -> dict | None:
    with _write_lock, connection() as conn:
        conn.execute("UPDATE projects SET script = ?, updated_at = ? WHERE id = ?", (script, now(), project_id))
    return get_project(project_id)


def update_project_name(project_id: str, name: str) -> dict | None:
    with _write_lock, connection() as conn:
        conn.execute("UPDATE projects SET name = ?, updated_at = ? WHERE id = ?", (name, now(), project_id))
    return get_project(project_id)


def update_project_status(project_id: str, status: str) -> None:
    with _write_lock, connection() as conn:
        conn.execute("UPDATE projects SET status = ?, updated_at = ? WHERE id = ?", (status, now(), project_id))


def delete_project(project_id: str) -> bool:
    with _write_lock, connection() as conn:
        project_exists = conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not project_exists:
            return False
        conn.execute("DELETE FROM jobs WHERE project_id = ?", (project_id,))
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    return True


def create_jobs(project_id: str, workflow: list[str]) -> list[dict]:
    jobs = []
    with _write_lock, connection() as conn:
        timestamp = now()
        for index, step in enumerate(workflow):
            job_id = uuid.uuid4().hex[:12]
            conn.execute(
                "INSERT INTO jobs (id, project_id, step, state, progress, message, created_at, updated_at) "
                "VALUES (?, ?, ?, 'pending', 0, '', ?, ?)",
                (job_id, project_id, step, timestamp, timestamp),
            )
            jobs.append({
                "id": job_id,
                "project_id": project_id,
                "step": step,
                "state": "pending",
                "progress": 0,
                "message": "",
                "created_at": timestamp,
                "updated_at": timestamp,
            })
    return jobs


def sync_workflow(project_id: str, workflow: list[str]) -> list[dict]:
    """Rebuild a project's job list to match ``workflow`` while keeping finished steps.

    Used when a template's pipeline changes: steps that still exist keep their
    state (so a finished video is not invalidated), removed steps are dropped and
    newly introduced steps are queued as pending.
    """
    with _write_lock, connection() as conn:
        # 快照必须在写锁内：否则并发的 update_job 会被下面的删/插覆盖回旧状态。
        existing = {job["step"]: job for job in list_jobs(project_id)}
        timestamp = now()
        conn.execute("DELETE FROM jobs WHERE project_id = ?", (project_id,))
        conn.execute(
            "UPDATE projects SET workflow = ?, updated_at = ? WHERE id = ?",
            (json.dumps(workflow, ensure_ascii=False), timestamp, project_id),
        )
        for step in workflow:
            previous = existing.get(step)
            if previous:
                conn.execute(
                    "INSERT INTO jobs (id, project_id, step, state, progress, message, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        previous["id"], project_id, step, previous["state"],
                        previous["progress"], previous["message"],
                        previous["created_at"], previous["updated_at"],
                    ),
                )
            else:
                conn.execute(
                    "INSERT INTO jobs (id, project_id, step, state, progress, message, created_at, updated_at) "
                    "VALUES (?, ?, ?, 'pending', 0, '', ?, ?)",
                    (uuid.uuid4().hex[:12], project_id, step, timestamp, timestamp),
                )
    return list_jobs(project_id)


def list_jobs(project_id: str | None = None) -> list[dict]:
    with connection() as conn:
        if project_id:
            rows = conn.execute("SELECT * FROM jobs WHERE project_id = ? ORDER BY rowid", (project_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM jobs ORDER BY rowid").fetchall()
    return [dict(row) for row in rows]


def get_job(job_id: str) -> dict | None:
    with connection() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def update_job(job_id: str, **fields) -> dict | None:
    allowed = {"state", "progress", "message"}
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return get_job(job_id)
    updates["updated_at"] = now()
    with _write_lock, connection() as conn:
        set_clause = ", ".join(f"{key} = ?" for key in updates)
        conn.execute(f"UPDATE jobs SET {set_clause} WHERE id = ?", (*updates.values(), job_id))
    return get_job(job_id)


def get_setting(key: str, default=None):
    with connection() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value) -> None:
    with _write_lock, connection() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), now()),
        )


def purge_orphan_jobs() -> int:
    """Delete jobs whose project row is gone (test residue or partial deletes)."""
    removed = 0
    with _write_lock, connection() as conn:
        project_ids = {row["id"] for row in conn.execute("SELECT id FROM projects")}
        for row in conn.execute("SELECT DISTINCT project_id FROM jobs").fetchall():
            pid = row["project_id"]
            if pid in project_ids:
                continue
            conn.execute("DELETE FROM jobs WHERE project_id = ?", (pid,))
            removed += 1
    return removed


def backup_db(keep: int = 7) -> Path | None:
    """Snapshot the SQLite DB into data/backups, keeping the most recent `keep` files."""
    if not DB_PATH.is_file():
        return None
    backups = DATA_DIR / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = backups / f"studio-{stamp}.db"
    counter = 1
    while target.exists():  # 同一秒内多次备份也各自成文件
        target = backups / f"studio-{stamp}-{counter}.db"
        counter += 1
    # 用 SQLite 的备份 API 而不是 copyfile：后者在并发写入时可能拷到撕裂的页。
    with _write_lock:
        source = sqlite3.connect(DB_PATH, timeout=10)
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
        except Exception:
            destination.close()
            source.close()
            target.unlink(missing_ok=True)
            raise
        destination.close()
        source.close()

    def _backup_order(path: Path):
        stem = path.stem  # studio-20261126-071825[-2]
        tail = stem.rsplit("-", 1)[-1]
        seq = int(tail) if tail.isdigit() and len(tail) <= 2 else 0
        return (path.stat().st_mtime, seq)

    old = sorted(backups.glob("studio-*.db"), key=_backup_order)
    for path in old[:-keep]:
        path.unlink(missing_ok=True)
    return target


init_db()
