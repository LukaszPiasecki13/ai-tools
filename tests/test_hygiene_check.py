"""Regression tests for skills/sdlc-implement/scripts/hygiene_check.py (rule 13 sweep).

A DEC/AC id, a step id or the run's name in a repo file is the leak this script exists
for; ADR/BDR numbers and ordinary words must not be flagged.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from conftest import ROOT

sys.path.insert(0, str(ROOT / "skills" / "sdlc-implement" / "scripts"))

import hygiene_check  # noqa: E402

CONTEXT = "slug: report-limit\nrun_id: 20261128-101500\n"


class HygieneCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.task = self.root / "task"
        self.task.mkdir()
        (self.task / "_context.md").write_text(CONTEXT, encoding="utf-8")

    def sweep(self, content: str, name: str = "service.py") -> list[str]:
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        identity = hygiene_check.run_identity(self.task)
        return [str(hit["kind"]) for hit in hygiene_check.scan([path], identity)]


class TestLeaks(HygieneCase):
    def test_requirement_id_in_a_comment_is_flagged(self) -> None:
        self.assertEqual(["requirement-id"], self.sweep("# implements DEC-03\n"))

    def test_finding_id_is_flagged(self) -> None:
        self.assertIn("finding-id", self.sweep("# fix for F-6\n"))

    def test_run_identity_is_flagged(self) -> None:
        self.assertEqual(["run-identity"], self.sweep("# from report-limit\n"))

    def test_task_dir_reference_is_flagged(self) -> None:
        self.assertIn("task-dir", self.sweep("see .tmp/tasks/x/03-plan.md\n"))

    def test_process_narration_is_flagged(self) -> None:
        self.assertIn("process-phrase", self.sweep("# added per plan\n"))

    def test_session_date_is_flagged(self) -> None:
        self.assertIn("session-date", self.sweep("<!-- verified 2026-11-07 -->\n", "doc.md"))


class TestNoFalsePositives(HygieneCase):
    def test_repo_tracked_identifiers_are_allowed(self) -> None:
        self.assertEqual([], self.sweep("# see ADR-0007 and BDR-0002, ticket PROJ-123\n"))

    def test_data_date_is_allowed(self) -> None:
        self.assertEqual([], self.sweep("certificate_valid_until = '2027-01-01'\n"))

    def test_plain_s_word_is_allowed(self) -> None:
        self.assertEqual([], self.sweep("bucket = 'S3'\nconst S1 = 2\n"))

    def test_binary_and_missing_files_are_skipped(self) -> None:
        self.assertEqual([], hygiene_check.scan([self.root / "missing.py", self.root / "x.png"], []))


class TestMatching(HygieneCase):
    def test_slug_matches_whole_words_only(self) -> None:
        self.assertEqual([], self.sweep("# the report-limiter and xreport-limit are other things\n"))

    def test_run_id_is_reported_once(self) -> None:
        self.assertEqual(["run-identity"], self.sweep("# run 20261128-101500\n"))

    def test_missing_path_is_unusable_input(self) -> None:
        self.assertEqual(2, hygiene_check.main([str(self.task), str(self.root / "typo.py")]))

    def test_directory_is_unusable_input(self) -> None:
        self.assertEqual(2, hygiene_check.main([str(self.task), str(self.root)]))


class TestCommandLine(HygieneCase):
    def test_exit_codes(self) -> None:
        clean = self.root / "clean.py"
        clean.write_text("x = 1\n", encoding="utf-8")
        dirty = self.root / "dirty.py"
        dirty.write_text("# AC-02\n", encoding="utf-8")
        self.assertEqual(0, hygiene_check.main([str(self.task), str(clean)]))
        self.assertEqual(1, hygiene_check.main([str(self.task), str(dirty)]))
        self.assertEqual(2, hygiene_check.main([str(self.root / "nope"), str(clean)]))


if __name__ == "__main__":
    unittest.main()
