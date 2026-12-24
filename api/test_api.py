from pathlib import Path

from fastapi.testclient import TestClient

from api import main


client = TestClient(main.app)


def make_task(root):
    task = root / "sample"
    (task / "starter").mkdir(parents=True)
    (task / "brief.md").write_text("Fix the limiter", encoding="utf-8")
    (task / "starter" / "app.py").write_text("app source", encoding="utf-8")
    (task / "starter" / "limiter.py").write_text("limiter source", encoding="utf-8")
    (task / "starter" / "store.py").write_text("readonly store", encoding="utf-8")
    return task


def test_get_task_returns_brief_and_starter_only(tmp_path, monkeypatch):
    starter = make_task(tmp_path) / "starter"
    (starter / "extra.py").write_text("not exposed", encoding="utf-8")
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", tmp_path)

    response = client.get("/tasks/sample")

    assert response.status_code == 200
    assert response.json() == {
        "task": "sample",
        "brief": "Fix the limiter",
        "files": {"app.py": "app source", "limiter.py": "limiter source"},
        "readonly_files": {"store.py": "readonly store"},
    }


def test_valid_submission_uses_starter_layer_and_limits_hidden_output(monkeypatch):
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", Path("."))
    monkeypatch.setattr(
        main.run_tests,
        "run_task",
        lambda task, layers, files: {
            "status": "passed", "duration_s": 0.25,
            "tests": [
                {"name": "visible_ok", "suite": "visible", "outcome": "passed"},
                {"name": "secret_test", "suite": "hidden", "outcome": "passed"},
                {"name": "secret_fail", "suite": "hidden", "outcome": "failed"},
            ],
        },
    )
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", Path("tasks"))

    response = client.post("/submissions", json={"task": "rate_limiter", "files": {"app.py": "ok"}})

    assert response.status_code == 200
    assert response.json() == {
        "status": "passed", "duration_s": 0.25,
        "visible_tests": [{"name": "visible_ok", "suite": "visible", "outcome": "passed"}],
        "hidden": {"passed": 1, "failed": 1},
    }


def test_wrong_solution_reports_failed_status(monkeypatch):
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", Path("tasks"))
    monkeypatch.setattr(
        main.run_tests, "run_task",
        lambda task, layers, files: {
            "status": "failed", "duration_s": 0.1,
            "tests": [{"name": "visible_wrong", "suite": "visible", "outcome": "failed"}],
        },
    )

    response = client.post("/submissions", json={"task": "rate_limiter", "files": {"limiter.py": "wrong"}})

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert response.json()["visible_tests"][0]["outcome"] == "failed"


def test_bad_filename_is_rejected():
    response = client.post("/submissions", json={"task": "rate_limiter", "files": {"store.py": "bad"}})

    assert response.status_code == 400


def test_runner_error_returns_generic_503_and_logs_detail(monkeypatch, caplog):
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", Path("tasks"))

    def fail_runner(task, layers, files):
        raise main.run_tests.RunnerError("private Docker diagnostic")

    monkeypatch.setattr(main.run_tests, "run_task", fail_runner)

    response = client.post("/submissions", json={"task": "rate_limiter", "files": {}})

    assert response.status_code == 503
    assert response.json() == {"detail": "submission service unavailable"}
    assert "private Docker diagnostic" in caplog.text


def test_bad_task_is_rejected():
    response = client.post("/submissions", json={"task": "../hidden_tests", "files": {}})

    assert response.status_code == 400
