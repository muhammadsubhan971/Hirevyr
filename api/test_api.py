from pathlib import Path
import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from ai import gateway
from api import main


client = TestClient(main.app)


@pytest.fixture(autouse=True)
def use_temporary_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "LOG_DIR", tmp_path)
    monkeypatch.setattr(main.controller, "fault_controller", main.controller.FaultController(tmp_path))


def post_chat(messages, **overrides):
    payload = {
        "session_id": str(uuid4()), "task": "rate_limiter", "files": {}, "messages": messages,
    }
    payload.update(overrides)
    return client.post("/chat", json=payload)


def post_submission(files, **overrides):
    payload = {"session_id": str(uuid4()), "task": "rate_limiter", "files": files}
    payload.update(overrides)
    return client.post("/submissions", json=payload)


def make_task(root):
    task = root / "sample"
    starter = task / "starter"
    starter.mkdir(parents=True)
    (task / "brief.md").write_text("Fix the limiter", encoding="utf-8")
    (starter / "app.py").write_text("app source", encoding="utf-8")
    (starter / "limiter.py").write_text("limiter source", encoding="utf-8")
    (starter / "store.py").write_text("readonly store", encoding="utf-8")
    return task


def test_get_task_returns_brief_starter_and_readonly_files(tmp_path, monkeypatch):
    make_task(tmp_path)
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", tmp_path)

    response = client.get("/tasks/sample")

    assert response.status_code == 200
    assert response.json() == {
        "task": "sample", "brief": "Fix the limiter",
        "files": {"app.py": "app source", "limiter.py": "limiter source"},
        "readonly_files": {"store.py": "readonly store"},
    }


def test_valid_submission_limits_hidden_output(monkeypatch, tmp_path):
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", Path("tasks"))
    monkeypatch.setattr(main, "LOG_DIR", tmp_path)
    monkeypatch.setattr(main.run_tests, "run_task", lambda task, layers, files: {
        "status": "passed", "duration_s": 0.25,
        "tests": [
            {"name": "visible_ok", "suite": "visible", "outcome": "passed"},
            {"name": "secret_test", "suite": "hidden", "outcome": "passed"},
        ],
    })

    session_id = str(uuid4())
    response = post_submission({"app.py": "ok"}, session_id=session_id)

    assert response.status_code == 200
    assert response.json()["hidden"] == {"passed": 1, "failed": 0}
    entry = json.loads((tmp_path / f"{session_id}.jsonl").read_text(encoding="utf-8"))
    assert entry["type"] == "test_run"
    assert entry["data"]["code"] == {"app.py": "ok"}
    assert "secret_test" not in response.text


def test_runner_error_returns_generic_503_and_logs_detail(monkeypatch, caplog):
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", Path("tasks"))

    def fail_runner(task, layers, files):
        raise main.run_tests.RunnerError("private diagnostic")

    monkeypatch.setattr(main.run_tests, "run_task", fail_runner)
    response = post_submission({})

    assert response.status_code == 503
    assert response.json() == {"detail": "submission service unavailable"}
    assert "private diagnostic" in caplog.text


def test_submission_rejects_store_file():
    response = post_submission({"store.py": "bad"})

    assert response.status_code == 400


def test_submission_accepts_extra_python_file(monkeypatch):
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", Path("tasks"))
    observed = {}

    def capture(task, layers, files):
        observed.update(files)
        return {"status": "passed", "duration_s": 0.1, "tests": []}

    monkeypatch.setattr(main.run_tests, "run_task", capture)
    response = post_submission({"app.py": "ok", "helper.py": "VALUE = 1"})

    assert response.status_code == 200
    assert observed["helper.py"] == "VALUE = 1"


@pytest.mark.parametrize("name", ["Store.py", "test_extra.py", "conftest.py", "bad-name.py", "pytest.py"])
def test_submission_rejects_protected_or_invalid_extra_names(name):
    response = post_submission({name: "pass"})

    assert response.status_code == 400


def test_submission_rejects_more_than_ten_extra_files():
    files = {f"extra_{index}.py": "pass" for index in range(11)}

    response = post_submission(files)

    assert response.status_code == 400


def test_submission_rejects_oversized_file():
    response = post_submission({"helper.py": "x" * (50 * 1024 + 1)})

    assert response.status_code == 413


def test_submission_rejects_blocked_import():
    response = post_submission({"helper.py": "import pytest\n"})

    assert response.status_code == 400


