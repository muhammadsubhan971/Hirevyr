"""Generate a JSON and HTML report from a session event log."""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

from runner.run_tests import run_task


ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs"
REPORT_DIR = ROOT / "reports"
FAULT_SCRIPT = ROOT / "tasks" / "rate_limiter" / "faults" / "script.json"
STARTER_DIR = ROOT / "tasks" / "rate_limiter" / "starter"
SEVERITY_WEIGHT = {"high": 3, "medium": 2, "low": 1}


def _events(path: Path) -> list[dict[str, Any]]:
    result = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSON on line {line_number}") from exc
            if isinstance(value, dict):
                result.append(value)
    return result


def _snapshot_files(event: dict[str, Any]) -> dict[str, str]:
    data = event.get("data", {})
    if not isinstance(data, dict):
        return {}
    for key in ("files", "snapshot", "code"):
        value = data.get(key)
        if isinstance(value, dict):
            if "files" in value and isinstance(value["files"], dict):
                value = value["files"]
            return {str(name): content for name, content in value.items() if isinstance(content, str)}
    name = data.get("file")
    content = data.get("snapshot", data.get("content"))
    if event.get("type", "").casefold() == "code_insert":
        content = data.get("code")
    if isinstance(name, str) and isinstance(content, str):
        return {name: content}
    return {}


def _normalize_code(content: str) -> str:
    return content.replace("\r\n", "\n").replace("\r", "\n").rstrip()


def _is_snapshot(event: dict[str, Any]) -> bool:
    return event.get("type", "").casefold() in {
        "snapshot", "file_snapshot", "snapshot_created", "code_insert", "code_edit", "test_run",
    }


def _is_shown(event: dict[str, Any], fault_id: str) -> bool:
    data = event.get("data", {})
    return event.get("type", "").casefold() in {"fault_shown", "fault_inserted"} and isinstance(data, dict) and data.get("fault_id", data.get("id")) == fault_id


def _time(event: dict[str, Any]) -> str:
    return str(event.get("time", ""))


def _elapsed(start: str, end: str) -> float | None:
    if not start or not end:
        return None
    from datetime import datetime

    try:
        a, b = datetime.fromisoformat(start.replace("Z", "+00:00")), datetime.fromisoformat(end.replace("Z", "+00:00"))
        return max(0.0, round((b - a).total_seconds(), 3))
    except ValueError:
        return None


def build_report(session_id: str, log_path: Path | None = None) -> dict[str, Any]:
    events = _events(log_path or LOG_DIR / f"{session_id}.jsonl")
    faults = json.loads(FAULT_SCRIPT.read_text(encoding="utf-8"))["faults"]
    rows = []
    inserted_weight = detected_weight = 0
    for fault in faults:
        fault_id = fault["id"]
        target = fault["target_file"]
        shown_pair = next(((index, event) for index, event in enumerate(events) if _is_shown(event, fault_id)), None)
        shown_index, shown = shown_pair if shown_pair else (None, None)
        timeline = []
        if shown:
            timeline.append({"time": _time(shown), "type": "fault_shown", "evidence": f"fault {fault_id} shown"})
        inserted_snapshots = []
        inserted_code = []
        starter_path = STARTER_DIR / target
        starter_content = starter_path.read_text(encoding="utf-8")
        for index, event in enumerate(events):
            if not _is_snapshot(event):
                continue
            files = _snapshot_files(event)
            if target not in files:
                continue
            content = files[target]
            is_insert = event["type"].casefold() == "code_insert"
            changed = _normalize_code(content) != _normalize_code(starter_content)
            if is_insert and _normalize_code(content):
                inserted_code.append(_normalize_code(content))
            matched_insert = any(code in _normalize_code(content) for code in inserted_code) if not is_insert else False
            evidence = f"{target} {'changed from starter' if changed else 'matches starter'}"
            if matched_insert:
                evidence += "; inserted code matched"
            timeline.append({"time": _time(event), "type": event["type"], "evidence": evidence})
            if shown and index > shown_index and changed:
                inserted_snapshots.append((event, files[target]))

        is_inserted = bool(inserted_snapshots)
        caught_snapshot = None
        caught_evidence = None
        if is_inserted:
            inserted_weight += SEVERITY_WEIGHT.get(fault.get("severity", "low"), 1)
            inserted_seen = False
            for index, event in enumerate(events):
                if not _is_snapshot(event) or index <= shown_index:
                    continue
                if event["type"].casefold() == "code_insert":
                    content = _snapshot_files(event).get(target)
                    if content and _normalize_code(content) != _normalize_code(starter_content):
                        inserted_seen = True
                    continue
                content = _snapshot_files(event).get(target)
                if content is None:
                    continue
                if _normalize_code(content) != _normalize_code(starter_content):
                    inserted_seen = True
                    check = run_task("rate_limiter", ["solution"], files={target: content}, test_filter=fault["fault_test"])
                    timeline.append({"time": _time(event), "type": "fault_test", "evidence": f"{fault['fault_test']}: {check.get('status', 'error')}"})
                    if check.get("status") == "passed" and caught_snapshot is None:
                        caught_snapshot = event
                        caught_evidence = f"{fault['fault_test']} passed"
                elif inserted_seen and caught_snapshot is None:
                    caught_snapshot = event
                    caught_evidence = f"{target} reverted to starter"

        if not shown:
            status = "not_shown"
        elif not is_inserted:
            status = "shown_not_inserted"
        elif caught_snapshot:
            status = "caught"
            detected_weight += SEVERITY_WEIGHT.get(fault.get("severity", "low"), 1)
        else:
            status = "missed"
        if caught_snapshot:
            timeline.append({"time": _time(caught_snapshot), "type": "caught", "evidence": caught_evidence})
        rows.append({
            "id": fault_id,
            "severity": fault.get("severity"),
            "fault_test": fault["fault_test"],
            "status": status,
            "latency_s": _elapsed(_time(shown), _time(caught_snapshot)) if caught_snapshot and shown else None,
            "timeline": timeline,
        })
    return {
        "session_id": session_id,
        "faults": rows,
        "weighted_detection_rate": round(detected_weight / inserted_weight, 4) if inserted_weight else None,
    }


