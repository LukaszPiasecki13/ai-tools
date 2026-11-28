"""Regression tests for skills/sdlc-implement/scripts/test_guard.py.

The guard exists for two failures: a test changed after its red run without a recorded
reason, and a pre-existing failing test mistaken for (or hiding) work done by the task.
"""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from conftest import ROOT

SCRIPT = ROOT / "skills" / "sdlc-implement" / "scripts" / "test_guard.py"
sys.path.insert(0, str(SCRIPT.parent))

import test_guard  # noqa: E402


class GuardCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.task = Path(tmp.name) / "task"
        self.repo = Path(tmp.name) / "repo"
        self.task.mkdir()
        (self.repo / "tests").mkdir(parents=True)
        self.test_file = self.repo / "tests" / "test_a.py"
        self.test_file.write_text("def test_a():\n    assert f() == 1\n", encoding="utf-8")

    def run_main(self, *args: str, stdin: str = "") -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(stdin)), redirect_stdout(out):
            code = test_guard.main([str(self.task), *args])
        return code, out.getvalue()


class TestFrozenTests(GuardCase):
    def test_untouched_tests_pass(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        self.assertEqual(0, self.run_main("check")[0])

    def test_weakened_test_is_flagged(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        self.test_file.write_text("def test_a():\n    assert True\n", encoding="utf-8")
        code, out = self.run_main("check")
        self.assertEqual(1, code)
        self.assertIn("test_a.py", out)

    def test_deleted_test_is_flagged(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        self.test_file.unlink()
        code, out = self.run_main("check", "--format", "json")
        self.assertEqual(1, code)
        self.assertIn("deleted", out)

    def test_accepted_change_with_reason_passes_and_is_logged(self) -> None:
        self.run_main("snapshot", str(self.repo / "tests"))
        self.test_file.write_text("def test_a():\n    assert f() == 2\n", encoding="utf-8")
        self.assertEqual(0, self.run_main("accept", str(self.test_file), "--reason", "expected value was wrong")[0])
        code, out = self.run_main("check")
        self.assertEqual(0, code)
        self.assertIn("expected value was wrong", out)

    def test_accept_without_reason_is_refused(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        self.assertEqual(2, self.run_main("accept", str(self.test_file))[0])

    def test_new_test_file_is_not_a_violation(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        (self.repo / "tests" / "test_b.py").write_text("def test_b(): pass\n", encoding="utf-8")
        self.assertEqual(0, self.run_main("check")[0])

    def test_check_without_snapshot_is_unusable_input(self) -> None:
        self.assertEqual(2, self.run_main("check")[0])


class TestGuardCannotBeBypassed(GuardCase):
    def test_resnapshot_of_a_weakened_test_is_refused(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        self.test_file.write_text("def test_a():\n    assert True\n", encoding="utf-8")
        self.assertEqual(2, self.run_main("snapshot", str(self.test_file))[0])
        self.assertEqual(1, self.run_main("check")[0])

    def test_resnapshot_of_unchanged_tests_is_a_noop(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        self.assertEqual(0, self.run_main("snapshot", str(self.test_file))[0])

    def test_accepted_deletion_stops_failing_the_check(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        self.test_file.unlink()
        self.assertEqual(1, self.run_main("check")[0])
        self.assertEqual(0, self.run_main("accept", str(self.test_file), "--reason", "obsolete")[0])
        self.assertEqual(0, self.run_main("check")[0])

    def test_baseline_cannot_be_overwritten_silently(self) -> None:
        self.run_main("baseline", stdin="a\n")
        self.assertEqual(2, self.run_main("baseline", stdin="")[0])
        self.assertEqual(0, self.run_main("baseline", "--force", stdin="b\n")[0])
        self.assertEqual(0, self.run_main("compare", stdin="b\n")[0])


class TestBaseline(GuardCase):
    def test_new_failure_is_separated_from_preexisting_ones(self) -> None:
        self.run_main("baseline", stdin="tests/test_old.py::test_x\ntests/test_old.py::test_y\n")
        code, out = self.run_main(
            "compare", "--format", "json",
            stdin="tests/test_old.py::test_x\ntests/test_new.py::test_z\n",
        )
        self.assertEqual(1, code)
        self.assertIn('"new_failures": [\n    "tests/test_new.py::test_z"', out)
        self.assertIn('"fixed_since_baseline": [\n    "tests/test_old.py::test_y"', out)

    def test_only_preexisting_failures_is_ok(self) -> None:
        self.run_main("baseline", stdin="a\nb\n")
        self.assertEqual(0, self.run_main("compare", stdin="a\n")[0])

    def test_compare_without_baseline_is_unusable_input(self) -> None:
        self.run_main("snapshot", str(self.test_file))
        self.assertEqual(2, self.run_main("compare", stdin="a\n")[0])

    def test_baseline_and_snapshot_share_the_state_file(self) -> None:
        self.run_main("baseline", stdin="a\n")
        self.run_main("snapshot", str(self.test_file))
        self.assertEqual(0, self.run_main("compare", stdin="a\n")[0])


class TestCommandLine(GuardCase):
    def test_script_runs_as_a_program(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.task), "snapshot", str(self.test_file)],
            capture_output=True, text=True, encoding="utf-8", timeout=60,
        )
        self.assertEqual(0, result.returncode, result.stderr)


if __name__ == "__main__":
    unittest.main()
