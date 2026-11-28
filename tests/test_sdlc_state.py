"""Regression tests for skills/sdlc-run/scripts/sdlc_state.py.

Run: pytest  (or: python -m unittest discover -s tests -v)

The script is the only writer of manifest statuses, so the cases that matter are a gate
passed without its evidence (illegal transition, unresolved BLOCKER, red lint) and a refused
change that still modified the file.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from conftest import ROOT
from test_plan_lint import PLAN, REQUIREMENTS, SERVICE

SCRIPT_DIR = ROOT / "skills" / "sdlc-run" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import sdlc_state  # noqa: E402

MANIFEST = """# Run: demo/20261128-100000

slug: demo
run_id: 20261128-100000
repo_root: {root}
tier: {tier}
ui: {ui}
context_status: {context}
plan_status: {plan}
implementation_status: {impl}

## Drift snapshot
{snapshot}

## Plan metrics
"""

SNAPSHOT = "head: {root} = 0123abcd\nfile: {root}/src/service.py = 4567cdef"

REVIEW_PASS = """# Review planu: demo
## Stan aktualny
werdykt: PASS
| ID | Waga | Status | Źródło | Dowód | Skutek | Najmniejsza poprawka |
|---|---|---|---|---|---|---|
| F-1 | MAJOR | RESOLVED | R1 | x | y | z |
| F-2 | MINOR | OPEN | R1 | x | y | z |
## Otwarte punkty
- [RESOLVED] [MAJOR] F-1: fixed
## Historia
"""


class StateCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.task = Path(tmp.name) / "task"
        (self.repo / "src").mkdir(parents=True)
        self.task.mkdir()
        (self.repo / "src" / "service.py").write_text(SERVICE, encoding="utf-8")

    def manifest(self, tier="standard", ui="false", context="accepted", plan="draft",
                 impl="not-started", snapshot=True) -> None:
        text = MANIFEST.format(
            root=self.repo, tier=tier, ui=ui, context=context, plan=plan, impl=impl,
            snapshot=SNAPSHOT.format(root=self.repo) if snapshot else "",
        )
        (self.task / "_context.md").write_text(text, encoding="utf-8")

    def ready_plan(self, review: str | None = REVIEW_PASS, plan: str = PLAN) -> None:
        self.manifest()
        (self.task / "02-requirements.md").write_text(REQUIREMENTS, encoding="utf-8")
        (self.task / "03-plan.md").write_text(plan, encoding="utf-8")
        if review is not None:
            (self.task / "04-review-plan.md").write_text(review, encoding="utf-8")

    def text(self) -> str:
        return (self.task / "_context.md").read_text(encoding="utf-8")

    def state(self) -> dict[str, str]:
        return sdlc_state.read_state(self.text())

    def assertRefused(self, problems: list[str], fragment: str) -> None:
        self.assertTrue(any(fragment in p for p in problems), problems)


class TestRouting(StateCase):
    CASES = [
        (dict(tier="unconfirmed", context="draft", plan="not-started"), "sdlc-context"),
        (dict(tier="trivial", plan="not-started"), "implement-directly"),
        (dict(tier="trivial", context="draft", plan="not-started"), "implement-directly"),
        (dict(plan="not-started"), "sdlc-plan"),
        (dict(plan="accepted", impl="deferred"), "sdlc-implement"),
        (dict(plan="accepted", impl="in-progress"), "sdlc-implement"),
        (dict(plan="accepted", impl="blocked"), "sdlc-implement"),
        (dict(plan="draft", impl="blocked"), "sdlc-plan"),
        (dict(plan="accepted", impl="completed"), "report"),
        (dict(plan="accepted", impl="not-started"), "procedure-error"),
    ]

    def test_next_stage_follows_the_routing_table(self) -> None:
        for fields, expected in self.CASES:
            with self.subTest(fields=fields):
                self.manifest(**fields)
                self.assertEqual(expected, sdlc_state.describe(self.task)["next_stage"])


class TestTransitions(StateCase):
    def test_illegal_transition_is_refused_and_nothing_is_written(self) -> None:
        self.manifest(plan="not-started")
        before = self.text()
        problems = sdlc_state.apply(self.task, [("plan_status", "accepted")], None)
        self.assertRefused(problems, "not a legal transition")
        self.assertEqual(before, self.text())

    def test_implementation_cannot_start_before_plan_is_accepted(self) -> None:
        self.manifest(plan="draft")
        problems = sdlc_state.apply(self.task, [("implementation_status", "deferred")], None)
        self.assertRefused(problems, "requires plan_status accepted")

    def test_blocked_requires_a_reason(self) -> None:
        self.manifest(plan="accepted", impl="in-progress")
        self.assertRefused(sdlc_state.apply(self.task, [("implementation_status", "blocked")], None), "--reason")
        self.assertEqual([], sdlc_state.apply(self.task, [("implementation_status", "blocked")], "which DB?"))
        self.assertIn("| implementation_status | in-progress -> blocked | which DB?", self.text())

    def test_tier_cannot_change_during_implementation(self) -> None:
        self.manifest(plan="accepted", impl="in-progress")
        self.assertRefused(sdlc_state.apply(self.task, [("tier", "full")], None), "implementation started")

    def test_lowering_to_trivial_after_planning_started_is_refused(self) -> None:
        self.manifest(plan="draft")
        self.assertRefused(sdlc_state.apply(self.task, [("tier", "trivial")], None), "tier trivial has no plan")


class TestReopeningAndLog(StateCase):
    def test_deferred_plan_can_be_reopened_in_one_call(self) -> None:
        self.ready_plan()
        self.assertEqual([], sdlc_state.apply(self.task, TestGateP.GATE_P, None))
        reopen = [("plan_status", "draft"), ("implementation_status", "not-started")]
        self.assertEqual([], sdlc_state.apply(self.task, reopen, "user changes the plan"))
        self.assertEqual("sdlc-plan", sdlc_state.describe(self.task)["next_stage"])

    def test_reopening_without_resetting_implementation_is_refused(self) -> None:
        self.ready_plan()
        sdlc_state.apply(self.task, TestGateP.GATE_P, None)
        problems = sdlc_state.apply(self.task, [("plan_status", "draft")], "x")
        self.assertRefused(problems, "requires plan_status accepted")

    def test_reason_cannot_forge_a_log_line(self) -> None:
        self.manifest(plan="accepted", impl="in-progress")
        forged = "why\n- 2020-01-01T00:00:00Z | implementation_status | blocked -> completed | x"
        self.assertEqual([], sdlc_state.apply(self.task, [("implementation_status", "blocked")], forged))
        entries = [line for line in self.text().splitlines() if line.startswith("- 20")]
        self.assertEqual(1, len(entries), entries)

    def test_entries_stay_inside_the_state_log_section(self) -> None:
        self.manifest(plan="accepted", impl="deferred")
        sdlc_state.apply(self.task, [("implementation_status", "in-progress")], None)
        (self.task / "_context.md").write_text(self.text() + "\n## Implementation metrics\nx: 1\n", encoding="utf-8")
        sdlc_state.apply(self.task, [("implementation_status", "completed")], None)
        text = self.text()
        log = text[text.index("## State log") : text.index("## Implementation metrics")]
        self.assertIn("in-progress -> completed", log)


class TestGateC(StateCase):
    def test_context_acceptance_needs_tier_ui_snapshot_and_requirements(self) -> None:
        self.manifest(tier="unconfirmed", ui="unknown", context="draft", plan="not-started", snapshot=False)
        problems = sdlc_state.apply(self.task, [("context_status", "accepted")], None)
        for fragment in ("tier is unconfirmed", "ui is unknown", "no 'head:' line", "02-requirements.md"):
            self.assertRefused(problems, fragment)

    def test_gate_c_in_one_call(self) -> None:
        self.manifest(tier="unconfirmed", ui="unknown", context="draft", plan="not-started")
        (self.task / "02-requirements.md").write_text(REQUIREMENTS, encoding="utf-8")
        changes = [("tier", "standard"), ("ui", "false"), ("context_status", "accepted")]
        self.assertEqual([], sdlc_state.apply(self.task, changes, None))
        self.assertEqual("accepted", self.state()["context_status"])
        self.assertEqual(3, sdlc_state.describe(self.task)["log_entries"])


class TestGateCRequirements(StateCase):
    def draft_context(self, requirements: str) -> None:
        self.manifest(tier="standard", ui="false", context="draft", plan="not-started")
        (self.task / "02-requirements.md").write_text(requirements, encoding="utf-8")

    def test_ac_without_a_way_to_check_it_blocks_gate_c(self) -> None:
        self.draft_context(REQUIREMENTS.replace("Sprawdzenie: the report page opens.", ""))
        problems = sdlc_state.apply(self.task, [("context_status", "accepted")], None)
        self.assertRefused(problems, "AC-02 has no 'Sprawdzenie:'")

    def test_open_clarification_in_requirements_blocks_gate_c(self) -> None:
        self.draft_context(REQUIREMENTS + "- DEC-03: Retention [NEEDS CLARIFICATION: how long?]\n")
        self.assertRefused(sdlc_state.apply(self.task, [("context_status", "accepted")], None), "NEEDS CLARIFICATION")

    def test_open_clarification_in_context_blocks_gate_c(self) -> None:
        self.draft_context(REQUIREMENTS)
        (self.task / "01-context.md").write_text("fakt [needs clarification: który moduł?]\n", encoding="utf-8")
        self.assertRefused(sdlc_state.apply(self.task, [("context_status", "accepted")], None), "01-context.md")


class TestGateP(StateCase):
    GATE_P = [("plan_status", "accepted"), ("implementation_status", "deferred")]

    def test_reviewed_clean_plan_is_accepted_and_logged(self) -> None:
        self.ready_plan()
        self.assertEqual([], sdlc_state.apply(self.task, self.GATE_P, None))
        self.assertEqual("deferred", self.state()["implementation_status"])
        self.assertEqual("sdlc-implement", sdlc_state.describe(self.task)["next_stage"])

    def test_plan_without_review_is_refused(self) -> None:
        self.ready_plan(review=None)
        self.assertRefused(sdlc_state.apply(self.task, self.GATE_P, None), "never reviewed")

    def test_blocker_accepted_by_user_is_refused(self) -> None:
        self.ready_plan(review=REVIEW_PASS + "- [ACCEPTED-BY-USER] [BLOCKER] F-3: risky\n")
        self.assertRefused(sdlc_state.apply(self.task, self.GATE_P, None), "BLOCKER with status ACCEPTED-BY-USER")

    def test_open_major_in_findings_table_is_refused(self) -> None:
        self.ready_plan(review=REVIEW_PASS.replace("| MAJOR | RESOLVED |", "| MAJOR | OPEN |"))
        self.assertRefused(sdlc_state.apply(self.task, self.GATE_P, None), "MAJOR with status OPEN")

    def test_open_blocker_in_plan_open_points_is_refused(self) -> None:
        self.ready_plan(plan=PLAN + "\n## Otwarte punkty\n- [OPEN] [blocker] Q-1: which table?\n")
        self.assertRefused(sdlc_state.apply(self.task, self.GATE_P, None), "03-plan.md: BLOCKER with status OPEN")

    def test_template_verdict_line_is_not_a_pass(self) -> None:
        self.ready_plan(review=REVIEW_PASS.replace("werdykt: PASS", "werdykt: PASS | FAIL"))
        self.assertRefused(sdlc_state.apply(self.task, self.GATE_P, None), "werdykt: PASS")

    def test_status_with_trailing_text_still_counts_as_open(self) -> None:
        self.ready_plan(review=REVIEW_PASS.replace("| MAJOR | RESOLVED |", "| MAJOR | OPEN (waiting) |"))
        self.assertRefused(sdlc_state.apply(self.task, self.GATE_P, None), "MAJOR with status OPEN")

    def test_failing_verdict_is_refused(self) -> None:
        self.ready_plan(review=REVIEW_PASS.replace("werdykt: PASS", "werdykt: FAIL"))
        self.assertRefused(sdlc_state.apply(self.task, self.GATE_P, None), "werdykt: PASS")

    def test_red_lint_is_refused(self) -> None:
        self.ready_plan(plan=PLAN.replace("src/service.py | MODIFY", "src/missing.py | MODIFY"))
        self.assertRefused(sdlc_state.apply(self.task, self.GATE_P, None), "plan_lint: file-map")

    def test_state_log_does_not_confuse_plan_lint(self) -> None:
        self.ready_plan()
        sdlc_state.apply(self.task, self.GATE_P, None)
        self.assertEqual("deferred", self.state()["implementation_status"])
        self.assertEqual([], sdlc_state._plan_lint_errors(self.task, in_progress=False))


class TestCommandLine(StateCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "sdlc_state.py"), *args],
            capture_output=True, text=True, encoding="utf-8", timeout=60,
        )

    def test_exit_codes(self) -> None:
        self.manifest(plan="not-started")
        self.assertEqual(0, self.run_cli(str(self.task), "show").returncode)
        refused = self.run_cli(str(self.task), "set", "plan_status=accepted")
        self.assertEqual(1, refused.returncode)
        self.assertIn("REFUSED", refused.stdout)
        self.assertEqual(2, self.run_cli(str(self.task), "set", "bogus=1").returncode)
        self.assertEqual(2, self.run_cli(str(self.task / "missing"), "show").returncode)


if __name__ == "__main__":
    unittest.main()