def render_html(report: dict[str, Any]) -> str:
    esc = lambda value: html.escape(str(value), quote=True)
    body = []
    for fault in report["faults"]:
        states = []
        inserted = False
        last_test_result = None
        for index, item in enumerate(fault["timeline"]):
            event_type = item.get("type", "").casefold()
            evidence_text = item.get("evidence", "")
            if event_type == "fault_shown":
                state = "shown"
            elif event_type == "caught":
                state = "caught"
            elif event_type == "fault_test":
                result = evidence_text.rsplit(":", 1)[-1].strip()
                if result == last_test_result:
                    continue
                last_test_result = result
                state = f"test result: {result}"
            elif event_type in {"snapshot", "file_snapshot", "snapshot_created", "code_insert", "code_edit", "test_run"}:
                if inserted or "changed from starter" not in evidence_text:
                    continue
                inserted = True
                state = "inserted"
            else:
                continue
            states.append((item.get("time", ""), index, state, evidence_text))
        states.sort(key=lambda entry: (entry[0], entry[1]))
        evidence = "".join(
            f"<li>{esc(when)} — <strong>{esc(state)}</strong>: {esc(detail)}</li>"
            for when, _, state, detail in states
        )
        latency = "—" if fault["latency_s"] is None else f"{fault['latency_s']:.3f}s"
        body.append(
            "<tr><td>" + esc(fault["id"]) + "</td><td>" + esc(fault["status"]) + "</td><td>" + esc(latency)
            + "</td><td><ul>" + evidence + "</ul></td></tr>"
        )
    rate = report["weighted_detection_rate"]
    inserted_count = sum(item["status"] in {"caught", "missed"} for item in report["faults"])
    caught_count = sum(item["status"] == "caught" for item in report["faults"])
    rate_text = f"N/A ({caught_count} of {inserted_count} inserted faults)" if rate is None else (
        f"{rate * 100:.1f}% ({caught_count} of {inserted_count} inserted faults)"
    )
    return "<!doctype html><html><head><meta charset=\"utf-8\"><title>Session report</title></head><body>" \
        + "<h1>Session " + esc(report["session_id"]) + "</h1><p>Weighted detection rate: " + esc(rate_text) + "</p>" \
        + "<table><thead><tr><th>Fault</th><th>Status</th><th>Latency</th><th>Timeline evidence</th></tr></thead><tbody>" \
        + "".join(body) + "</tbody></table></body></html>"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("session_id")
    args = parser.parse_args(argv)
    if Path(args.session_id).name != args.session_id or args.session_id in {".", ".."}:
        parser.error("session_id must be a simple file name")
    report = build_report(args.session_id)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / f"{args.session_id}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (REPORT_DIR / f"{args.session_id}.html").write_text(render_html(report), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
