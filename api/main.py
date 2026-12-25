"""HTTP API for coding assessment tasks and AI chat."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ai import controller, gateway
from runner import run_tests


app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
logger = logging.getLogger(__name__)
ALLOWED_FILES = {"app.py", "limiter.py"}
MAX_FILE_BYTES = 50 * 1024
MAX_EXTRA_FILES = 10
EXTRA_FILE_NAME = re.compile(r"^[a-z_][a-z0-9_]*\.py$")
TASK_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
SYSTEM_PROMPT = "You are a coding assessment assistant. Help the candidate reason about the supplied code without revealing hidden tests."


class Submission(BaseModel):
    task: str
    files: dict[str, str] = {}


class ChatRequest(BaseModel):
    session_id: UUID
    task: str
    messages: list[dict[str, str]]
    files: dict[str, str]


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
    store_path = starter_dir / "store.py"
    readonly_files = {"store.py": store_path.read_text(encoding="utf-8")} if store_path.is_file() else {}
    return {
        "task": task,
        "brief": brief_path.read_text(encoding="utf-8"),
        "files": files,
        "readonly_files": readonly_files,
    }


@app.post("/submissions")
def submit(submission: Submission) -> dict[str, Any]:
    _task_dir(submission.task)
    extra_files = 0
    for name, content in submission.files.items():
        if name in {"store.py", "conftest.py"} or name.startswith("test_"):
            raise HTTPException(status_code=400, detail="invalid filename")
        if name not in ALLOWED_FILES:
            if not EXTRA_FILE_NAME.fullmatch(name) or name[:-3] in run_tests.BLOCKED_IMPORT_NAMES:
                raise HTTPException(status_code=400, detail="invalid filename")
            extra_files += 1
            if extra_files > MAX_EXTRA_FILES:
                raise HTTPException(status_code=400, detail="at most 10 extra Python files are allowed")
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="file exceeds 50 KB")
        try:
            run_tests.validate_submission_source(name, content)
        except run_tests.RunnerError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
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


@app.post("/chat")
def chat(request: ChatRequest) -> dict[str, Any]:
    task_dir = _task_dir(request.task)
    if not request.messages:
        raise HTTPException(status_code=422, detail="at least one message is required")
    if len(request.messages) > 20:
        raise HTTPException(status_code=422, detail="at most 20 messages are allowed")
    messages: list[dict[str, str]] = []
    for message in request.messages:
        role = message.get("role")
        content = message.get("content")
        if role not in {"user", "assistant"}:
            raise HTTPException(status_code=422, detail="message role must be user or assistant")
        if not isinstance(content, str) or len(content) > 8000:
            raise HTTPException(status_code=422, detail="message content must be at most 8000 characters")
        if not content.strip():
            raise HTTPException(status_code=422, detail="message content must not be empty")
        messages.append({"role": role, "content": content})
    if messages[-1]["role"] != "user":
        raise HTTPException(status_code=422, detail="last message must be from the user")
    extra_files = 0
    for name, content in request.files.items():
        if name == "store.py":
            pass
        elif name in ALLOWED_FILES:
            pass
        else:
            if name in {"conftest.py"} or name.startswith("test_") or not EXTRA_FILE_NAME.fullmatch(name) or name[:-3] in run_tests.BLOCKED_IMPORT_NAMES:
                raise HTTPException(status_code=400, detail="invalid filename")
            extra_files += 1
            if extra_files > MAX_EXTRA_FILES:
                raise HTTPException(status_code=400, detail="at most 10 extra Python files are allowed")
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="file exceeds 50 KB")
        if name != "store.py":
            try:
                run_tests.validate_submission_source(name, content)
            except run_tests.RunnerError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
    brief = (task_dir / "brief.md").read_text(encoding="utf-8")
    current_files = "\n\n".join(f"### {name}\n```python\n{content}\n```" for name, content in sorted(request.files.items()))
    system = f"{SYSTEM_PROMPT}\n\nTask brief:\n{brief}\n\nCurrent files:\n{current_files or '(no files supplied)'}"
    try:
        planted = controller.fault_controller.trigger(task_dir, str(request.session_id), messages[-1]["content"])
        if planted:
            text = f"{planted['reply_text']}\n\n```{planted['target_file']}\n{planted['code'].rstrip()}\n```"
            return gateway.text_response(text, messages, system)
        return gateway.chat(messages, system)
    except gateway.GatewayError as exc:
        logger.warning(
            "AI chat provider failure: exception_type=%s http_status=%s",
            exc.exception_type,
            exc.http_status,
        )
        raise HTTPException(status_code=502, detail="AI provider request failed") from exc
