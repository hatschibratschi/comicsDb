"""SQLite storage: issues, their stories, and the queue of issues still to fetch."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from comicdb.scraper import Issue

SCHEMA = """
CREATE TABLE IF NOT EXISTS issues (
    id           INTEGER PRIMARY KEY,
    code         TEXT NOT NULL UNIQUE,
    url          TEXT NOT NULL,
    series       TEXT NOT NULL,
    number       TEXT NOT NULL DEFAULT '',
    subtitle     TEXT NOT NULL DEFAULT '',
    publisher    TEXT NOT NULL DEFAULT '',
    date_raw     TEXT NOT NULL DEFAULT '',
    date         TEXT,
    cover_file   TEXT,
    cover_artist TEXT NOT NULL DEFAULT '',
    description  TEXT NOT NULL DEFAULT '',
    notes        TEXT NOT NULL DEFAULT '',
    added_at     TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stories (
    id        INTEGER PRIMARY KEY,
    issue_id  INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    position  INTEGER NOT NULL,
    serie     TEXT NOT NULL,
    title     TEXT NOT NULL,
    synopsis  TEXT NOT NULL DEFAULT '',
    pages     INTEGER,
    credits   TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS stories_issue ON stories(issue_id);
CREATE TABLE IF NOT EXISTS queue (
    id       INTEGER PRIMARY KEY,
    code     TEXT NOT NULL UNIQUE,
    status   TEXT NOT NULL DEFAULT 'pending',  -- pending | error
    error    TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL
);
"""

SORTS = {
    "series": "i.series COLLATE NOCASE, CAST(i.number AS INTEGER), i.number",
    "date": "i.date DESC NULLS LAST, i.series COLLATE NOCASE",
    "added": "i.added_at DESC, i.id DESC",
}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self.connect() as c:
            c.executescript(SCHEMA)

    def connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("PRAGMA journal_mode = WAL")
        return c

    # ---------- Issues ----------

    def save_issue(self, issue: Issue, cover_file: str | None) -> int:
        """Insert or replace an issue and its stories; keeps notes and added_at."""
        ts = now()
        with self.connect() as c:
            row = c.execute("SELECT id FROM issues WHERE code = ?", (issue.code,)).fetchone()
            fields = dict(
                url=issue.url, series=issue.series, number=issue.number, subtitle=issue.subtitle,
                publisher=issue.publisher, date_raw=issue.date_raw, date=issue.date,
                cover_file=cover_file, cover_artist=issue.cover_artist,
                description=issue.description, updated_at=ts,
            )
            if row:
                issue_id = row["id"]
                sets = ", ".join(f"{k} = :{k}" for k in fields)
                c.execute(f"UPDATE issues SET {sets} WHERE id = :id", {**fields, "id": issue_id})
                c.execute("DELETE FROM stories WHERE issue_id = ?", (issue_id,))
            else:
                fields.update(code=issue.code, added_at=ts)
                cols = ", ".join(fields)
                vals = ", ".join(f":{k}" for k in fields)
                issue_id = c.execute(f"INSERT INTO issues ({cols}) VALUES ({vals})", fields).lastrowid
            c.executemany(
                "INSERT INTO stories (issue_id, position, serie, title, synopsis, pages, credits)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (issue_id, i, s.serie, s.title, s.synopsis, s.pages, json.dumps(s.credits, ensure_ascii=False))
                    for i, s in enumerate(issue.stories)
                ],
            )
            c.execute("DELETE FROM queue WHERE code = ?", (issue.code,))
        return issue_id

    def issue(self, code: str) -> dict | None:
        with self.connect() as c:
            row = c.execute("SELECT * FROM issues WHERE code = ?", (code,)).fetchone()
            if not row:
                return None
            return self._with_stories(c, [row])[0]

    def issues(self, q: str = "", serie: str = "", sort: str = "series") -> list[dict]:
        where, args = [], []
        if serie:
            where.append("EXISTS (SELECT 1 FROM stories s WHERE s.issue_id = i.id AND s.serie = ?)")
            args.append(serie)
        for word in q.split():
            like = f"%{word}%"
            where.append(
                "(i.series LIKE ? OR i.subtitle LIKE ? OR i.publisher LIKE ? OR i.code LIKE ?"
                " OR i.notes LIKE ? OR EXISTS (SELECT 1 FROM stories s WHERE s.issue_id = i.id"
                " AND (s.title LIKE ? OR s.serie LIKE ? OR s.credits LIKE ? OR s.synopsis LIKE ?)))"
            )
            args += [like] * 9
        sql = "SELECT i.* FROM issues i"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY " + SORTS.get(sort, SORTS["series"])
        with self.connect() as c:
            return self._with_stories(c, c.execute(sql, args).fetchall())

    def _with_stories(self, c: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict]:
        issues = [dict(r) for r in rows]
        if not issues:
            return issues
        by_id = {i["id"]: i for i in issues}
        for i in issues:
            i["stories"] = []
        marks = ",".join("?" * len(by_id))
        for s in c.execute(
            f"SELECT * FROM stories WHERE issue_id IN ({marks}) ORDER BY position", list(by_id)
        ):
            story = dict(s)
            story["credits"] = json.loads(story["credits"])
            by_id[s["issue_id"]]["stories"].append(story)
        return issues

    def series_counts(self) -> list[tuple[str, int]]:
        """Each story serie (Diabolik, Tex, …) and in how many issues it appears."""
        with self.connect() as c:
            return [
                (r[0], r[1])
                for r in c.execute(
                    "SELECT serie, COUNT(DISTINCT issue_id) FROM stories GROUP BY serie"
                    " ORDER BY serie COLLATE NOCASE"
                )
            ]

    def count(self) -> int:
        with self.connect() as c:
            return c.execute("SELECT COUNT(*) FROM issues").fetchone()[0]

    def set_notes(self, code: str, notes: str) -> None:
        with self.connect() as c:
            c.execute("UPDATE issues SET notes = ? WHERE code = ?", (notes.strip(), code))

    def delete_issue(self, code: str) -> str | None:
        """Deletes the issue; returns its cover file so the caller can remove it."""
        with self.connect() as c:
            row = c.execute("SELECT cover_file FROM issues WHERE code = ?", (code,)).fetchone()
            c.execute("DELETE FROM issues WHERE code = ?", (code,))
        return row["cover_file"] if row else None

    def has_issue(self, code: str) -> bool:
        with self.connect() as c:
            return c.execute("SELECT 1 FROM issues WHERE code = ?", (code,)).fetchone() is not None

    # ---------- Queue ----------

    def enqueue(self, code: str) -> None:
        with self.connect() as c:
            c.execute(
                "INSERT INTO queue (code, added_at) VALUES (?, ?)"
                " ON CONFLICT(code) DO UPDATE SET status = 'pending', error = ''",
                (code, now()),
            )

    def next_pending(self) -> str | None:
        with self.connect() as c:
            row = c.execute(
                "SELECT code FROM queue WHERE status = 'pending' ORDER BY id LIMIT 1"
            ).fetchone()
        return row["code"] if row else None

    def queue_error(self, code: str, error: str) -> None:
        with self.connect() as c:
            c.execute("UPDATE queue SET status = 'error', error = ? WHERE code = ?", (error, code))

    def queue(self) -> list[dict]:
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM queue ORDER BY id")]

    def unqueue(self, code: str) -> None:
        with self.connect() as c:
            c.execute("DELETE FROM queue WHERE code = ?", (code,))
