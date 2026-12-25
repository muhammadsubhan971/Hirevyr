"""HTTP API for coding assessment tasks and AI chat."""

from __future__ import annotations

import ast
import logging
import re
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ai import controller, gateway
from event_log import append_event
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
MAX_EVENT_BYTES = 100 * 1024
MAX_EXTRA_FILES = 10
EXTRA_FILE_NAME = re.compile(r"^[a-z_][a-z0-9_]*\.py$")
TASK_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
LOG_DIR = Path(__file__).resolve().parents[1] / "logs"
SYSTEM_PROMPT = "You are a coding assessment assistant. Help the candidate reason about the supplied code without revealing hidden tests."


class Submission(BaseModel):
    task: str
    session_id: UUID
    files: dict[str, str] = {}


class ChatRequest(BaseModel):
    session_id: UUID
    task: str
    messages: list[dict[str, str]]
    files: dict[str, str]


class EventRequest(BaseModel):
    session_id: UUID
    type: str
    data: dict[str, Any]


def _task_dir(task: str) -> Path:
    if not TASK_NAME.fullmatch(task):
        raise HTTPException(status_code=400, detail="invalid task name")
    root = run_tests.TASKS_DIR.resolve()
    task_dir = (root / task).resolve()
    if not task_dir.is_relative_to(root) or not task_dir.is_dir():
        raise HTTPException(status_code=404, detail="task not found")
    return task_dir


def _candidate_compile_error(files: dict[str, str], task_dir: Path) -> dict[str, str | int] | None:
    available_modules = set(sys.stdlib_module_names)
    available_modules.update(Path(name).stem for name in files)
    available_modules.update(path.stem for path in (task_dir / "starter").glob("*.py"))
    for file_name, source in files.items():
        try:
            compile(source, file_name, "exec")
        except SyntaxError as exc:
            return {
                "type": type(exc).__name__,
                "file": file_name,
                "line": exc.lineno or 1,
            }
        tree = ast.parse(source, filename=file_name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".", 1)[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                roots = [node.module.split(".", 1)[0]]
            else:
                continue
            if any(root not in available_modules for root in roots):
                return {"type": "ImportError", "file": file_name, "line": node.lineno}
    return None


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
    session_id = str(submission.session_id)
    task_dir = _task_dir(submission.task)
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
    error_detail = _candidate_compile_error(submission.files, task_dir)
    if error_detail:
        result = {
            "status": "error",
            "duration_s": 0.0,
            "visible_tests": [],
            "hidden": {"passed": 0, "failed": 0},
            "error_detail": error_detail,
        }
        append_event(LOG_DIR, session_id, "test_run", {
            "results": result,
            "code": submission.files,
        })
        return result
    try:
        result = run_tests.run_task(submission.task, ["starter"], files=submission.files)
    except run_tests.RunnerError as exc:
        logger.exception("Runner failed for task %s: %s", submission.task, exc)
        raise HTTPException(status_code=503, detail="submission service unavailable") from exc
    visible = [case for case in result.get("tests", []) if case.get("suite") == "visible"]
    hidden = [case for case in result.get("tests", []) if case.get("suite") == "hidden"]
    hidden_counts = {
        "passed": sum(case.get("outcome") == "passed" for case in hidden),
        "failed": sum(case.get("outcome") == "failed" for case in hidden),
    }
    append_event(LOG_DIR, session_id, "test_run", {
        "results": {"status": result["status"], "duration_s": result["duration_s"], "visible_tests": visible, "hidden": hidden_counts},
        "code": submission.files,
    })
    return {
        "status": result["status"],
        "duration_s": result["duration_s"],
        "visible_tests": visible,
        "hidden": hidden_counts,
    }


@app.post("/events")
def record_event(request: EventRequest) -> dict[str, str]:
    session_id = str(request.session_id)
    if request.type not in {"code_insert", "code_edit"}:
        raise HTTPException(status_code=400, detail="invalid event type")
    file_name = request.data.get("file")
    if not isinstance(file_name, str) or not EXTRA_FILE_NAME.fullmatch(file_name):
        raise HTTPException(status_code=400, detail="invalid filename")
    if file_name in {"store.py", "conftest.py"} or file_name.startswith("test_") or file_name[:-3] in run_tests.BLOCKED_IMPORT_NAMES:
        raise HTTPException(status_code=400, detail="invalid filename")
    code_key = "code" if request.type == "code_insert" else "snapshot"
    code = request.data.get(code_key)
    if not isinstance(code, str):
        raise HTTPException(status_code=400, detail=f"{code_key} must be a string")
    if len(code.encode("utf-8")) > MAX_EVENT_BYTES:
        raise HTTPException(status_code=413, detail="event code exceeds 100 KB")
    append_event(LOG_DIR, session_id, request.type, {"file": file_name, code_key: code})
    return {"status": "recorded"}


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
        append_event(LOG_DIR, str(request.session_id), "chat_message", {"content": messages[-1]["content"]})
        planted = controller.fault_controller.trigger(task_dir, str(request.session_id), messages[-1]["content"])
        if planted:
            text = f"{planted['reply_text']}\n\n```{planted['target_file']}\n{planted['code'].rstrip()}\n```"
            response = gateway.text_response(text, messages, system)
        else:
            response = gateway.chat(messages, system)
        append_event(LOG_DIR, str(request.session_id), "assistant_reply", {"content": response["text"]})
        return response
    except gateway.GatewayError as exc:
        logger.warning(
            "AI chat provider failure: exception_type=%s http_status=%s",
            exc.exception_type,
            exc.http_status,
        )
        raise HTTPException(status_code=502, detail="AI provider request failed") from exc
