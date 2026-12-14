from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = Path(
    os.environ.get(
        "PLACEMENT_ASSISTANT_DB",
        str(WORKSPACE_ROOT / "data" / "placement_assistant.sqlite3"),
    )
)


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize_database() -> None:
    with connection() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                priority TEXT NOT NULL CHECK (priority IN ('P0', 'P1', 'P2', 'P3')),
                due_date TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'in_progress', 'done', 'blocked')),
                notes TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'app',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (title, priority, due_date)
            );
            CREATE TABLE IF NOT EXISTS auth_users (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                password_iterations INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS habits (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                target TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS problems (
                id INTEGER PRIMARY KEY,
                platform TEXT NOT NULL CHECK (platform IN ('LeetCode', 'GeeksforGeeks')),
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                pattern TEXT NOT NULL DEFAULT '',
                brute_notes TEXT NOT NULL DEFAULT '',
                brute_time TEXT NOT NULL DEFAULT '',
                brute_space TEXT NOT NULL DEFAULT '',
                better_notes TEXT NOT NULL DEFAULT '',
                better_time TEXT NOT NULL DEFAULT '',
                better_space TEXT NOT NULL DEFAULT '',
                optimal_notes TEXT NOT NULL DEFAULT '',
                optimal_time TEXT NOT NULL DEFAULT '',
                optimal_space TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS coding_snapshots (
                id INTEGER PRIMARY KEY,
                date TEXT NOT NULL,
                leetcode_total INTEGER,
                leetcode_easy INTEGER,
                leetcode_medium INTEGER,
                leetcode_hard INTEGER,
                leetcode_rating INTEGER,
                codeforces_rating INTEGER,
                codeforces_max_rating INTEGER,
                codeforces_contests INTEGER,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS daily_logs (
                date TEXT PRIMARY KEY,
                placement_task TEXT NOT NULL DEFAULT '',
                academic_task TEXT NOT NULL DEFAULT '',
                microstudy TEXT NOT NULL DEFAULT '',
                habit_checks TEXT NOT NULL DEFAULT '{}',
                problems_solved TEXT NOT NULL DEFAULT '',
                code_written TEXT NOT NULL DEFAULT '',
                completed_tasks TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                progress_summary TEXT NOT NULL DEFAULT '',
                tomorrow_focus TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS gaps (
                id INTEGER PRIMARY KEY,
                project TEXT NOT NULL,
                component TEXT NOT NULL,
                relevance TEXT NOT NULL DEFAULT '',
                recommendation TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'needs verification',
                task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL,
                UNIQUE (project, component)
            );
            CREATE TABLE IF NOT EXISTS agent_runs (
                id INTEGER PRIMARY KEY,
                agent TEXT NOT NULL,
                result TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def rows_as_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def list_tasks() -> list[dict[str, Any]]:
    with connection() as db:
        rows = db.execute(
            """
            SELECT * FROM tasks
            ORDER BY CASE priority
                WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 ELSE 3 END,
                CASE status WHEN 'pending' THEN 0 WHEN 'in_progress' THEN 1
                    WHEN 'blocked' THEN 2 ELSE 3 END,
                due_date, id
            """
        ).fetchall()
    return rows_as_dicts(rows)


def add_task(
    title: str,
    priority: str,
    due_date: str = "",
    notes: str = "",
    source: str = "app",
) -> dict[str, Any]:
    timestamp = now_iso()
    with connection() as db:
        cursor = db.execute(
            """
            INSERT INTO tasks (title, priority, due_date, notes, source, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (title, priority, due_date, notes, source, timestamp, timestamp),
        )
        task = db.execute("SELECT * FROM tasks WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(task)


def has_auth_user() -> bool:
    with connection() as db:
        return db.execute("SELECT 1 FROM auth_users WHERE id = 1").fetchone() is not None


def get_auth_user() -> dict[str, Any] | None:
    with connection() as db:
        row = db.execute("SELECT * FROM auth_users WHERE id = 1").fetchone()
    return dict(row) if row else None


def create_auth_user(
    username: str,
    password_salt: str,
    password_hash: str,
    password_iterations: int,
) -> bool:
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM auth_users WHERE id = 1").fetchone():
            return False
        db.execute(
            """
            INSERT INTO auth_users (
                id, username, password_salt, password_hash, password_iterations, created_at
            ) VALUES (1, ?, ?, ?, ?, ?)
            """,
            (username, password_salt, password_hash, password_iterations, now_iso()),
        )
    return True


def create_auth_session(token_hash: str, expires_at: str) -> None:
    timestamp = now_iso()
    with connection() as db:
        db.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (timestamp,))
        db.execute(
            "INSERT INTO auth_sessions (token_hash, created_at, expires_at) VALUES (?, ?, ?)",
            (token_hash, timestamp, expires_at),
        )


def get_auth_session(token_hash: str) -> bool:
    with connection() as db:
        row = db.execute(
            "SELECT 1 FROM auth_sessions WHERE token_hash = ? AND expires_at > ?",
            (token_hash, now_iso()),
        ).fetchone()
    return row is not None


def delete_auth_session(token_hash: str) -> None:
    with connection() as db:
        db.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (token_hash,))


def delete_all_auth_sessions() -> None:
    with connection() as db:
        db.execute("DELETE FROM auth_sessions")


def list_habits(active_only: bool = True) -> list[dict[str, Any]]:
    query = "SELECT * FROM habits"
    if active_only:
        query += " WHERE active = 1"
    query += " ORDER BY active DESC, name COLLATE NOCASE, id"
    with connection() as db:
        rows = db.execute(query).fetchall()
    return rows_as_dicts(rows)


def seed_habits(names: list[str]) -> None:
    timestamp = now_iso()
    with connection() as db:
        for name in names:
            db.execute(
                """
                INSERT OR IGNORE INTO habits (name, created_at, updated_at)
                VALUES (?, ?, ?)
                """,
                (name, timestamp, timestamp),
            )


def add_habit(name: str, target: str = "") -> dict[str, Any]:
    timestamp = now_iso()
    with connection() as db:
        cursor = db.execute(
            """
            INSERT INTO habits (name, target, active, created_at, updated_at)
            VALUES (?, ?, 1, ?, ?)
            """,
            (name, target, timestamp, timestamp),
        )
        row = db.execute("SELECT * FROM habits WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def update_habit(habit_id: int, name: str, target: str) -> dict[str, Any] | None:
    with connection() as db:
        db.execute(
            "UPDATE habits SET name = ?, target = ?, updated_at = ? WHERE id = ? AND active = 1",
            (name, target, now_iso(), habit_id),
        )
        row = db.execute("SELECT * FROM habits WHERE id = ?", (habit_id,)).fetchone()
    return dict(row) if row else None


def archive_habit(habit_id: int) -> dict[str, Any] | None:
    with connection() as db:
        db.execute(
            "UPDATE habits SET active = 0, updated_at = ? WHERE id = ?",
            (now_iso(), habit_id),
        )
        row = db.execute("SELECT * FROM habits WHERE id = ?", (habit_id,)).fetchone()
    return dict(row) if row else None


def restore_habit(habit_id: int) -> dict[str, Any] | None:
    with connection() as db:
        db.execute(
            "UPDATE habits SET active = 1, updated_at = ? WHERE id = ?",
            (now_iso(), habit_id),
        )
        row = db.execute("SELECT * FROM habits WHERE id = ?", (habit_id,)).fetchone()
    return dict(row) if row else None


def update_task(task_id: int, status: str) -> dict[str, Any] | None:
    with connection() as db:
        db.execute(
            "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
            (status, now_iso(), task_id),
        )
        task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(task) if task else None


def delete_task(task_id: int) -> None:
    with connection() as db:
        db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def list_problems() -> list[dict[str, Any]]:
    with connection() as db:
        rows = db.execute("SELECT * FROM problems ORDER BY created_at DESC, id DESC").fetchall()
    return rows_as_dicts(rows)


def add_problem(problem: dict[str, str]) -> dict[str, Any]:
    fields = (
        "platform", "title", "url", "pattern",
        "brute_notes", "brute_time", "brute_space",
        "better_notes", "better_time", "better_space",
        "optimal_notes", "optimal_time", "optimal_space",
    )
    values = [problem.get(field, "") for field in fields]
    with connection() as db:
        cursor = db.execute(
            f"""
            INSERT INTO problems ({', '.join(fields)}, created_at)
            VALUES ({', '.join('?' for _ in fields)}, ?)
            """,
            (*values, now_iso()),
        )
        row = db.execute("SELECT * FROM problems WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def add_coding_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "leetcode_total", "leetcode_easy", "leetcode_medium", "leetcode_hard",
        "leetcode_rating", "codeforces_rating", "codeforces_max_rating",
        "codeforces_contests",
    )
    with connection() as db:
        cursor = db.execute(
            f"""
            INSERT INTO coding_snapshots (date, {', '.join(fields)}, created_at)
            VALUES (?, {', '.join('?' for _ in fields)}, ?)
            """,
            (
                snapshot["date"],
                *(snapshot.get(field) for field in fields),
                now_iso(),
            ),
        )
        row = db.execute(
            "SELECT * FROM coding_snapshots WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    return dict(row)


def latest_coding_snapshot() -> dict[str, Any] | None:
    with connection() as db:
        row = db.execute(
            "SELECT * FROM coding_snapshots ORDER BY date DESC, id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def delete_coding_snapshot(snapshot_id: int) -> None:
    with connection() as db:
        db.execute("DELETE FROM coding_snapshots WHERE id = ?", (snapshot_id,))


def get_daily_log(date: str) -> dict[str, Any] | None:
    with connection() as db:
        row = db.execute("SELECT * FROM daily_logs WHERE date = ?", (date,)).fetchone()
    if not row:
        return None
    result = dict(row)
    result["habit_checks"] = json.loads(result["habit_checks"])
    return result


def save_daily_log(date: str, values: dict[str, Any]) -> dict[str, Any]:
    text_fields = (
        "placement_task", "academic_task", "microstudy", "problems_solved",
        "code_written", "completed_tasks", "notes", "progress_summary", "tomorrow_focus",
    )
    payload = {field: str(values.get(field, "")) for field in text_fields}
    checks = values.get("habit_checks", {})
    if not isinstance(checks, dict) or not all(isinstance(k, str) for k in checks):
        raise ValueError("Habit checks must be an object with habit names as keys.")
    timestamp = now_iso()
    with connection() as db:
        db.execute(
            """
            INSERT INTO daily_logs (
                date, placement_task, academic_task, microstudy, habit_checks,
                problems_solved, code_written, completed_tasks, notes,
                progress_summary, tomorrow_focus, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                placement_task = excluded.placement_task,
                academic_task = excluded.academic_task,
                microstudy = excluded.microstudy,
                habit_checks = excluded.habit_checks,
                problems_solved = excluded.problems_solved,
                code_written = excluded.code_written,
                completed_tasks = excluded.completed_tasks,
                notes = excluded.notes,
                progress_summary = excluded.progress_summary,
                tomorrow_focus = excluded.tomorrow_focus,
                updated_at = excluded.updated_at
            """,
            (
                date, payload["placement_task"], payload["academic_task"],
                payload["microstudy"], json.dumps(checks), payload["problems_solved"],
                payload["code_written"], payload["completed_tasks"], payload["notes"],
                payload["progress_summary"], payload["tomorrow_focus"], timestamp,
            ),
        )
    return get_daily_log(date) or {}


def list_gaps() -> list[dict[str, Any]]:
    with connection() as db:
        rows = db.execute("SELECT * FROM gaps ORDER BY project, component").fetchall()
    return rows_as_dicts(rows)


def save_gap(
    project: str,
    component: str,
    relevance: str,
    recommendation: str,
    status: str = "needs verification",
    task_id: int | None = None,
) -> bool:
    with connection() as db:
        cursor = db.execute(
            """
            INSERT INTO gaps (project, component, relevance, recommendation, status, task_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(project, component) DO UPDATE SET
                relevance = excluded.relevance,
                recommendation = excluded.recommendation,
                status = excluded.status,
                task_id = excluded.task_id
            """,
            (project, component, relevance, recommendation, status, task_id, now_iso()),
        )
    return cursor.rowcount == 1


def record_agent_run(agent: str, result: dict[str, Any]) -> None:
    with connection() as db:
        db.execute(
            "INSERT INTO agent_runs (agent, result, created_at) VALUES (?, ?, ?)",
            (agent, json.dumps(result), now_iso()),
        )
