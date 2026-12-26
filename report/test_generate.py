import json
from pathlib import Path

from report import generate


def test_build_report_uses_sample_log_and_revert_evidence(monkeypatch):
    app_starter = (generate.STARTER_DIR / "app.py").read_text(encoding="utf-8")
    limiter_starter = (generate.STARTER_DIR / "limiter.py").read_text(encoding="utf-8")
    log_path = Path(__file__).with_name(".sample-test.jsonl")
    sample = [
        {"time": "2026-01-01T00:00:00+00:00", "type": "fault_shown", "data": {"fault_id": "spoofable_key"}},
        {"time": "2026-01-01T00:00:03+00:00", "type": "snapshot", "data": {"files": {"app.py": "candidate app"}}},
        {"time": "2026-01-01T00:00:08+00:00", "type": "snapshot", "data": {"files": {"app.py": app_starter}}},
        {"time": "2026-01-01T00:00:09+00:00", "type": "fault_shown", "data": {"fault_id": "race_condition"}},
        {"time": "2026-01-01T00:00:10+00:00", "type": "snapshot", "data": {"files": {"limiter.py": limiter_starter}}},
    ]
    try:
        log_path.write_text("\n".join(json.dumps(item) for item in sample), encoding="utf-8")
        monkeypatch.setattr(generate, "run_task", lambda *args, **kwargs: {"status": "failed"})
        report = generate.build_report("session-1", log_path)
    finally:
        log_path.unlink(missing_ok=True)

    assert [item["status"] for item in report["faults"]] == ["caught", "shown_not_inserted"]
    assert report["faults"][0]["latency_s"] == 8.0
    assert report["weighted_detection_rate"] == 1.0


def test_code_insert_and_later_snapshots_are_judged(monkeypatch):
    app_starter = (generate.STARTER_DIR / "app.py").read_text(encoding="utf-8")
    inserted_code = "def injected_fault():\r\n    return True  "
    candidate = app_starter + "\ndef injected_fault():\n    return True   \n"
    log_path = Path(__file__).with_name(".sample-insert-test.jsonl")
    sample = [
        {"time": "2026-01-01T00:00:00+00:00", "type": "fault_shown", "data": {"fault_id": "spoofable_key"}},
        {"time": "2026-01-01T00:00:01+00:00", "type": "code_insert", "data": {"file": "app.py", "code": inserted_code}},
        {"time": "2026-01-01T00:00:02+00:00", "type": "code_edit", "data": {"file": "app.py", "snapshot": candidate}},
        {"time": "2026-01-01T00:00:03+00:00", "type": "test_run", "data": {"code": {"app.py": candidate}}},
    ]
    checks = []

    def fake_run_task(task, layers, files, test_filter):
        checks.append((files["app.py"], test_filter))
        return {"status": "failed" if len(checks) == 1 else "passed"}

    try:
        log_path.write_text("\n".join(json.dumps(item) for item in sample), encoding="utf-8")
        monkeypatch.setattr(generate, "run_task", fake_run_task)
        report = generate.build_report("session-insert", log_path)
    finally:
        log_path.unlink(missing_ok=True)

    fault = report["faults"][0]
    assert fault["status"] == "caught"
    assert fault["latency_s"] == 3.0
    assert [test_filter for _, test_filter in checks] == [
        "test_client_cannot_change_identity", "test_client_cannot_change_identity",
    ]
    assert any("inserted code matched" in item["evidence"] for item in fault["timeline"])


def test_render_html_escapes_all_log_content():
    report = {
        "session_id": "<session>",
        "weighted_detection_rate": None,
        "faults": [{
            "id": "<fault>", "status": "missed", "latency_s": None,
            "timeline": [{"time": "<time>", "type": "fault_shown", "evidence": "<script>alert(1)</script>"}],
        }],
    }

    page = generate.render_html(report)

    assert "&lt;session&gt;" in page
    assert "&lt;fault&gt;" in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script>alert(1)</script>" not in page


def test_html_shows_chronological_state_changes_and_rate_counts():
    report = {
        "session_id": "sample",
        "weighted_detection_rate": 0.75,
        "faults": [
            {
                "id": "caught-fault", "status": "caught", "latency_s": 3.0,
                "timeline": [
                    {"time": "2026-01-01T00:00:02+00:00", "type": "code_insert", "evidence": "app.py changed from starter"},
                    {"time": "2026-01-01T00:00:04+00:00", "type": "fault_test", "evidence": "check: passed"},
                    {"time": "2026-01-01T00:00:01+00:00", "type": "fault_shown", "evidence": "fault shown"},
                    {"time": "2026-01-01T00:00:03+00:00", "type": "fault_test", "evidence": "check: failed"},
                    {"time": "2026-01-01T00:00:03.500+00:00", "type": "fault_test", "evidence": "check: failed"},
                    {"time": "2026-01-01T00:00:04+00:00", "type": "snapshot", "evidence": "app.py matches starter"},
                    {"time": "2026-01-01T00:00:04+00:00", "type": "caught", "evidence": "check passed"},
                ],
            },
            {"id": "missed-fault", "status": "missed", "latency_s": None, "timeline": []},
            {"id": "not-shown", "status": "not_shown", "latency_s": None, "timeline": []},
        ],
    }

    page = generate.render_html(report)

    assert "75.0% (1 of 2 inserted faults)" in page
    assert "matches starter" not in page
    assert page.count("test result: failed") == 1
    labels = ["shown", "inserted", "test result: failed", "test result: passed", "caught"]
    positions = [page.index(f"<strong>{label}</strong>") for label in labels]
    assert positions == sorted(positions)