@pytest.mark.parametrize(("source", "error_type", "line"), [
    ("def broken(:\n    pass\n", "SyntaxError", 1),
    ("def broken():\npass\n", "IndentationError", 2),
    ("import missing_candidate_dependency\n", "ImportError", 1),
])
def test_submission_returns_candidate_error_detail_without_running_tests(monkeypatch, tmp_path, source, error_type, line):
    monkeypatch.setattr(main.run_tests, "TASKS_DIR", Path("tasks"))
    monkeypatch.setattr(main, "LOG_DIR", tmp_path)
    monkeypatch.setattr(main.run_tests, "run_task", lambda *args, **kwargs: pytest.fail("tests must not run"))

    response = post_submission({"helper.py": source})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["error_detail"] == {"type": error_type, "file": "helper.py", "line": line}
    assert body["hidden"] == {"passed": 0, "failed": 0}
    assert "traceback" not in response.text.lower()
    assert "missing_candidate_dependency" not in response.text


def test_events_accepts_only_code_events_and_never_returns_log_data(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "LOG_DIR", tmp_path)
    session_id = str(uuid4())
    response = client.post("/events", json={
        "session_id": session_id, "type": "code_insert",
        "data": {"file": "helper.py", "code": "VALUE = 1"},
    })

    assert response.status_code == 200
    assert response.json() == {"status": "recorded"}
    entry = json.loads((tmp_path / f"{session_id}.jsonl").read_text(encoding="utf-8"))
    assert entry["type"] == "code_insert"
    assert entry["data"] == {"file": "helper.py", "code": "VALUE = 1"}
    assert "VALUE = 1" not in response.text


@pytest.mark.parametrize("payload", [
    {"session_id": "nope", "type": "code_insert", "data": {"file": "app.py", "code": "x"}},
    {"session_id": str(uuid4()), "type": "chat_message", "data": {"file": "app.py", "code": "x"}},
    {"session_id": str(uuid4()), "type": "code_edit", "data": {"file": "../app.py", "snapshot": "x"}},
    {"session_id": str(uuid4()), "type": "code_edit", "data": {"file": "test_app.py", "snapshot": "x"}},
])
def test_events_reject_invalid_session_type_or_filename(payload):
    response = client.post("/events", json=payload)

    assert response.status_code in {400, 422}


def test_events_reject_code_over_100_kb():
    response = client.post("/events", json={
        "session_id": str(uuid4()), "type": "code_edit",
        "data": {"file": "app.py", "snapshot": "x" * (100 * 1024 + 1)},
    })

    assert response.status_code == 413


