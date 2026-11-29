"""Tests for skills/token-audit/scripts/transcript_audit.py.

Transcripts are synthetic JSON lines in the shape Claude Code writes: assistant entries carry
`message.id`, `message.usage` and `tool_use` blocks (one entry per content block, so usage
repeats and must be counted once per message id); user entries carry `tool_result` blocks.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from conftest import ROOT

sys.path.insert(0, str(ROOT / "skills" / "token-audit" / "scripts"))

import transcript_audit as audit  # noqa: E402

STAMP = "2099-01-01T00:00:00.000Z"  # far future: never filtered out by --days


class Transcript:
    def __init__(self) -> None:
        self.lines: list[dict] = []
        self.counter = 0

    def call(self, name: str, tool_input: dict, result: str, error: bool = False) -> "Transcript":
        self.counter += 1
        message_id, tool_id = f"msg_{self.counter}", f"tool_{self.counter}"
        usage = {"input_tokens": 1, "output_tokens": 10, "cache_read_input_tokens": 1000,
                 "cache_creation_input_tokens": 100}
        # Claude Code writes a thinking block and a tool_use block as two entries of one message.
        for block in ({"type": "thinking", "thinking": ""},
                      {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}):
            self.lines.append({"type": "assistant", "timestamp": STAMP,
                               "message": {"id": message_id, "usage": usage, "content": [block]}})
        self.lines.append({"type": "user", "timestamp": STAMP, "message": {"content": [
            {"type": "tool_result", "tool_use_id": tool_id, "content": result, "is_error": error}]}})
        return self

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(line) for line in self.lines) + "\nnot json\n", encoding="utf-8")


def commit_routine(t: Transcript) -> Transcript:
    return (t.call("Bash", {"command": "git status --short"}, "M a.py")
             .call("Bash", {"command": "git diff --cached"}, "diff " * 50)
             .call("Bash", {"command": "git log --oneline -10"}, "abc fix"))


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        for i in range(3):
            t = commit_routine(Transcript())
            t.call("Bash", {"command": "cd backend && python -m pytest -v"}, "x" * 40_000)
            t.call("Read", {"file_path": "/repo/src/app/service.py"}, "code " * 100)
            t.call("Read", {"file_path": "/repo/src/app/service.py"}, "code " * 100)
            t.call("Skill", {"skill": "ai-tools:commit"}, "ok")
            t.write(root / "-repo" / f"session-{i}.jsonl")
        Transcript().call("Bash", {"command": "ls"}, "a b").write(root / "-other" / "s.jsonl")
        Transcript().call("Grep", {"pattern": "TODO"}, "hit").write(root / "-repo" / "s0" / "subagents" / "agent-x.jsonl")
        cls.root = root
        files = audit.find_transcripts(root, "repo")
        cls.sessions = [s for s in (audit.parse_session(p, 0.0) for p in files) if s]
        cls.report = audit.analyse(cls.sessions, top=10, min_sessions=3)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_project_filter_and_subagents(self):
        self.assertEqual(self.report["sessions"], 4)  # three sessions plus one subagent, not -other
        self.assertEqual(self.report["subagent_sessions"], 1)

    def test_usage_is_counted_once_per_message(self):
        # 3 sessions x 7 messages + 1 subagent message, each 10 output tokens.
        self.assertEqual(self.report["usage"]["output_tokens"], (3 * 7 + 1) * 10)

    def test_carried_cost_ranks_early_large_output_first(self):
        top = self.report["bash_families"][0]
        self.assertEqual(top["name"], "python -m pytest")
        # 10 000 estimated tokens, re-read on the 3 later turns of each of 3 sessions.
        self.assertEqual(top["tokens"], 3 * 10_000)
        self.assertEqual(top["carried"], 3 * 10_000 * 3)
        self.assertIn("quiet-run", top["note"])

    def test_repeated_reads_are_found_with_a_short_path(self):
        self.assertEqual(self.report["repeated_calls"][0],
                         {"call": "Read …/src/app/service.py", "extra_calls": 3, "sessions": 3})

    def test_recurring_sequence_is_reported_with_its_coverage(self):
        steps = [row["steps"] for row in self.report["recurring_sequences"]]
        self.assertIn(["git status", "git diff", "git log", "python -m pytest"], steps)
        first = self.report["recurring_sequences"][0]
        self.assertEqual(first["steps"][:3], ["git status", "git diff", "git log"])
        self.assertIn("git_context.py", first["note"])
        self.assertIn("quiet-run", first["note"])
        # Shifted copies of the same run are not listed again.
        self.assertLessEqual(len(self.report["recurring_sequences"]), 2, self.report["recurring_sequences"])

    def test_suggestions_and_text_render(self):
        text = audit.render(self.report, "test scope")
        self.assertIn("quiet-run", " ".join(self.report["suggestions"]))
        self.assertIn("ai-tools:commit x3", text)
        self.assertNotIn("x" * 100, text)  # results are measured, never printed

    def test_condensed_results_are_recognised_from_the_result_text(self):
        t = Transcript()
        t.call("Bash", {"command": "pytest"}, "[quiet-run] pytest: output is long; condensing.\n" + "x" * 800)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "-repo" / "s.jsonl"
            t.write(path)
            session = audit.parse_session(path, 0.0)
        report = audit.analyse([session], top=5, min_sessions=3)
        row = report["bash_families"][0]
        self.assertEqual((row["condensed"], row.get("raw_tokens", 0)), (1, 0))
        self.assertEqual(report["suggestions"], [])

    def test_empty_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = audit.analyse([], top=5, min_sessions=3)
            self.assertIn("no transcripts matched", audit.render(report, tmp))


class CommandFamily(unittest.TestCase):
    CASES = {
        "cd x && FOO=1 npm run test:unit -- -t a | tail": "npm run test:unit",
        "C:\\Python312\\python.exe -m pytest -q": "python -m pytest",
        '"C:\\Program Files\\nodejs\\npm.cmd" test': "npm test",
        "py -3 scripts/report.py --all": "python report.py",
        "git -C repo status": "git status",
        "pnpm --filter web test": "pnpm test",
        "for f in *.py; do wc -l $f; done": "(shell loop or conditional)",
        "sudo apt-get install -y jq": "apt-get install",
        "rg -n TODO src": "rg",
    }

    def test_families(self):
        for command, family in self.CASES.items():
            with self.subTest(command=command):
                self.assertEqual(audit.command_family(command), family)


if __name__ == "__main__":
    unittest.main()
