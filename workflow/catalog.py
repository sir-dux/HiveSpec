"""SQLite catalog for workflow runs (plan Task 4). Stdlib only.

Persists each run, its stage transitions, artifacts, and evidence rows so
runs are queryable records rather than loose files.
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task TEXT NOT NULL,
    status TEXT NOT NULL,
    current_stage TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    kind TEXT NOT NULL,
    path TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    claim TEXT NOT NULL,
    source TEXT NOT NULL,
    example TEXT NOT NULL,
    status TEXT NOT NULL
);
"""


def _now():
    return datetime.now(timezone.utc).isoformat()


class Catalog:
    """Thin SQLite wrapper storing runs, artifacts, and evidence."""

    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    def start_run(self, task):
        cursor = self.conn.execute(
            "INSERT INTO runs (task, status, current_stage, created_at, updated_at)"
            " VALUES (?, 'running', 'task-input', ?, ?)",
            (task, _now(), _now()),
        )
        self.conn.commit()
        return cursor.lastrowid

    def set_stage(self, run_id, stage, status):
        self.conn.execute(
            "UPDATE runs SET current_stage = ?, status = ?, updated_at = ? WHERE id = ?",
            (stage, status, _now(), run_id),
        )
        self.conn.commit()

    def finish_run(self, run_id, status):
        self.conn.execute(
            "UPDATE runs SET status = ?, updated_at = ? WHERE id = ?",
            (status, _now(), run_id),
        )
        self.conn.commit()

    def add_artifact(self, run_id, kind, path):
        self.conn.execute(
            "INSERT INTO artifacts (run_id, kind, path) VALUES (?, ?, ?)",
            (run_id, kind, str(path)),
        )
        self.conn.commit()

    def add_evidence(self, run_id, claim, source, example, status):
        self.conn.execute(
            "INSERT INTO evidence (run_id, claim, source, example, status)"
            " VALUES (?, ?, ?, ?, ?)",
            (run_id, claim, source, example, status),
        )
        self.conn.commit()

    def get_run(self, run_id):
        row = self.conn.execute(
            "SELECT * FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["artifacts"] = [
            dict(item)
            for item in self.conn.execute(
                "SELECT kind, path FROM artifacts WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
        ]
        result["evidence"] = [
            dict(item)
            for item in self.conn.execute(
                "SELECT claim, source, example, status FROM evidence"
                " WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
        ]
        return result
