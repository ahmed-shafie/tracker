"""SQLite persistence for roadmap execution state."""

from __future__ import annotations

import datetime as dt
import pathlib
import sqlite3
import threading
from collections.abc import Iterable
from typing import Any

from .plan import Plan, load_plan

DEFAULT_DB_PATH = pathlib.Path.home() / ".roadmap_tracker" / "tracker.db"

STATUSES = ("Not Started", "In Progress", "Done", "Blocked", "Skipped")
PRIORITIES = ("High", "Medium", "Low")
OPEN_STATUSES = ("Not Started", "In Progress", "Blocked")

APPLICATION_FIELDS = (
    "role",
    "country",
    "link",
    "applied_date",
    "status",
    "recruiter_screen",
    "technical",
    "final",
    "offer",
    "notes",
    "next_action",
)
ASSESSMENT_FIELDS = ("day", "time_limit", "score", "weakness", "fix_action", "retake_date", "done")
MY_TASK_FIELDS = (
    "title",
    "detail",
    "track",
    "target_date",
    "remind_days_before",
    "priority",
    "status",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    week INTEGER NOT NULL,
    track TEXT NOT NULL,
    title TEXT NOT NULL,
    definition_of_done TEXT NOT NULL,
    target_hours REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'Not Started',
    progress INTEGER NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '',
    updated_at TEXT,
    PRIMARY KEY (week, track)
);

CREATE TABLE IF NOT EXISTS time_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    track TEXT NOT NULL,
    hours REAL NOT NULL,
    note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    role TEXT DEFAULT '',
    country TEXT DEFAULT '',
    link TEXT DEFAULT '',
    applied_date TEXT,
    status TEXT DEFAULT 'Prospect',
    recruiter_screen INTEGER DEFAULT 0,
    technical INTEGER DEFAULT 0,
    final INTEGER DEFAULT 0,
    offer INTEGER DEFAULT 0,
    notes TEXT DEFAULT '',
    next_action TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT,
    kind TEXT DEFAULT '',
    topic TEXT DEFAULT '',
    time_limit TEXT DEFAULT '',
    score REAL,
    weakness TEXT DEFAULT '',
    fix_action TEXT DEFAULT '',
    retake_date TEXT,
    done INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS skills (
    skill TEXT PRIMARY KEY,
    target_level TEXT DEFAULT '',
    status TEXT DEFAULT 'Planned',
    proof_required TEXT DEFAULT '',
    priority TEXT DEFAULT '',
    proof_link TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS my_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    detail TEXT DEFAULT '',
    track TEXT DEFAULT '',
    target_date TEXT,
    remind_days_before INTEGER NOT NULL DEFAULT 2,
    priority TEXT NOT NULL DEFAULT 'Medium',
    status TEXT NOT NULL DEFAULT 'Not Started',
    created_at TEXT,
    done_at TEXT
);

