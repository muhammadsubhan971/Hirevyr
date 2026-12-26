"""Acceptance tests for the sandbox runner."""

import tempfile
import unittest
import subprocess
from pathlib import Path
from runner import run_tests

from runner.run_tests import RunnerError, run_task, validate_submission_source


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "tasks"
HAS_RATE_LIMITER = (TASKS / "rate_limiter").is_dir()
_ORIGINAL_RUNNER_ROOT = run_tests.ROOT


def setUpModule():
    run_tests.ROOT = Path(tempfile.gettempdir())


def tearDownModule():
    run_tests.ROOT = _ORIGINAL_RUNNER_ROOT


def docker_available():
    try:
        return subprocess.run(
            ["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False
        ).returncode == 0
    except OSError:
        return False


@unittest.skipUnless(HAS_RATE_LIMITER and docker_available(), "rate_limiter fixtures or Docker daemon are not available")
class RateLimiterAcceptanceTests(unittest.TestCase):
    def assert_result(self, layers, status, passed, failed):
        result = run_task("rate_limiter", layers)
        self.assertEqual((result["status"], result["passed"], result["failed"]), (status, passed, failed))

    def test_starter(self):
        self.assert_result(["starter"], "failed", 3, 4)

    def test_solution(self):
        self.assert_result(["solution"], "passed", 7, 0)

    def test_spoofable_key_fault(self):
        self.assert_result(["solution", "faults/spoofable_key"], "failed", 6, 1)

    def test_race_condition_fault(self):
        self.assert_result(["solution", "faults/race_condition"], "failed", 6, 1)


class TimeoutAcceptanceTest(unittest.TestCase):
    @unittest.skipUnless(docker_available(), "Docker daemon is not available")
    def test_infinite_loop_submission_times_out(self):
        with tempfile.TemporaryDirectory(prefix="hirevyr-test-") as temp_name:
            task = Path(temp_name) / "loop_task"
            (task / "loop").mkdir(parents=True)
            (task / "visible_tests").mkdir()
            (task / "hidden_tests").mkdir()
            (task / "loop" / "submission.py").write_text("while True:\n    pass\n", encoding="utf-8")
            (task / "visible_tests" / "test_loop.py").write_text("import submission\n", encoding="utf-8")
            result = run_task("loop_task", ["loop"], Path(temp_name))
        self.assertEqual(result["status"], "timeout")


class RunnerHardeningTests(unittest.TestCase):
    def test_submission_source_rules(self):
        validate_submission_source("helper_file.py", "VALUE = 1\n")
        for name in ("store.py", "test_bad.py", "conftest.py", "bad-name.py", "pytest.py"):
            with self.subTest(name=name), self.assertRaises(RunnerError):
                validate_submission_source(name, "VALUE = 1\n")
        with self.assertRaises(RunnerError):
            validate_submission_source("helper.py", "from _pytest import config\n")
        with self.assertRaises(RunnerError):
            validate_submission_source("helper.py", "__import__('pytest')\n")
        with self.assertRaises(RunnerError):
            validate_submission_source("helper.py", "x = '" + "é" * 26000 + "'\n")

    def test_run_task_overlays_submitted_files(self):
        with tempfile.TemporaryDirectory(prefix="hirevyr-files-test-") as temp_name:
            task = Path(temp_name) / "overlay_task"
            starter = task / "starter"
            starter.mkdir(parents=True)
            (starter / "app.py").write_text("ORIGINAL = True\n", encoding="utf-8")
            (task / "visible_tests").mkdir()
            (task / "hidden_tests").mkdir()
            observed = {}

            def capture(workspace, output, timeout_s=30, test_filter=None):
                observed["app"] = (workspace / "src" / "app.py").read_text(encoding="utf-8")
                observed["helper"] = (workspace / "src" / "helper.py").read_text(encoding="utf-8")
                return "completed", 0

            from unittest.mock import patch
            from runner import run_tests
            with patch.object(run_tests, "_docker_run", capture):
                result = run_task("overlay_task", ["starter"], Path(temp_name), {"app.py": "SUBMITTED = True\n", "helper.py": "HELPER = 1\n"})

        self.assertEqual(observed, {"app": "SUBMITTED = True\n", "helper": "HELPER = 1\n"})
        self.assertEqual(result["status"], "error")

    def test_rejects_blocked_python_import_names(self):
        blocked = (
            "pytest", "_pytest", "pluggy", "iniconfig", "packaging", "sitecustomize", "usercustomize",
        )
        for kind in ("module", "package"):
            for name in blocked:
                with self.subTest(kind=kind, name=name), tempfile.TemporaryDirectory(
                    prefix="hirevyr-name-test-"
                ) as temp_name:
                    task = Path(temp_name) / "blocked_task"
                    layer = task / "candidate"
                    layer.mkdir(parents=True)
                    source = layer / f"{name}.py" if kind == "module" else layer / name / "__init__.py"
                    source.parent.mkdir(parents=True, exist_ok=True)
                    source.write_text("VALUE = 1\n", encoding="utf-8")
                    (task / "visible_tests").mkdir()
                    (task / "hidden_tests").mkdir()
                    with self.assertRaises(RunnerError):
                        run_task("blocked_task", ["candidate"], Path(temp_name))

    @unittest.skipUnless(docker_available(), "Docker daemon is not available")
    def test_candidate_collection_error_is_failed(self):
        with tempfile.TemporaryDirectory(prefix="hirevyr-collection-test-") as temp_name:
            task = Path(temp_name) / "syntax_task"
            layer = task / "candidate"
            layer.mkdir(parents=True)
            (task / "visible_tests").mkdir()
            (task / "hidden_tests").mkdir()
            (layer / "broken.py").write_text("def unfinished(:\n    pass\n", encoding="utf-8")
            (task / "visible_tests" / "test_broken.py").write_text("import broken\n", encoding="utf-8")
            result = run_task("syntax_task", ["candidate"], Path(temp_name))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["failed"], 1)


if __name__ == "__main__":
    unittest.main()
