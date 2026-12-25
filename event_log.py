"""Thread-safe per-session JSONL event logging."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_write_lock = threading.Lock()


def append_event(log_dir: Path, session_id: str, event_type: str, data: dict[str, Any]) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    entry = {
        "time": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "type": event_type,
        "data": data,
    }
    with _write_lock:
        with (log_dir / f"{session_id}.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, separators=(",", ":")) + "\n")
