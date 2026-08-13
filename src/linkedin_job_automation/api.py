from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .ai_answerer import ai_status
from .config import config_to_dict, load_config, save_config
from .linkedin import LinkedInBot
from .resume_parser import load_resume_profile, parse_resume, save_resume_profile
from .tracker import ApplicationTracker


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config.yml"
TRACKER = ApplicationTracker(ROOT / "data" / "applications.sqlite3")
TRACKER.fail_interrupted_runs()
RESUME_PROFILE_PATH = ROOT / "data" / "resume-profile.json"
RUN_LOCK = threading.Lock()
ACTIVE_THREAD: Optional[threading.Thread] = None

app = FastAPI(title="ApplyPilot Local API", version="1.0.0")


class RunRequest(BaseModel):
    auto_submit: bool = False


def current_config():
    if not CONFIG_PATH.exists():
        shutil.copyfile(ROOT / "config.example.yml", CONFIG_PATH)
    return load_config(CONFIG_PATH)


@app.get("/api/health")
def health():
    return {"ok": True, "service": "ApplyPilot"}


@app.get("/api/ai/status")
def openai_status():
    return ai_status(current_config())


@app.get("/api/settings")
def get_settings():
    return config_to_dict(current_config())


@app.put("/api/settings")
def put_settings(payload: dict):
    searches = payload.get("searches") or []
    if not searches or any(not str(item.get("keywords", "")).strip() for item in searches):
        raise HTTPException(400, "Every search needs a job title or keyword.")
    try:
        return config_to_dict(save_config(CONFIG_PATH, payload))
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/resume")
async def upload_resume(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".pdf", ".docx"):
        raise HTTPException(400, "Resume must be a PDF or DOCX file.")
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(400, "Resume must be smaller than 10 MB.")
    resume_dir = ROOT / "resume"
    resume_dir.mkdir(parents=True, exist_ok=True)
    destination = resume_dir / ("resume" + suffix)
    destination.write_bytes(content)
    profile = _analyze_and_apply_resume(destination)
    return {"ok": True, "filename": destination.name, "profile": profile}


def _analyze_and_apply_resume(destination: Path) -> dict:
    try:
        profile = parse_resume(destination)
    except Exception as exc:
        raise HTTPException(400, "Resume text could not be extracted: {}".format(exc)) from exc
    save_resume_profile(profile, RESUME_PROFILE_PATH)
    payload = config_to_dict(current_config())
    payload["applicant"].update(
        {
            "resume_path": str(destination.relative_to(ROOT)),
            "name": profile.name,
            "email": profile.email,
            "headline": profile.headline,
            "phone": profile.phone or payload["applicant"].get("phone", ""),
            "city": profile.location or payload["applicant"].get("city", ""),
            "years_of_experience": profile.years_of_experience or payload["applicant"].get("years_of_experience", ""),
            "current_company": profile.current_company or payload["applicant"].get("current_company", ""),
        }
    )
    payload["preferences"]["include_keywords"] = profile.skills[:30]
    current_search = (payload.get("searches") or [{}])[0]
    search_location = profile.location.split(",")[-1].strip() if profile.location else current_search.get("location", "")
    payload["searches"] = [
        {
            "keywords": role,
            "location": search_location,
            "date_posted": current_search.get("date_posted", "past_week"),
            "workplace_type": current_search.get("workplace_type", "any"),
            "experience_level": current_search.get("experience_level", "any"),
        }
        for role in profile.recommended_roles
    ]
    save_config(CONFIG_PATH, payload)
    return profile.public_dict()


@app.post("/api/resume/analyze")
def analyze_resume():
    config = current_config()
    if not config.applicant.resume_path.is_file():
        raise HTTPException(400, "Upload a resume first.")
    return _analyze_and_apply_resume(config.applicant.resume_path)


@app.get("/api/resume-profile")
def resume_profile():
    return {"profile": load_resume_profile(RESUME_PROFILE_PATH) or None}


@app.get("/api/dashboard")
def dashboard():
    return TRACKER.dashboard(current_config().applicant.resume_path.is_file())


@app.get("/api/applications")
def applications(
    q: str = "",
    status: str = "",
    min_score: int = Query(0, ge=0, le=100),
    run_id: Optional[int] = None,
):
    return TRACKER.list_applications(q=q, status=status, min_score=min_score, run_id=run_id)


@app.get("/api/runs")
def runs():
    return TRACKER.list_runs()


@app.get("/api/runs/{run_id}")
def run_detail(run_id: int):
    run = TRACKER.get_run(run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    return run


def execute_run(run_id: int, auto_submit: bool) -> None:
    global ACTIVE_THREAD

    def progress(status: str, message: str) -> None:
        TRACKER.update_run(run_id, status=status, message=message)

    try:
        TRACKER.update_run(run_id, "running", "Opening LinkedIn browser")
        bot = LinkedInBot(
            current_config(),
            TRACKER,
            submit=auto_submit,
            run_id=run_id,
            interactive=False,
            confirm_each=False,
            progress=progress,
        )
        bot.run()
        threshold = current_config().preferences.minimum_match_score
        TRACKER.finish_run(run_id, "completed", "", threshold)
    except Exception as exc:
        threshold = current_config().preferences.minimum_match_score
        TRACKER.finish_run(run_id, "failed", str(exc), threshold)
    finally:
        with RUN_LOCK:
            ACTIVE_THREAD = None


@app.post("/api/runs")
def start_run(request: RunRequest):
    global ACTIVE_THREAD
    config = current_config()
    if not config.applicant.resume_path.is_file():
        raise HTTPException(400, "Upload your resume before starting automation.")
    with RUN_LOCK:
        if ACTIVE_THREAD and ACTIVE_THREAD.is_alive():
            raise HTTPException(409, "Another automation run is already active.")
        mode = "auto_submit" if request.auto_submit else "review"
        run_id = TRACKER.start_run("Default profile", mode)
        ACTIVE_THREAD = threading.Thread(target=execute_run, args=(run_id, request.auto_submit), daemon=True)
        ACTIVE_THREAD.start()
    return TRACKER.get_run(run_id)


@app.get("/api/export.xlsx")
def export_xlsx(
    q: str = "",
    status: str = "",
    min_score: int = Query(0, ge=0, le=100),
):
    report_dir = ROOT / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    payload_path = ROOT / "data" / "export-input.json"
    output_path = report_dir / "applypilot-application-report.xlsx"
    payload_path.write_text(
        json.dumps(
            {
                "applications": TRACKER.list_applications(q=q, status=status, min_score=min_score),
                "events": TRACKER.list_events(q=q, status=status, min_score=min_score),
                "runs": TRACKER.list_runs(1000),
                "profile": load_resume_profile(RESUME_PROFILE_PATH),
                "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    node = os.environ.get("APPLYPILOT_NODE", "node")
    process_env = os.environ.copy()
    bundled_modules = Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime" / "dependencies" / "node" / "node_modules"
    if bundled_modules.is_dir():
        process_env.setdefault("NODE_PATH", str(bundled_modules))
    try:
        subprocess.run(
            [node, str(ROOT / "tools" / "build_excel.mjs"), str(payload_path), str(output_path)],
            cwd=str(ROOT),
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
            env=process_env,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise HTTPException(500, "Excel export failed: {}".format(detail[-500:])) from exc
    return FileResponse(
        output_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="applypilot-application-report.xlsx",
    )
