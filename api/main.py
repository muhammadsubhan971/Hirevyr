"""HTTP API for the coding assessment runner."""

from __future__ import annotations

import re
import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from runner import run_tests


app = FastAPI()
logger = logging.getLogger(__name__)
ALLOWED_FILES = {"app.py", "limiter.py"}
MAX_FILE_BYTES = 50 * 1024
TASK_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


class Submission(BaseModel):
    task: str
    files: dict[str, str] = {}


def _task_dir(task: str) -> Path:
    if not TASK_NAME.fullmatch(task):
        raise HTTPException(status_code=400, detail="invalid task name")
    root = run_tests.TASKS_DIR.resolve()
    task_dir = (root / task).resolve()
    if not task_dir.is_relative_to(root) or not task_dir.is_dir():
        raise HTTPException(status_code=404, detail="task not found")
    return task_dir


@app.get("/tasks/{task}")
def get_task(task: str) -> dict[str, Any]:
    task_dir = _task_dir(task)
    brief_path = task_dir / "brief.md"
    if not brief_path.is_file():
        raise HTTPException(status_code=404, detail="task not found")
    starter_dir = task_dir / "starter"
    files = {
        name: (starter_dir / name).read_text(encoding="utf-8")
        for name in sorted(ALLOWED_FILES)
        if (starter_dir / name).is_file()
    }
    readonly_files = {
        "store.py": (starter_dir / "store.py").read_text(encoding="utf-8")
    } if (starter_dir / "store.py").is_file() else {}
    return {
        "task": task,
        "brief": brief_path.read_text(encoding="utf-8"),
        "files": files,
        "readonly_files": readonly_files,
    }


@app.post("/submissions")
def submit(submission: Submission) -> dict[str, Any]:
    _task_dir(submission.task)
    for name, content in submission.files.items():
        if name not in ALLOWED_FILES:
            raise HTTPException(status_code=400, detail="invalid filename")
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="file exceeds 50 KB")
    try:
        result = run_tests.run_task(submission.task, ["starter"], files=submission.files)
    except run_tests.RunnerError as exc:
        logger.exception("Runner failed for task %s: %s", submission.task, exc)
        raise HTTPException(status_code=503, detail="submission service unavailable") from exc
    visible = [case for case in result.get("tests", []) if case.get("suite") == "visible"]
    hidden = [case for case in result.get("tests", []) if case.get("suite") == "hidden"]
    return {
        "status": result["status"],
        "duration_s": result["duration_s"],
        "visible_tests": visible,
        "hidden": {
            "passed": sum(case.get("outcome") == "passed" for case in hidden),
            "failed": sum(case.get("outcome") == "failed" for case in hidden),
        },
    }
