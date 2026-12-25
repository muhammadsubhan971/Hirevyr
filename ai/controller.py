"""Per-session planted fault selection for assessment chat."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID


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
                self._log(session, fault_id)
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
            if isinstance(entry, dict) and entry.get("session_id") == session_id and isinstance(entry.get("fault_id"), str):
                used.add(entry["fault_id"])
        return used

    def _log(self, session_id: str, fault_id: str) -> None:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        entry = {
            "time": datetime.now(timezone.utc).isoformat(),
            "session_id": session_id,
            "fault_id": fault_id,
        }
        with (self.log_dir / f"{session_id}.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, separators=(",", ":")) + "\n")


fault_controller = FaultController()
