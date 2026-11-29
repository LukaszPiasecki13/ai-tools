"""Regression tests for hooks/scripts/quiet_run.py, the output condenser.

Two failure modes matter: hiding the line that explains a failure, and reporting a failed run
as passed. Each runner fixture below is trimmed real-world output shape, padded with noise so
it crosses the passthrough threshold.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from conftest import HOOKS

sys.path.insert(0, str(HOOKS))

import quiet_run  # noqa: E402

NOISE = [f"tests/test_mod.py::test_case_{i} PASSED" for i in range(120)]

PYTEST_FAIL = NOISE + [
    "=================================== FAILURES ===================================",
    "________________________________ test_total ____________________________________",
    "",
    "    def test_total():",
    ">       assert total([1, 2]) == 4",
    "E       assert 3 == 4",
    "E        +  where 3 = total([1, 2])",
    "",
    "tests/test_mod.py:12: AssertionError",
    "=========================== short test summary info ============================",
    "FAILED tests/test_mod.py::test_total - assert 3 == 4",
    "======================== 1 failed, 120 passed in 2.31s =========================",
]

PYTEST_PASS = NOISE + ["============================= 120 passed in 1.02s =============================="]

JEST_FAIL = [f"  ✓ renders item {i} (3 ms)" for i in range(80)] + [
    "FAIL src/cart.test.ts",
    "  ● Cart › applies discount",
    "",
    "    expect(received).toBe(expected) // Object.is equality",
    "",
    "    Expected: 90",
    "    Received: 100",
    "",
    "      at Object.<anonymous> (src/cart.test.ts:14:23)",
    "      at Object.<anonymous> (node_modules/jest-circus/build/utils.js:298:28)",
] + [f"  ✓ later suite item {i} (2 ms)" for i in range(40)] + [
    "Test Suites: 1 failed, 4 passed, 5 total",
    "Tests:       1 failed, 80 passed, 81 total",
]

TSC_FAIL = [f"[{i}/200] compiling module {i}" for i in range(60)] + [
    "src/api.ts(10,5): error TS2322: Type 'string' is not assignable to type 'number'.",
    "src/api.ts:22:7 - error TS2304: Cannot find name 'foo'.",
    "Found 2 errors in the same file, starting at: src/api.ts:10",
]

ESLINT_FAIL = [f"/repo/src/file{i}.ts" for i in range(50)] + [
    "/repo/src/app.ts",
    "  12:5  error  'x' is assigned a value but never used  no-unused-vars",
    "",
] + [f"/repo/src/later{i}.ts" for i in range(30)] + [
    "✖ 1 problem (1 error, 0 warnings)",
]

CRASH = [f"collecting module {i}" for i in range(60)] + [
    "Traceback (most recent call last):",
    '  File "/repo/conftest.py", line 3, in <module>',
    "    import missing_dep",
    "ModuleNotFoundError: No module named 'missing_dep'",
]


def run_filter(lines: list[str], env: dict | None = None) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp:
        return subprocess.run(
            [sys.executable, str(HOOKS / "quiet_run.py"), "--label", "fixture run"],
            input="\n".join(lines) + "\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            env=dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp, **(env or {})),
        )


class Passthrough(unittest.TestCase):
    def test_short_output_is_printed_unchanged(self):
        lines = ["collected 3 items", "...", "3 passed in 0.01s"]
        result = run_filter(lines)
        self.assertEqual(result.stdout.splitlines(), lines)
        self.assertEqual(result.returncode, 0)

    def test_short_failing_output_is_unchanged_and_never_changes_the_exit_code(self):
        lines = ["FAILED t.py::test_a - boom", "1 failed in 0.01s"]
        result = run_filter(lines)
        self.assertEqual(result.returncode, 0)  # the runner's status comes from pipefail, not from here
        self.assertEqual(result.stdout.splitlines(), lines)

    def test_threshold_is_configurable(self):
        result = run_filter(PYTEST_PASS, env={"AI_TOOLS_QUIET_LINES": "500"})
        self.assertEqual(len(result.stdout.splitlines()), len(PYTEST_PASS))


class Condensed(unittest.TestCase):
    def assert_condensed(self, lines: list[str], status: str, must_show: list[str]) -> str:
        result = run_filter(lines)
        out = result.stdout
        self.assertIn(f"status {status}", out)
        self.assertEqual(result.returncode, 0)
        for needle in must_show:
            self.assertIn(needle, out)
        self.assertLess(len(out.splitlines()), len(lines) // 2, out)
        self.assertIn("Full log:", out)
        return out

    def test_pytest_failure_keeps_assertion_location_and_summary(self):
        out = self.assert_condensed(PYTEST_FAIL, "FAILED", [
            "FAILED tests/test_mod.py::test_total - assert 3 == 4",
            "E       assert 3 == 4",
            "tests/test_mod.py:12: AssertionError",
            "1 failed, 120 passed",
        ])
        self.assertNotIn("test_case_7 PASSED", out)

    def test_pytest_pass_is_a_few_lines(self):
        out = self.assert_condensed(PYTEST_PASS, "PASSED", ["120 passed in 1.02s"])
        self.assertLess(len(out.splitlines()), 12)

    def test_jest_failure(self):
        out = self.assert_condensed(JEST_FAIL, "FAILED", [
            "● Cart › applies discount", "Expected: 90", "Received: 100", "Tests:       1 failed",
            "src/cart.test.ts:14:23",
        ])
        self.assertNotIn("jest-circus", out)
        self.assertNotIn("later suite item 3 ", out)

    def test_tsc_failure(self):
        self.assert_condensed(TSC_FAIL, "FAILED", ["error TS2322", "error TS2304", "Found 2 errors"])

    def test_eslint_failure(self):
        out = self.assert_condensed(ESLINT_FAIL, "FAILED", ["no-unused-vars", "✖ 1 problem"])
        # The file header is what makes "12:5" actionable.
        self.assertIn("/repo/src/app.ts\n  12:5  error", out)
        self.assertNotIn("/repo/src/file7.ts", out)

    def test_crash_without_summary_is_failed(self):
        self.assert_condensed(CRASH, "FAILED", ["ModuleNotFoundError: No module named 'missing_dep'"])

    def test_full_log_holds_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, str(HOOKS / "quiet_run.py"), "--label", "x"],
                input="\x1b[32m" + "\n".join(PYTEST_FAIL) + "\x1b[0m\n",
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                env=dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp),
            )
            path = result.stdout.split("Full log: ", 1)[1].splitlines()[0].strip()
            logged = Path(path).read_text(encoding="utf-8").splitlines()
        self.assertEqual(logged, PYTEST_FAIL)  # complete, colours stripped


class StatusInference(unittest.TestCase):
    def test_runner_summary_outranks_stray_error_lines(self):
        lines = ["ValueError: expected in this test's log output", "5 passed in 0.10s"]
        self.assertEqual(quiet_run.infer_status(lines), "PASSED")

    def test_stray_error_line_in_a_green_run_stays_passed(self):
        lines = ["ERROR connecting to cache (retrying)", "error: deprecated flag", "== 1 passed in 0.1s =="]
        self.assertEqual(quiet_run.infer_status(lines), "PASSED")

    def test_runner_failure_summary_beats_a_pass_line(self):
        self.assertEqual(quiet_run.infer_status(["ok tests/a.py", "== 1 failed, 4 passed in 0.1s =="]), "FAILED")

    def test_bare_diagnostics_without_a_summary_are_failures(self):
        self.assertEqual(quiet_run.infer_status(["src/a.py:1:1: E501 line too long (101 > 100)"]), "FAILED")
        self.assertEqual(quiet_run.infer_status(["bash: pytest: command not found"]), "FAILED")

    def test_unknown_when_nothing_recognisable(self):
        self.assertEqual(quiet_run.infer_status(["building...", "done"]), "UNKNOWN")

    def test_zero_errors_is_not_a_failure(self):
        self.assertEqual(quiet_run.infer_status(["Found 0 errors. Watching for file changes."]), "UNKNOWN")

    def test_carriage_return_progress_keeps_final_frame(self):
        self.assertEqual(quiet_run.clean("10%\r50%\r100% done\n"), "100% done")


class FailOpen(unittest.TestCase):
    def test_internal_error_prints_raw_output(self):
        lines = ["line one", "line two"]
        original = quiet_run.condense
        buffered: list[str] = []

        def broken(*_args):
            raise RuntimeError("bug")

        quiet_run.condense = broken
        try:
            with tempfile.TemporaryDirectory() as tmp, \
                    unittest.mock.patch.object(quiet_run, "log_directory", return_value=Path(tmp)), \
                    unittest.mock.patch.object(quiet_run, "threshold", return_value=1):
                with self.assertRaises(RuntimeError):
                    quiet_run.run("x", iter(line + "\n" for line in lines), buffered)
        finally:
            quiet_run.condense = original
        self.assertEqual(buffered, lines)  # main() prints this buffer when run() raises


if __name__ == "__main__":
    unittest.main()