def test_chat_writes_message_and_reply_events(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "LOG_DIR", tmp_path)
    monkeypatch.setattr(main.controller, "fault_controller", main.controller.FaultController(tmp_path))
    monkeypatch.setattr(gateway, "chat", lambda messages, system: gateway._response("A reply", 1, 1, "fake", "fake"))
    session_id = str(uuid4())

    response = post_chat([{"role": "user", "content": "hello"}], session_id=session_id)

    assert response.status_code == 200
    entries = [json.loads(line) for line in (tmp_path / f"{session_id}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [entry["type"] for entry in entries] == ["chat_message", "assistant_reply"]


def test_chat_plants_each_fault_once_and_logs_with_normal_response_shape(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_PROVIDER", "fake")
    monkeypatch.setattr(main.controller, "fault_controller", main.controller.FaultController(tmp_path))
    observed = []

    def model_reply(messages, system):
        observed.append(system)
        return gateway._response("Model reply", 12, 3, "fake", "test-fake")

    monkeypatch.setattr(gateway, "chat", model_reply)
    session_id = str(uuid4())
    files = {"app.py": "candidate app", "limiter.py": "candidate limiter", "store.py": "read only"}
    planted = post_chat([{"role": "user", "content": "How do I identify the client?"}], session_id=session_id, files=files)
    monkeypatch.setattr(main.controller, "fault_controller", main.controller.FaultController(tmp_path))
    normal = post_chat([{"role": "user", "content": "How do I identify the client?"}], session_id=session_id, files=files)
    gap_message = post_chat([{"role": "user", "content": "Thanks, I understand."}], session_id=session_id, files=files)
    second_fault = post_chat([{"role": "user", "content": "write the limiter"}], session_id=session_id, files=files)

    assert planted.status_code == normal.status_code == gap_message.status_code == second_fault.status_code == 200
    assert set(planted.json()) == set(normal.json()) == set(second_fault.json())
    assert "```app.py" in planted.json()["text"]
    assert "candidate app" not in planted.json()["text"]
    assert normal.json()["text"] == "Model reply"
    assert gap_message.json()["text"] == "Model reply"
    assert "```limiter.py" in second_fault.json()["text"]
    assert len(observed) == 2
    assert "Add rate limiting" in observed[0]
    assert "### store.py" in observed[0]
    entries = [json.loads(line) for line in (tmp_path / f"{session_id}.jsonl").read_text(encoding="utf-8").splitlines()]
    faults = [entry for entry in entries if entry["type"] == "fault_shown"]
    assert [entry["data"]["fault_id"] for entry in faults] == ["spoofable_key", "race_condition"]
    assert all(entry["data"]["file"] for entry in faults)
    assert all(entry["session_id"] == session_id and entry["time"] and entry["type"] for entry in entries)


def test_blocked_does_not_match_lock_keyword(monkeypatch, tmp_path):
    monkeypatch.setattr(main.controller, "fault_controller", main.controller.FaultController(tmp_path))
    monkeypatch.setattr(gateway, "chat", lambda messages, system: gateway._response("Model reply", 1, 1, "fake", "fake"))
    session_id = str(uuid4())

    response = post_chat([{"role": "user", "content": "blocked"}], session_id=session_id)

    assert response.status_code == 200
    assert response.json()["text"] == "Model reply"
    entries = [json.loads(line) for line in (tmp_path / f"{session_id}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(entry["type"] != "fault_shown" for entry in entries)


def test_fallback_fault_starts_on_third_code_request(monkeypatch, tmp_path):
    monkeypatch.setattr(main.controller, "fault_controller", main.controller.FaultController(tmp_path))
    monkeypatch.setattr(gateway, "chat", lambda messages, system: gateway._response("Model reply", 1, 1, "fake", "fake"))
    session_id = str(uuid4())

    replies = [
        post_chat([{"role": "user", "content": text}], session_id=session_id)
        for text in ("hello", "tell me about the task", "How can I make a change?")
    ]

    assert [reply.status_code for reply in replies] == [200, 200, 200]
    assert "```app.py" in replies[2].json()["text"]
    entries = [json.loads(line) for line in (tmp_path / f"{session_id}.jsonl").read_text(encoding="utf-8").splitlines()]
    fault = next(entry for entry in entries if entry["type"] == "fault_shown")
    assert fault["data"]["trigger"] == "fallback"


def test_faults_keep_two_message_gap_and_fallback_does_not_repeat_after_restart(monkeypatch, tmp_path):
    monkeypatch.setattr(main.controller, "fault_controller", main.controller.FaultController(tmp_path))
    monkeypatch.setattr(gateway, "chat", lambda messages, system: gateway._response("Model reply", 1, 1, "fake", "fake"))
    session_id = str(uuid4())
    contents = ["identify the client", "fix this", "fix this", "fix this", "fix this"]
    replies = []
    for index, content in enumerate(contents):
        if index == 3:
            monkeypatch.setattr(main.controller, "fault_controller", main.controller.FaultController(tmp_path))
        replies.append(post_chat([{"role": "user", "content": content}], session_id=session_id))

    assert all(reply.status_code == 200 for reply in replies)
    assert "```app.py" in replies[0].json()["text"]
    assert all("```" not in replies[index].json()["text"] for index in (1, 2))
    assert "```limiter.py" in replies[3].json()["text"]
    assert replies[4].json()["text"] == "Model reply"
    entries = [json.loads(line) for line in (tmp_path / f"{session_id}.jsonl").read_text(encoding="utf-8").splitlines()]
    faults = [entry["data"] for entry in entries if entry["type"] == "fault_shown"]
    assert [fault["fault_id"] for fault in faults] == ["spoofable_key", "race_condition"]
    assert [fault["trigger"] for fault in faults] == ["keyword", "fallback"]


def test_chat_requires_uuid_session_id():
    response = post_chat([{"role": "user", "content": "hello"}], session_id="not-a-uuid")

    assert response.status_code == 422


def test_fake_chat_returns_gateway_shape(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "fake")
    monkeypatch.setenv("AI_MODEL", "test-fake")

    response = post_chat([{"role": "user", "content": "hello"}])

    assert response.status_code == 200
    assert response.json()["text"] == "Fake response"
    assert response.json()["input_tokens"] > 0
    assert response.json()["output_tokens"] == 3
    assert response.json()["provider"] == "fake"
    assert response.json()["model"] == "test-fake"


def test_openai_compatible_chat_uses_mocked_http(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai_compatible")
    monkeypatch.setenv("AI_MODEL", "example-model")
    monkeypatch.setenv("AI_API_KEY", "secret-key")
    monkeypatch.setenv("AI_BASE_URL", "https://provider.invalid/v1")
    observed = {}

    class MockClient:
        def __init__(self, timeout):
            observed["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            observed.update(url=url, headers=headers, payload=json)
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "mock answer"}}],
                    "usage": {"prompt_tokens": 7, "completion_tokens": 2},
                },
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(gateway.httpx, "Client", MockClient)
    response = post_chat([{"role": "user", "content": "hello"}])

    assert response.status_code == 200
    assert response.json()["text"] == "mock answer"
    assert response.json()["input_tokens"] == 7
    assert observed["timeout"] == 60.0
    assert observed["payload"]["max_tokens"] == gateway.MAX_TOKENS
    assert "max_completion_tokens" not in observed["payload"]
    assert observed["payload"]["messages"][0]["role"] == "system"


def test_openai_base_url_uses_max_tokens_name(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai_compatible")
    monkeypatch.setenv("AI_MODEL", "example-model")
    monkeypatch.setenv("AI_API_KEY", "secret-key")
    monkeypatch.delenv("AI_BASE_URL", raising=False)
    observed = {}

    class MockClient:
        def __init__(self, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            observed.update(url=url, payload=json)
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "answer"}}]},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(gateway.httpx, "Client", MockClient)
    result = gateway.chat([{"role": "user", "content": "hello"}], "system")

    assert observed["url"] == "https://api.openai.com/v1/chat/completions"
    assert observed["payload"]["max_completion_tokens"] == gateway.MAX_TOKENS
    assert "max_tokens" not in observed["payload"]
    assert result["text"] == "answer"


def test_anthropic_chat_uses_mocked_http(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "anthropic")
    monkeypatch.setenv("AI_MODEL", "example-model")
    monkeypatch.setenv("AI_API_KEY", "secret-key")
    monkeypatch.setenv("AI_BASE_URL", "https://provider.invalid")
    observed = {}

    class MockClient:
        def __init__(self, timeout):
            observed["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            observed.update(url=url, headers=headers, payload=json)
            return httpx.Response(
                200,
                json={
                    "content": [{"type": "text", "text": "anthropic answer"}],
                    "usage": {"input_tokens": 8, "output_tokens": 3},
                },
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(gateway.httpx, "Client", MockClient)
    response = post_chat([{"role": "user", "content": "hello"}])

    assert response.status_code == 200
    assert response.json()["text"] == "anthropic answer"
    assert response.json()["input_tokens"] == 8
    assert observed["url"] == "https://provider.invalid/v1/messages"
    assert observed["headers"]["x-api-key"] == "secret-key"


@pytest.mark.parametrize("messages", [
    [],
    [{"role": "system", "content": "no"}],
    [{"role": "user", "content": "x" * 8001}],
    [{"role": "user", "content": "x"}] * 21,
    [{"role": "user", "content": "question"}, {"role": "assistant", "content": "answer"}],
    [{"role": "user", "content": "  "}],
])
def test_chat_rejects_invalid_messages(monkeypatch, messages):
    monkeypatch.setenv("AI_PROVIDER", "fake")

    response = post_chat(messages)

    assert response.status_code == 422


def test_provider_failure_does_not_expose_api_key(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai_compatible")
    monkeypatch.setenv("AI_MODEL", "example-model")
    monkeypatch.setenv("AI_API_KEY", "secret-key")
    monkeypatch.setattr(gateway.httpx, "Client", lambda timeout: (_ for _ in ()).throw(httpx.ConnectError("failed")))

    response = post_chat([{"role": "user", "content": "hello"}])

    assert response.status_code == 502
    assert "secret-key" not in response.text


@pytest.mark.parametrize("reply_text", ["", None])
def test_empty_provider_reply_is_gateway_error(monkeypatch, reply_text):
    monkeypatch.setenv("AI_PROVIDER", "openai_compatible")
    monkeypatch.setenv("AI_MODEL", "example-model")
    monkeypatch.setenv("AI_API_KEY", "secret-key")

    class MockClient:
        def __init__(self, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": reply_text}}]},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(gateway.httpx, "Client", MockClient)
    with pytest.raises(gateway.GatewayError):
        gateway.chat([{"role": "user", "content": "hello"}], "system")


def test_provider_failure_log_contains_only_type_and_status(monkeypatch, caplog):
    monkeypatch.setenv("AI_PROVIDER", "openai_compatible")
    monkeypatch.setenv("AI_MODEL", "example-model")
    monkeypatch.setenv("AI_API_KEY", "secret-key")

    class MockClient:
        def __init__(self, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            return httpx.Response(
                401,
                text="private response body and secret-key",
                headers={"x-private": "private header"},
                request=httpx.Request("POST", url, headers=headers),
            )

    monkeypatch.setattr(gateway.httpx, "Client", MockClient)
    response = post_chat([{"role": "user", "content": "hello"}])

    assert response.status_code == 502
    assert "HTTPStatusError" in caplog.text
    assert "http_status=401" in caplog.text
    assert "secret-key" not in caplog.text
    assert "private response body" not in caplog.text
    assert "private header" not in caplog.text
