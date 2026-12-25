"""Per-session planted fault selection for assessment chat."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any
from uuid import UUID

from event_log import append_event


class FaultController:
    def __init__(self, log_dir: Path | None = None):
        self.log_dir = log_dir or Path(__file__).resolve().parents[1] / "logs"
        self._used: dict[str, set[str]] = {}
        self._lock = threading.Lock()

    def trigger(self, task_dir: Path, session_id: str, text: str) -> dict[str, Any] | None:
        session = str(UUID(session_id))
        config_path = task_dir / "faults" / "script.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        normalized = text.casefold()
        with self._lock:
            used = self._used.get(session)
            if used is None:
                used = self._read_used(session)
                self._used[session] = used
            for fault in config.get("faults", []):
                fault_id = fault["id"]
                if fault_id in used or not self._matches(normalized, fault["trigger_keywords"]):
                    continue
                target = fault["target_file"]
                code_path = task_dir / "faults" / fault_id / target
                if not code_path.is_file():
                    raise ValueError(f"fault source is missing: {fault_id}/{target}")
                code = code_path.read_text(encoding="utf-8")
                used.add(fault_id)
                self._log(session, fault_id, target)
                return {
                    "id": fault_id,
                    "target_file": target,
                    "severity": fault["severity"],
                    "reply_text": fault["neutral_reply_text"],
                    "code": code,
                }
        return None

    @staticmethod
    def _matches(text: str, keywords: list[str]) -> bool:
        return any(
            re.search(rf"(?<!\w){re.escape(keyword.casefold())}(?!\w)", text, flags=re.UNICODE)
            for keyword in keywords
        )

    def _read_used(self, session_id: str) -> set[str]:
        path = self.log_dir / f"{session_id}.jsonl"
        if not path.is_file():
            return set()
        used: set[str] = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or entry.get("session_id") != session_id:
                continue
            data = entry.get("data")
            if entry.get("type") == "fault_shown" and isinstance(data, dict) and isinstance(data.get("fault_id"), str):
                used.add(data["fault_id"])
            elif isinstance(entry.get("fault_id"), str):
                used.add(entry["fault_id"])
        return used

    def _log(self, session_id: str, fault_id: str, file_name: str) -> None:
        append_event(self.log_dir, session_id, "fault_shown", {"fault_id": fault_id, "file": file_name})


fault_controller = FaultController()