CREATE TABLE IF NOT EXISTS german_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    activity TEXT DEFAULT '',
    note TEXT DEFAULT ''
);
"""


class Tracker:
    """Thin data-access layer over the tracker database."""

    def __init__(self, db_path: pathlib.Path | str | None = None, plan: Plan | None = None):
        self.db_path = pathlib.Path(db_path) if db_path else DEFAULT_DB_PATH
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.plan = plan or load_plan()
        self._local = threading.local()
        self.seed()

    @property
    def conn(self) -> sqlite3.Connection:
        """Connection owned by the calling thread.

        SQLite connections cannot be shared across threads, and a long-lived tracker is reused from
        several of them (Streamlit runs every rerun on a fresh script thread), so each thread lazily
        opens and keeps its own connection to the same database file.
        """
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(str(self.db_path))
            conn.row_factory = sqlite3.Row
            conn.executescript(SCHEMA)
            conn.commit()
            self._local.conn = conn
        return conn

    # -- setup ---------------------------------------------------------
    def seed(self) -> None:
        """Insert plan-derived rows that do not exist yet (never overwrites state)."""
        for task in self.plan.planned_tasks():
            self.conn.execute(
                """INSERT INTO tasks (week, track, title, definition_of_done, target_hours)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(week, track) DO UPDATE SET
                       title = excluded.title,
                       definition_of_done = excluded.definition_of_done,
                       target_hours = excluded.target_hours""",
                (task.week, task.track, task.title, task.definition_of_done, task.target_hours),
            )
        for skill in self.plan.skills:
            self.conn.execute(
                """INSERT INTO skills (skill, target_level, status, proof_required, priority)
                   VALUES (?, ?, ?, ?, ?) ON CONFLICT(skill) DO NOTHING""",
                (skill.skill, skill.target_level, skill.status, skill.proof_required, skill.priority),
            )
        existing = {row["company"] for row in self.conn.execute("SELECT company FROM applications")}
        for app in self.plan.applications:
            if app["company"] in existing:
                continue
            self.conn.execute(
                """INSERT INTO applications (company, role, country, notes, next_action)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    app["company"],
                    app.get("role") or "",
                    app.get("country") or "",
                    app.get("notes") or "",
                    app.get("next_action") or "",
                ),
            )
        self.conn.commit()

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    def __enter__(self) -> Tracker:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- tasks ---------------------------------------------------------
    def tasks(self, week: int | None = None, track: str | None = None) -> list[sqlite3.Row]:
        sql = "SELECT * FROM tasks"
        clauses, params = [], []
        if week is not None:
            clauses.append("week = ?")
            params.append(week)
        if track:
            clauses.append("track = ?")
            params.append(track)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY week, track"
        return list(self.conn.execute(sql, params))

    def update_task(
        self,
        week: int,
        track: str,
        status: str | None = None,
        progress: int | None = None,
        notes: str | None = None,
    ) -> sqlite3.Row:
        if status is not None and status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}, got {status!r}")
        if progress is not None and not 0 <= progress <= 100:
            raise ValueError("progress must be between 0 and 100")
        if status == "Done" and progress is None:
            progress = 100
        if progress is not None and status is None:
            status = "Done" if progress >= 100 else ("In Progress" if progress > 0 else "Not Started")

        sets, params = [], []
        for column, value in (("status", status), ("progress", progress), ("notes", notes)):
            if value is not None:
                sets.append(f"{column} = ?")
                params.append(value)
        if not sets:
            raise ValueError("nothing to update")
        sets.append("updated_at = ?")
        params.extend([dt.datetime.now().isoformat(timespec="seconds"), week, track])
        cur = self.conn.execute(f"UPDATE tasks SET {', '.join(sets)} WHERE week = ? AND track = ?", params)
        if cur.rowcount == 0:
            raise KeyError(f"no task for week {week} track {track!r}")
        self.conn.commit()
        rows = self.tasks(week=week, track=track)
        return rows[0]

    # -- time log ------------------------------------------------------
    def log_time(self, track: str, hours: float, day: dt.date | None = None, note: str = "") -> None:
        self.conn.execute(
            "INSERT INTO time_log (day, track, hours, note) VALUES (?, ?, ?, ?)",
            ((day or dt.date.today()).isoformat(), track, hours, note),
        )
        self.conn.commit()

    def hours_by_track(self, start: dt.date | None = None, end: dt.date | None = None) -> dict[str, float]:
        sql = "SELECT track, SUM(hours) AS hours FROM time_log"
        clauses, params = [], []
        if start:
            clauses.append("day >= ?")
            params.append(start.isoformat())
        if end:
            clauses.append("day <= ?")
            params.append(end.isoformat())
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " GROUP BY track"
        return {row["track"]: float(row["hours"]) for row in self.conn.execute(sql, params)}

    # -- applications --------------------------------------------------
    def add_application(self, company: str, **fields: Any) -> int:
        _check_fields(fields, APPLICATION_FIELDS, "application")
        columns = ["company", *fields]
        values = [company, *[_normalise(v) for v in fields.values()]]
        placeholders = ", ".join("?" for _ in columns)
        cur = self.conn.execute(
            f"INSERT INTO applications ({', '.join(columns)}) VALUES ({placeholders})", values
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def log_application(self, company: str, **fields: Any) -> int:
        """Mark a company as applied to, reusing a prospect row for that company if there is one."""
        row = self.conn.execute(
            "SELECT id FROM applications WHERE company = ? AND applied_date IS NULL ORDER BY id LIMIT 1",
            (company,),
        ).fetchone()
        if row is None:
            return self.add_application(company, **fields)
        self.update_application(int(row["id"]), **{k: v for k, v in fields.items() if v not in ("", None)})
        return int(row["id"])

    def update_application(self, app_id: int, **fields: Any) -> None:
        if not fields:
            raise ValueError("nothing to update")
        _check_fields(fields, APPLICATION_FIELDS, "application")
        sets = ", ".join(f"{k} = ?" for k in fields)
        params = [_normalise(v) for v in fields.values()] + [app_id]
        cur = self.conn.execute(f"UPDATE applications SET {sets} WHERE id = ?", params)
        if cur.rowcount == 0:
            raise KeyError(f"no application with id {app_id}")
        self.conn.commit()

    def applications(self) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM applications ORDER BY id"))

    def applications_between(self, start: dt.date, end: dt.date) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                "SELECT * FROM applications WHERE applied_date BETWEEN ? AND ? ORDER BY applied_date",
                (start.isoformat(), end.isoformat()),
            )
        )

    # -- assessments ---------------------------------------------------
    def add_assessment(self, kind: str, topic: str, **fields: Any) -> int:
        _check_fields(fields, ASSESSMENT_FIELDS, "assessment")
        columns = ["kind", "topic", *fields]
        values = [kind, topic, *[_normalise(v) for v in fields.values()]]
        placeholders = ", ".join("?" for _ in columns)
        cur = self.conn.execute(
            f"INSERT INTO assessments ({', '.join(columns)}) VALUES ({placeholders})", values
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def assessments(self) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM assessments ORDER BY COALESCE(day, ''), id"))

    # -- skills --------------------------------------------------------
    def skills(self) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM skills ORDER BY skill"))

    def update_skill(self, skill: str, status: str | None = None, proof_link: str | None = None) -> None:
        sets, params = [], []
        for column, value in (("status", status), ("proof_link", proof_link)):
            if value is not None:
                sets.append(f"{column} = ?")
                params.append(value)
        if not sets:
            raise ValueError("nothing to update")
        params.append(skill)
        cur = self.conn.execute(f"UPDATE skills SET {', '.join(sets)} WHERE skill = ?", params)
        if cur.rowcount == 0:
            raise KeyError(f"unknown skill {skill!r}")
        self.conn.commit()

    # -- my tasks (self-declared, with a target date) -------------------
    def add_my_task(
        self,
        title: str,
        target_date: dt.date | str | None = None,
        priority: str = "Medium",
        detail: str = "",
        track: str = "",
        remind_days_before: int = 2,
    ) -> int:
        if not title.strip():
            raise ValueError("title is required")
        if priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {PRIORITIES}, got {priority!r}")
        cur = self.conn.execute(
            """INSERT INTO my_tasks
                   (title, detail, track, target_date, remind_days_before, priority, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                title.strip(),
                detail,
                track,
                _normalise(target_date),
                int(remind_days_before),
                priority,
                dt.datetime.now().isoformat(timespec="seconds"),
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def my_tasks(self, include_done: bool = True) -> list[sqlite3.Row]:
        sql = "SELECT * FROM my_tasks"
        if not include_done:
            sql += f" WHERE status IN ({', '.join('?' for _ in OPEN_STATUSES)})"
        sql += """
            ORDER BY status IN ('Done', 'Skipped'),
                     target_date IS NULL,
                     target_date,
                     CASE priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END,
                     id"""
        return list(self.conn.execute(sql, () if include_done else OPEN_STATUSES))

    def my_task(self, task_id: int) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM my_tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(f"no personal task with id {task_id}")
        return row

    def update_my_task(self, task_id: int, **fields: Any) -> sqlite3.Row:
        fields = {k: v for k, v in fields.items() if v is not None}
        if not fields:
            raise ValueError("nothing to update")
        _check_fields(fields, MY_TASK_FIELDS, "personal task")
        status = fields.get("status")
        if status is not None and status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}, got {status!r}")
        priority = fields.get("priority")
        if priority is not None and priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {PRIORITIES}, got {priority!r}")
        if status is not None:
            # closing a task stamps it, reopening one clears the stamp
            fields["done_at"] = dt.datetime.now().isoformat(timespec="seconds") if status == "Done" else ""
        sets = ", ".join(f"{k} = ?" for k in fields)
        params = [_normalise(v) for v in fields.values()] + [task_id]
        cur = self.conn.execute(f"UPDATE my_tasks SET {sets} WHERE id = ?", params)
        if cur.rowcount == 0:
            raise KeyError(f"no personal task with id {task_id}")
        self.conn.commit()
        return self.my_task(task_id)

    def complete_my_task(self, task_id: int) -> sqlite3.Row:
        return self.update_my_task(task_id, status="Done")

    def delete_my_task(self, task_id: int) -> None:
        cur = self.conn.execute("DELETE FROM my_tasks WHERE id = ?", (task_id,))
        if cur.rowcount == 0:
            raise KeyError(f"no personal task with id {task_id}")
        self.conn.commit()

    # -- german --------------------------------------------------------
    def log_german(
        self, minutes: int, activity: str = "", day: dt.date | None = None, note: str = ""
    ) -> None:
        self.conn.execute(
            "INSERT INTO german_log (day, minutes, activity, note) VALUES (?, ?, ?, ?)",
            ((day or dt.date.today()).isoformat(), minutes, activity, note),
        )
        self.conn.commit()

    def german_minutes(self, start: dt.date, end: dt.date) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(minutes), 0) AS minutes FROM german_log WHERE day BETWEEN ? AND ?",
            (start.isoformat(), end.isoformat()),
        ).fetchone()
        return int(row["minutes"])

    def german_days(self, start: dt.date, end: dt.date) -> int:
        row = self.conn.execute(
            "SELECT COUNT(DISTINCT day) AS days FROM german_log WHERE day BETWEEN ? AND ?",
            (start.isoformat(), end.isoformat()),
        ).fetchone()
        return int(row["days"])


def _check_fields(fields: dict[str, Any], allowed: tuple[str, ...], label: str) -> None:
    unknown = set(fields) - set(allowed)
    if unknown:
        raise ValueError(f"unknown {label} fields: {sorted(unknown)}")


def _normalise(value: Any) -> Any:
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, bool):
        return int(value)
    return value


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(row) for row in rows]
