from __future__ import annotations

import csv
import html
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple


APPLICATION_COLUMNS = {
    "location": "TEXT NOT NULL DEFAULT ''",
    "description": "TEXT NOT NULL DEFAULT ''",
    "matched_keywords": "TEXT NOT NULL DEFAULT ''",
    "search_keywords": "TEXT NOT NULL DEFAULT ''",
    "run_id": "INTEGER",
    "updated_at": "TEXT NOT NULL DEFAULT ''",
}


class ApplicationTracker:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(str(self.path), timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS applications (
                    job_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    url TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS application_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER,
                    job_id TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    company TEXT NOT NULL DEFAULT '',
                    location TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    score INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT '',
                    matched_keywords TEXT NOT NULL DEFAULT '',
                    search_keywords TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            connection.execute("CREATE INDEX IF NOT EXISTS application_events_run_idx ON application_events(run_id)")
            connection.execute("CREATE INDEX IF NOT EXISTS application_events_job_idx ON application_events(job_id)")
            existing = {row[1] for row in connection.execute("PRAGMA table_info(applications)").fetchall()}
            for column, definition in APPLICATION_COLUMNS.items():
                if column not in existing:
                    connection.execute("ALTER TABLE applications ADD COLUMN {} {}".format(column, definition))
            connection.execute(
                """CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_name TEXT NOT NULL DEFAULT 'Default profile',
                    mode TEXT NOT NULL DEFAULT 'review',
                    status TEXT NOT NULL DEFAULT 'queued',
                    message TEXT NOT NULL DEFAULT '',
                    processed_count INTEGER NOT NULL DEFAULT 0,
                    matched_count INTEGER NOT NULL DEFAULT 0,
                    submitted_count INTEGER NOT NULL DEFAULT 0,
                    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    finished_at TEXT
                )"""
            )
            event_count = connection.execute("SELECT COUNT(*) FROM application_events").fetchone()[0]
            if event_count == 0:
                connection.execute(
                    """INSERT INTO application_events(
                           run_id,job_id,title,company,location,url,score,status,matched_keywords,search_keywords,note,description,created_at
                       )
                       SELECT run_id,job_id,title,company,location,url,score,status,matched_keywords,search_keywords,note,description,
                              COALESCE(NULLIF(updated_at,''), created_at)
                       FROM applications"""
                )

    def seen(self, job_id: str) -> bool:
        return self.status(job_id) is not None

    def status(self, job_id: str) -> Optional[str]:
        with self._connect() as connection:
            row = connection.execute("SELECT status FROM applications WHERE job_id = ?", (job_id,)).fetchone()
        return row[0] if row else None

    def start_run(self, profile_name: str = "Default profile", mode: str = "review") -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO runs(profile_name, mode, status, message) VALUES (?, ?, 'queued', 'Waiting to start')",
                (profile_name, mode),
            )
            return int(cursor.lastrowid)

    def update_run(self, run_id: int, status: Optional[str] = None, message: Optional[str] = None) -> None:
        updates, values = [], []
        if status is not None:
            updates.append("status = ?")
            values.append(status)
        if message is not None:
            updates.append("message = ?")
            values.append(message)
        if not updates:
            return
        values.append(run_id)
        with self._connect() as connection:
            connection.execute("UPDATE runs SET {} WHERE id = ?".format(", ".join(updates)), values)

    def fail_interrupted_runs(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE runs SET status='failed', message='Automation interrupted by API restart',
                   finished_at=CURRENT_TIMESTAMP
                   WHERE status IN ('queued','running','login_required')"""
            )

    def finish_run(self, run_id: int, status: str = "completed", message: str = "", match_threshold: int = 50) -> None:
        with self._connect() as connection:
            counts = connection.execute(
                """SELECT COUNT(*) processed,
                    SUM(CASE WHEN score >= ? THEN 1 ELSE 0 END) matched,
                    SUM(CASE WHEN status = 'submitted' THEN 1 ELSE 0 END) submitted
                   FROM application_events WHERE run_id = ?""",
                (match_threshold, run_id),
            ).fetchone()
            processed, matched, submitted = counts[0] or 0, counts[1] or 0, counts[2] or 0
            if not message:
                message = "Completed: {} processed, {} matched, {} submitted".format(processed, matched, submitted)
            connection.execute(
                """UPDATE runs SET status=?, message=?, processed_count=?, matched_count=?, submitted_count=?,
                   finished_at=CURRENT_TIMESTAMP WHERE id=?""",
                (status, message, processed, matched, submitted, run_id),
            )

    def get_run(self, run_id: int) -> Optional[Dict]:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return dict(row) if row else None

    def list_runs(self, limit: int = 100) -> List[Dict]:
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def recorded_in_run(self, run_id: Optional[int], job_id: str) -> bool:
        if run_id is None:
            return False
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM application_events WHERE run_id = ? AND job_id = ? LIMIT 1",
                (run_id, job_id),
            ).fetchone()
        return row is not None

    def record(
        self,
        job_id: str,
        title: str,
        company: str,
        url: str,
        score: int,
        status: str,
        note: str = "",
        location: str = "",
        description: str = "",
        matched_keywords: str = "",
        search_keywords: str = "",
        run_id: Optional[int] = None,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO application_events(
                       run_id,job_id,title,company,location,url,score,status,matched_keywords,search_keywords,note,description
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, job_id, title, company, location, url, score, status, matched_keywords, search_keywords, note, description[:4000]),
            )
            connection.execute(
                """INSERT INTO applications(
                       job_id,title,company,url,score,status,note,location,description,matched_keywords,search_keywords,run_id,updated_at
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
                   ON CONFLICT(job_id) DO UPDATE SET
                       title=excluded.title, company=excluded.company, url=excluded.url, score=excluded.score,
                       status=excluded.status, note=excluded.note, location=excluded.location,
                       description=excluded.description, matched_keywords=excluded.matched_keywords,
                       search_keywords=excluded.search_keywords, run_id=excluded.run_id, updated_at=CURRENT_TIMESTAMP""",
                (job_id, title, company, url, score, status, note, location, description[:4000], matched_keywords, search_keywords, run_id),
            )
            if run_id is not None:
                connection.execute(
                    """UPDATE runs SET
                           processed_count=(SELECT COUNT(*) FROM application_events WHERE run_id=?),
                           matched_count=(SELECT COUNT(*) FROM application_events WHERE run_id=? AND score>0 AND status<>'skipped'),
                           submitted_count=(SELECT COUNT(*) FROM application_events WHERE run_id=? AND status='submitted')
                       WHERE id=?""",
                    (run_id, run_id, run_id, run_id),
                )

    def list_applications(self, q: str = "", status: str = "", min_score: int = 0, run_id: Optional[int] = None) -> List[Dict]:
        clauses, values = ["score >= ?"], [min_score]
        if q:
            clauses.append("(title LIKE ? OR company LIKE ? OR location LIKE ? OR search_keywords LIKE ?)")
            pattern = "%{}%".format(q)
            values.extend([pattern] * 4)
        if status:
            clauses.append("status = ?")
            values.append(status)
        if run_id is not None:
            clauses.append("run_id = ?")
            values.append(run_id)
        query = "SELECT * FROM applications WHERE {} ORDER BY COALESCE(NULLIF(updated_at,''), created_at) DESC".format(" AND ".join(clauses))
        with self._connect() as connection:
            rows = connection.execute(query, values).fetchall()
        return [dict(row) for row in rows]

    def list_events(self, q: str = "", status: str = "", min_score: int = 0, run_id: Optional[int] = None) -> List[Dict]:
        clauses, values = ["score >= ?"], [min_score]
        if q:
            clauses.append("(title LIKE ? OR company LIKE ? OR location LIKE ? OR search_keywords LIKE ?)")
            pattern = "%{}%".format(q)
            values.extend([pattern] * 4)
        if status:
            clauses.append("status = ?")
            values.append(status)
        if run_id is not None:
            clauses.append("run_id = ?")
            values.append(run_id)
        query = "SELECT * FROM application_events WHERE {} ORDER BY id DESC".format(" AND ".join(clauses))
        with self._connect() as connection:
            rows = connection.execute(query, values).fetchall()
        return [dict(row) for row in rows]

    def rows(self) -> list:
        return [tuple(row.values()) for row in self.list_applications()]

    def dashboard(self, resume_ready: bool = False) -> Dict:
        with self._connect() as connection:
            jobs = connection.execute(
                """SELECT COUNT(*) total_jobs,
                    COALESCE(ROUND(AVG(score)),0) avg_match_score,
                    SUM(CASE WHEN status='submitted' THEN 1 ELSE 0 END) submitted,
                    SUM(CASE WHEN status='ready_for_review' THEN 1 ELSE 0 END) ready
                   FROM applications"""
            ).fetchone()
            runs = connection.execute(
                "SELECT COUNT(*) total_runs, SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) completed FROM runs"
            ).fetchone()
        total_jobs = jobs[0] or 0
        submitted = jobs[2] or 0
        return {
            "total_runs": runs[0] or 0,
            "completed_runs": runs[1] or 0,
            "total_jobs": total_jobs,
            "avg_match_score": jobs[1] or 0,
            "submitted": submitted,
            "ready_for_review": jobs[3] or 0,
            "submission_rate": round((submitted / total_jobs) * 100) if total_jobs else 0,
            "resume_ready": resume_ready,
        }

    def export_reports(self, report_dir: Path) -> Tuple[Path, Path]:
        report_dir.mkdir(parents=True, exist_ok=True)
        columns = ("job_id", "title", "company", "location", "url", "score", "status", "matched_keywords", "search_keywords", "run_id", "note", "created_at", "updated_at")
        rows = self.list_applications()
        csv_path = report_dir / "latest-report.csv"
        html_path = report_dir / "latest-report.html"
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows([[row.get(column, "") for column in columns] for row in rows])
        counts: Dict[str, int] = {}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        summary = " | ".join("{}: {}".format(key, counts[key]) for key in sorted(counts)) or "No jobs processed"
        body_rows = []
        for row in rows:
            cells = "".join("<td>{}</td>".format(html.escape(str(row.get(column, "")))) for column in columns)
            body_rows.append("<tr>{}</tr>".format(cells))
        html_path.write_text(
            """<!doctype html><html><head><meta charset=\"utf-8\"><title>ApplyPilot Report</title>
<style>body{{font:14px Arial;margin:32px;color:#17202a}}table{{border-collapse:collapse;width:100%}}
th,td{{border-bottom:1px solid #d5d8dc;padding:8px;text-align:left;vertical-align:top}}th{{background:#0a66c2;color:white}}
tr:nth-child(even){{background:#f4f6f7}}.summary{{padding:12px;background:#eef5fb;margin-bottom:20px}}</style>
</head><body><h1>ApplyPilot Application Report</h1><div class=\"summary\">{}</div>
<table><thead><tr>{}</tr></thead><tbody>{}</tbody></table></body></html>""".format(
                html.escape(summary),
                "".join("<th>{}</th>".format(html.escape(column)) for column in columns),
                "".join(body_rows),
            ),
            encoding="utf-8",
        )
        return csv_path, html_path
