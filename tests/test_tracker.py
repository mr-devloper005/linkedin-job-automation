from pathlib import Path
import sqlite3

from linkedin_job_automation.tracker import ApplicationTracker


def test_tracks_and_updates_application(tmp_path: Path):
    tracker = ApplicationTracker(tmp_path / "applications.sqlite3")
    assert tracker.seen("123") is False
    tracker.record("123", "Engineer", "Acme", "https://example.test/123", 80, "ready_for_review")
    assert tracker.seen("123") is True
    assert tracker.status("123") == "ready_for_review"
    tracker.record("123", "Engineer", "Acme", "https://example.test/123", 80, "submitted")
    assert tracker.status("123") == "submitted"


def test_exports_csv_and_html_reports(tmp_path: Path):
    tracker = ApplicationTracker(tmp_path / "applications.sqlite3")
    tracker.record("456", "Python Engineer", "Acme", "https://example.test/456", 75, "skipped", "test")
    csv_path, html_path = tracker.export_reports(tmp_path / "reports")
    assert "Python Engineer" in csv_path.read_text(encoding="utf-8")
    assert "skipped: 1" in html_path.read_text(encoding="utf-8")


def test_counts_and_finishes_each_run(tmp_path: Path):
    tracker = ApplicationTracker(tmp_path / "applications.sqlite3")
    run_id = tracker.start_run("Designer profile", "review")
    tracker.record("789", "Product Designer", "Acme", "https://example.test/789", 75, "submitted", run_id=run_id)
    tracker.finish_run(run_id)
    run = tracker.get_run(run_id)
    assert run["status"] == "completed"
    assert run["processed_count"] == 1
    assert run["matched_count"] == 1
    assert run["submitted_count"] == 1
    assert tracker.list_events(run_id=run_id)[0]["job_id"] == "789"


def test_application_filters(tmp_path: Path):
    tracker = ApplicationTracker(tmp_path / "applications.sqlite3")
    tracker.record("1", "Sales Manager", "Northwind", "https://example.test/1", 75, "submitted", location="Delhi")
    tracker.record("2", "Accountant", "Contoso", "https://example.test/2", 30, "skipped", location="Mumbai")
    assert [item["job_id"] for item in tracker.list_applications(q="Sales", min_score=50)] == ["1"]
    assert [item["job_id"] for item in tracker.list_applications(status="skipped")] == ["2"]


def test_existing_history_is_backfilled_into_run_activity(tmp_path: Path):
    path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE applications (
            job_id TEXT PRIMARY KEY, title TEXT NOT NULL, company TEXT NOT NULL, url TEXT NOT NULL,
            score INTEGER NOT NULL, status TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    connection.execute("INSERT INTO applications(job_id,title,company,url,score,status) VALUES ('old-1','Engineer','Acme','https://example.test',60,'skipped')")
    connection.commit()
    connection.close()
    tracker = ApplicationTracker(path)
    assert tracker.list_events()[0]["job_id"] == "old-1"


def test_marks_active_runs_interrupted_after_api_restart(tmp_path: Path):
    tracker = ApplicationTracker(tmp_path / "applications.sqlite3")
    run_id = tracker.start_run()
    tracker.update_run(run_id, "running", "Opening browser")
    tracker.fail_interrupted_runs()
    run = tracker.get_run(run_id)
    assert run["status"] == "failed"
    assert "restart" in run["message"].casefold()
