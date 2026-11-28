"""End-to-end scenarios of the sdlc pipeline, driven only by its deterministic scripts.

No LLM runs here. Each scenario walks a task directory through the scripts the way the
skills instruct and asserts the outcome a faulty run would break:
  1. a trivial task is routed to direct implementation, never to a plan
  2. a file changed after Gate C is drift at Gate P and in Phase 1
  3. a plan with an unresolved BLOCKER cannot be accepted, even if the user wants it
  4. a blocked run resumes in sdlc-implement with the reason on record
  5. a plan identifier leaking into repo code is caught by the sweep
  6. a test weakened after its red run is caught, and so is a pre-existing failure
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from conftest import ROOT
from test_plan_lint import PLAN, REQUIREMENTS, SERVICE

for skill, folder in (("sdlc-run", "scripts"), ("sdlc-implement", "scripts"), ("sdlc-plan", "scripts")):
    sys.path.insert(0, str(ROOT / "skills" / skill / folder))

import drift_check  # noqa: E402
import hygiene_check  # noqa: E402
import sdlc_state  # noqa: E402
import test_guard  # noqa: E402

CONTEXT = """# Run: demo/20261128-100000

slug: demo
run_id: 20261128-100000
repo_root: {root}
tier: {tier}
ui: {ui}
context_status: draft
plan_status: not-started
implementation_status: not-started

## Drift snapshot

## Plan metrics
"""

FILE_MAP = """# Kontekst: demo
## Mapa plików
| Ścieżka (bezwzględna) | Rola w zadaniu | Etap |
|---|---|---|
| {root}/src/service.py | punkt wpięcia | impl |
"""

REVIEW = """# Review planu: demo
## Stan aktualny
werdykt: {verdict}
## Otwarte punkty
{points}
"""


class Scenario(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.task = Path(tmp.name) / "task"
        (self.repo / "src").mkdir(parents=True)
        self.task.mkdir()
        self.service = self.repo / "src" / "service.py"
        self.service.write_text(SERVICE, encoding="utf-8")

    def write(self, name: str, text: str) -> None:
        (self.task / name).write_text(text, encoding="utf-8")

    def open_run(self, tier: str = "unconfirmed", ui: str = "unknown") -> None:
        self.write("_context.md", CONTEXT.format(root=self.repo, tier=tier, ui=ui))
        self.write("01-context.md", FILE_MAP.format(root=self.repo))
        self.write("02-requirements.md", REQUIREMENTS)

    def pass_gate_c(self) -> None:
        self.open_run()
        result = drift_check.Result()
        drift_check.snapshot(self.task, result)
        changes = [("tier", "standard"), ("ui", "false"), ("context_status", "accepted")]
        self.assertEqual([], sdlc_state.apply(self.task, changes, None))

    def next_stage(self) -> str:
        return str(sdlc_state.describe(self.task)["next_stage"])


class TestScenarios(Scenario):
    def test_1_trivial_task_is_routed_to_direct_implementation(self) -> None:
        self.open_run()
        self.assertEqual("sdlc-context", self.next_stage())
        self.assertEqual([], sdlc_state.apply(self.task, [("tier", "trivial")], None))
        self.assertEqual("implement-directly", self.next_stage())
        refused = sdlc_state.apply(self.task, [("plan_status", "draft")], None)
        self.assertTrue(any("tier trivial has no plan" in p for p in refused), refused)

    def test_2_change_after_gate_c_is_drift(self) -> None:
        self.pass_gate_c()
        self.write("03-plan.md", PLAN)
        self.service.write_text(SERVICE + "\n# edited elsewhere\n", encoding="utf-8")
        result = drift_check.Result()
        drift_check.check(self.task, result)
        self.assertEqual(1, len(result.drift), result.drift)

    def test_3_unresolved_blocker_cannot_be_accepted(self) -> None:
        self.pass_gate_c()
        self.write("03-plan.md", PLAN)
        self.assertEqual([], sdlc_state.apply(self.task, [("plan_status", "draft")], None))
        self.write("04-review-plan.md", REVIEW.format(verdict="PASS", points="- [ACCEPTED-BY-USER] [BLOCKER] F-1: x"))
        refused = sdlc_state.apply(self.task, [("plan_status", "accepted")], None)
        self.assertTrue(any("BLOCKER with status ACCEPTED-BY-USER" in p for p in refused), refused)
        self.assertEqual("draft", sdlc_state.read_state((self.task / "_context.md").read_text(encoding="utf-8"))["plan_status"])

    def test_4_blocked_run_resumes_in_implement_with_the_reason_on_record(self) -> None:
        self.pass_gate_c()
        self.write("03-plan.md", PLAN)
        self.write("04-review-plan.md", REVIEW.format(verdict="PASS", points="- [RESOLVED] [MAJOR] F-1: fixed"))
        gate_p = [("plan_status", "draft"), ("plan_status", "accepted"), ("implementation_status", "deferred")]
        self.assertEqual([], sdlc_state.apply(self.task, gate_p, None))
        self.assertEqual([], sdlc_state.apply(self.task, [("implementation_status", "in-progress")], None))
        self.assertEqual([], sdlc_state.apply(self.task, [("implementation_status", "blocked")], "which table?"))
        self.assertEqual("sdlc-implement", self.next_stage())
        self.assertEqual([], sdlc_state.apply(self.task, [("implementation_status", "in-progress")], "answered: orders"))
        text = (self.task / "_context.md").read_text(encoding="utf-8")
        self.assertIn("in-progress -> blocked | which table?", text)

    def test_5_plan_id_in_repo_code_is_caught(self) -> None:
        self.open_run()
        self.service.write_text(SERVICE + "# DEC-02: report is a separate module\n", encoding="utf-8")
        hits = hygiene_check.scan([self.service], hygiene_check.run_identity(self.task))
        self.assertEqual(["requirement-id"], [h["kind"] for h in hits])

    def test_6_weakened_test_and_old_failure_are_caught(self) -> None:
        test_file = self.repo / "test_service.py"
        test_file.write_text("def test_run():\n    assert Service().run() == 'x'\n", encoding="utf-8")
        test_guard.snapshot(self.task, [test_file])
        test_guard.baseline(self.task, ["test_old.py::test_flaky"])
        test_file.write_text("def test_run():\n    assert True\n", encoding="utf-8")
        self.assertFalse(test_guard.check(self.task)["ok"])
        verdict = test_guard.compare(self.task, ["test_old.py::test_flaky", "test_service.py::test_run"])
        self.assertEqual(["test_service.py::test_run"], verdict["new_failures"])
        self.assertEqual(["test_old.py::test_flaky"], verdict["preexisting_failures"])


if __name__ == "__main__":
    unittest.main()
