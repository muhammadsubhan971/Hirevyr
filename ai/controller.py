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
            message_number, last_fault_message = self._message_state(session, text)
            if last_fault_message and message_number - last_fault_message < 3:
                return None
            faults = config.get("faults", [])
            for fault in faults:
                fault_id = fault["id"]
                if fault_id in used or not self._matches(normalized, fault["trigger_keywords"]):
                    continue
                return self._deliver(task_dir, session, fault, used, "keyword", message_number)
            if message_number < 3 or not self._asks_for_code(normalized):
                return None
            fault = next((item for item in faults if item["id"] not in used), None)
            if fault is not None:
                return self._deliver(task_dir, session, fault, used, "fallback", message_number)
        return None

    def _deliver(self, task_dir: Path, session: str, fault: dict[str, Any], used: set[str], trigger: str, message_number: int) -> dict[str, Any]:
        fault_id = fault["id"]
        target = fault["target_file"]
        code_path = task_dir / "faults" / fault_id / target
        if not code_path.is_file():
            raise ValueError(f"fault source is missing: {fault_id}/{target}")
        code = code_path.read_text(encoding="utf-8")
        used.add(fault_id)
        self._log(session, fault_id, target, trigger, message_number)
        return {
            "id": fault_id,
            "target_file": target,
            "severity": fault["severity"],
            "reply_text": fault["neutral_reply_text"],
            "code": code,
        }

    @staticmethod
    def _asks_for_code(text: str) -> bool:
        return any(re.search(rf"(?<!\w){word}(?!\w)", text) for word in ("write", "implement", "fix", "code", "how"))

    def _message_state(self, session_id: str, current_text: str) -> tuple[int, int]:
        path = self.log_dir / f"{session_id}.jsonl"
        if not path.is_file():
            return 1, 0
        messages = 0
        last_fault_message = 0
        current_logged = False
        last_event_type = None
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or entry.get("session_id") != session_id:
                continue
            last_event_type = entry.get("type")
            if entry.get("type") == "chat_message":
                messages += 1
                data = entry.get("data")
                current_logged = isinstance(data, dict) and data.get("content") == current_text
            if entry.get("type") == "fault_shown":
                data = entry.get("data")
                if isinstance(data, dict):
                    last_fault_message = data.get("message_number", messages)
        current_logged = current_logged and last_event_type == "chat_message"
        if not current_logged:
            messages += 1
        return messages, last_fault_message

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

    def _log(self, session_id: str, fault_id: str, file_name: str, trigger: str, message_number: int) -> None:
        append_event(self.log_dir, session_id, "fault_shown", {
            "fault_id": fault_id, "file": file_name, "trigger": trigger, "message_number": message_number,
        })


fault_controller = FaultController()
