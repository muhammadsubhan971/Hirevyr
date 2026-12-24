"""Acceptance tests for the sandbox runner."""

import tempfile
import unittest
import subprocess
from pathlib import Path

from runner.run_tests import RunnerError, run_task


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "tasks"
HAS_RATE_LIMITER = (TASKS / "rate_limiter").is_dir()


def docker_available():
    try:
        return subprocess.run(
            ["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False
        ).returncode == 0
    except OSError:
        return False


@unittest.skipUnless(HAS_RATE_LIMITER, "rate_limiter task fixtures are not present")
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
        with tempfile.TemporaryDirectory(prefix="hirevyr-test-", dir=ROOT) as temp_name:
            task = Path(temp_name) / "loop_task"
            (task / "loop").mkdir(parents=True)
            (task / "visible_tests").mkdir()
            (task / "hidden_tests").mkdir()
            (task / "loop" / "submission.py").write_text("while True:\n    pass\n", encoding="utf-8")
            (task / "visible_tests" / "test_loop.py").write_text("import submission\n", encoding="utf-8")
            result = run_task("loop_task", ["loop"], Path(temp_name))
        self.assertEqual(result["status"], "timeout")


class RunnerHardeningTests(unittest.TestCase):
    def test_rejects_blocked_python_import_names(self):
        blocked = (
            "pytest", "_pytest", "pluggy", "iniconfig", "packaging", "sitecustomize", "usercustomize",
        )
        for kind in ("module", "package"):
            for name in blocked:
                with self.subTest(kind=kind, name=name), tempfile.TemporaryDirectory(
                    prefix="hirevyr-name-test-", dir=ROOT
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
        with tempfile.TemporaryDirectory(prefix="hirevyr-collection-test-", dir=ROOT) as temp_name:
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
