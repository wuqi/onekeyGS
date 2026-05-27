import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Optional

_DB_PATH: str = ""


def init_db(db_path: str) -> None:
    global _DB_PATH
    _DB_PATH = db_path
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            stage TEXT,
            progress REAL DEFAULT 0.0,
            progress_detail TEXT,
            input_type TEXT,
            input_filename TEXT,
            error_message TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT,
            cleanup_done INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_task(name: str, input_type: str, input_filename: str) -> dict:
    task_id = str(uuid.uuid4())
    now = _now()
    conn = _conn()
    conn.execute(
        "INSERT INTO tasks (id, name, status, input_type, input_filename, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        (task_id, name, "uploading", input_type, input_filename, now, now),
    )
    conn.commit()
    conn.close()
    return get_task(task_id)


def get_task(task_id: str) -> Optional[dict]:
    conn = _conn()
    row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_tasks(status: Optional[str] = None) -> list[dict]:
    conn = _conn()
    if status:
        rows = conn.execute(
            "SELECT * FROM tasks WHERE status=? ORDER BY created_at DESC", (status,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_task(task_id: str, **kwargs) -> Optional[dict]:
    kwargs["updated_at"] = _now()
    if kwargs.get("status") == "completed":
        kwargs["completed_at"] = _now()
    sets = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [task_id]
    conn = _conn()
    conn.execute(f"UPDATE tasks SET {sets} WHERE id=?", vals)
    conn.commit()
    conn.close()
    return get_task(task_id)


def delete_task(task_id: str) -> bool:
    conn = _conn()
    cur = conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
    conn.commit()
    deleted = cur.rowcount > 0
    conn.close()
    return deleted


def pick_queued_task() -> Optional[dict]:
    conn = _conn()
    row = conn.execute(
        "SELECT * FROM tasks WHERE status='queued' ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE tasks SET status='running', updated_at=? WHERE id=?",
            (_now(), row["id"]),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM tasks WHERE id=?", (row["id"],)).fetchone()
    conn.close()
    return dict(row) if row else None
