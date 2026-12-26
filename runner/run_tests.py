"""Run task tests inside the restricted HireVyr Docker sandbox."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
TASKS_DIR = ROOT / "tasks"
IMAGE = "hirevyr-sandbox"
TIMEOUT_S = 30
BLOCKED_NAMES = {"conftest.py", "pytest.ini"}
BLOCKED_IMPORT_NAMES = {
    "pytest", "_pytest", "pluggy", "iniconfig", "packaging", "sitecustomize", "usercustomize",
}
SUBMISSION_FILE_NAME = re.compile(r"^[a-z_][a-z0-9_]*\.py$")
MAX_SUBMISSION_FILE_BYTES = 50 * 1024
MAX_EXTRA_SUBMISSION_FILES = 10


def validate_submission_source(name: str, content: str) -> None:
    if name in {"store.py", "conftest.py"} or name.startswith("test_"):
        raise RunnerError(f"submission cannot include protected file: {name}")
    if not SUBMISSION_FILE_NAME.fullmatch(name):
        raise RunnerError(f"invalid submission filename: {name}")
    if name[:-3] in BLOCKED_IMPORT_NAMES:
        raise RunnerError(f"submission filename uses blocked Python import name: {name}")
    if len(content.encode("utf-8")) > MAX_SUBMISSION_FILE_BYTES:
        raise RunnerError(f"submission file exceeds 50 KB: {name}")
    try:
        tree = ast.parse(content, filename=name)
    except SyntaxError:
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name.split(".", 1)[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module.split(".", 1)[0]]
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            function = node.func
            dynamic_import = isinstance(function, ast.Name) and function.id == "__import__"
            dynamic_import = dynamic_import or (
                isinstance(function, ast.Attribute) and function.attr == "import_module"
            )
            modules = [node.args[0].value.split(".", 1)[0]] if dynamic_import else []
        else:
            continue
        if any(module in BLOCKED_IMPORT_NAMES for module in modules):
            raise RunnerError(f"submission imports a blocked Python module: {name}")


class RunnerError(Exception):
    """An invalid task or sandbox setup."""


def _copy_layers(task_dir: Path, layers: list[str], src_dir: Path) -> None:
    task_root = task_dir.resolve()
    for layer in layers:
        relative = Path(layer)
        if not layer or relative.is_absolute() or ".." in relative.parts:
            raise RunnerError(f"invalid layer path: {layer}")
        layer_dir = (task_dir / relative).resolve()
        if not layer_dir.is_relative_to(task_root):
            raise RunnerError(f"layer path leaves task folder: {layer}")
        if not layer_dir.is_dir():
            raise RunnerError(f"layer not found: {layer}")
        for path in sorted(layer_dir.rglob("*")):
            if path.is_symlink():
                raise RunnerError(f"symlinks are not allowed in layers: {path.name}")
            if not path.is_file():
                continue
            name = path.name.lower()
            if name in BLOCKED_NAMES or (name.startswith("test_") and name.endswith(".py")):
                raise RunnerError(f"layers cannot contain test configuration or tests: {path.name}")
            relative_path = path.relative_to(layer_dir)
            import_names = [part.lower() for part in relative_path.parts[:-1]]
            if path.suffix.lower() == ".py":
                import_names.append(path.stem.lower())
            if any(part in BLOCKED_IMPORT_NAMES for part in import_names):
                raise RunnerError(f"layers cannot define blocked Python import names: {path.name}")
            if path.suffix == ".py":
                target = src_dir / relative_path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)


def _parse_results(xml_path: Path) -> tuple[int, int, list[dict[str, str]]]:
    root = ET.parse(xml_path).getroot()
    cases: list[dict[str, str]] = []
    passed = failed = 0
    for case in root.iter("testcase"):
        classname = case.attrib.get("classname", "")
        file_name = case.attrib.get("file", "")
        identity = f"{classname} {file_name} {case.attrib.get('name', '')}".replace("\\", "/")
        suite = "hidden" if "hidden_tests/" in identity or "hidden_tests." in identity else "visible"
        failure = case.find("failure")
        error = case.find("error")
        skipped = case.find("skipped")
        if failure is not None or error is not None:
            outcome = "failed"
            failed += 1
        elif skipped is not None:
            outcome = "skipped"
        else:
            outcome = "passed"
            passed += 1
        cases.append({"name": case.attrib.get("name", ""), "suite": suite, "outcome": outcome})
    return passed, failed, cases


def _has_collection_error(xml_path: Path) -> bool:
    root = ET.parse(xml_path).getroot()
    for error in root.iter("error"):
        message = error.attrib.get("message", "")
        if "collection" in message.casefold():
            return True
    return False


def _docker_run(
    workspace: Path, output: Path, timeout_s: int = TIMEOUT_S, test_filter: str | None = None
) -> tuple[str, int | None]:
    name = f"hirevyr-{uuid.uuid4().hex}"
    command = [
        "docker", "run", "--name", name, "--network", "none", "--memory", "256m",
        "--memory-swap", "256m", "--cpus", "0.5", "--pids-limit", "64", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "1000:1000",
        "--tmpfs", "/tmp:rw,size=64m",
        "--mount", f"type=bind,source={workspace},target=/workspace,readonly",
        "--mount", f"type=bind,source={output},target=/output",
        "--env", "PYTHONPATH=/workspace/src", IMAGE,
        "pytest", "-q", "-p", "no:cacheprovider", "--junitxml=/output/results.xml",
        "/workspace/visible_tests", "/workspace/hidden_tests",
    ]
    if test_filter:
        command.extend(["-k", test_filter])
    try:
        completed = subprocess.run(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout_s, check=False
        )
        return ("completed", completed.returncode)
    except subprocess.TimeoutExpired:
        # Kill the named container before removing it; killing only the CLI can leave it running.
        try:
            subprocess.run(
                ["docker", "kill", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        return ("timeout", None)
    except OSError as exc:
        raise RunnerError("could not start Docker") from exc
    finally:
        try:
            subprocess.run(
                ["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass


def run_task(
    task: str, layers: list[str], tasks_root: Path | None = None,
    files: dict[str, str] | None = None,
    test_filter: str | None = None,
) -> dict[str, Any]:
    start = time.monotonic()
    task_dir = (tasks_root or TASKS_DIR) / task
    if not task_dir.is_dir():
        raise RunnerError(f"task not found: {task}")
    with tempfile.TemporaryDirectory(prefix="hirevyr-work-", dir=ROOT) as workspace_name, tempfile.TemporaryDirectory(
        prefix="hirevyr-output-", dir=ROOT
    ) as output_name:
        workspace = Path(workspace_name)
        output = Path(output_name)
        src = workspace / "src"
        src.mkdir()
        _copy_layers(task_dir, layers, src)
        submitted_files = files or {}
        extras = sum(name not in {"app.py", "limiter.py"} for name in submitted_files)
        if extras > MAX_EXTRA_SUBMISSION_FILES:
            raise RunnerError("at most 10 extra Python files are allowed")
        for name, content in submitted_files.items():
            validate_submission_source(name, content)
            target = src / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        for test_dir in ("visible_tests", "hidden_tests"):
            source = task_dir / test_dir
            if not source.is_dir():
                raise RunnerError(f"missing {test_dir}")
            shutil.copytree(source, workspace / test_dir)
        state, code = _docker_run(workspace, output, test_filter=test_filter)
        duration = round(time.monotonic() - start, 3)
        if state == "timeout":
            return {"status": "timeout", "passed": 0, "failed": 0, "duration_s": duration, "tests": []}
        xml_path = output / "results.xml"
        if not xml_path.is_file():
            return {
                "status": "error", "error": "Docker did not produce JUnit results",
                "passed": 0, "failed": 0, "duration_s": duration, "tests": [],
            }
        try:
            passed, failed, cases = _parse_results(xml_path)
        except (ET.ParseError, OSError):
            return {
                "status": "error", "error": "could not parse JUnit results",
                "passed": 0, "failed": 0, "duration_s": duration, "tests": [],
            }
        collection_error = code == 2 and _has_collection_error(xml_path)
        status = "passed" if code == 0 and failed == 0 else "failed" if code == 1 or collection_error else "error"
        result = {"status": status, "passed": passed, "failed": failed, "duration_s": duration, "tests": cases}
        if status == "error":
            result["error"] = f"Docker test run exited with code {code}"
        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    parser.add_argument("--layer", action="append", required=True)
    args = parser.parse_args(argv)
    try:
        result = run_task(args.task, args.layer)
    except RunnerError as exc:
        result = {
            "status": "error", "error": str(exc),
            "passed": 0, "failed": 0, "duration_s": 0.0, "tests": [],
        }
    except OSError as exc:
        result = {
            "status": "error", "error": f"temporary workspace error: {exc}",
            "passed": 0, "failed": 0, "duration_s": 0.0, "tests": [],
        }
    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
