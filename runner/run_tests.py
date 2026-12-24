"""Run task tests inside the restricted HireVyr Docker sandbox."""

from __future__ import annotations

import argparse
import json
import os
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


def _docker_run(workspace: Path, output: Path, timeout_s: int = TIMEOUT_S) -> tuple[str, int | None]:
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
    task: str,
    layers: list[str],
    tasks_root: Path | None = None,
    files: dict[str, str] | None = None,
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
        if files:
            for name, content in files.items():
                if name not in {"app.py", "limiter.py"}:
                    raise RunnerError(f"invalid submitted filename: {name}")
                if not isinstance(content, str) or len(content.encode("utf-8")) > 50 * 1024:
                    raise RunnerError(f"invalid submitted file: {name}")
                (src / name).write_text(content, encoding="utf-8")
        for test_dir in ("visible_tests", "hidden_tests"):
            source = task_dir / test_dir
            if not source.is_dir():
                raise RunnerError(f"missing {test_dir}")
            shutil.copytree(source, workspace / test_dir)
        state, code = _docker_run(workspace, output)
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
