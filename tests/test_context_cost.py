"""Tests for scripts/context_cost.py and its place in scripts/sync_copilot.py.

The cost model's figures are generated, so the checks are: the committed block is current,
the measurement counts what Claude Code actually lists, and the generator can never delete or
mangle the hand-written rest of the document.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from conftest import ROOT, SCRIPTS

sys.path.insert(0, str(SCRIPTS))

import context_cost  # noqa: E402
import sync_copilot  # noqa: E402


class CostModel(unittest.TestCase):
    def test_committed_block_is_current(self):
        expected = context_cost.updated_cost_model()
        self.assertIsNotNone(expected, "docs/COST-MODEL.md lost its GENERATED markers")
        self.assertEqual(context_cost.COST_MODEL.read_text(encoding="utf-8"), expected,
                         "stale cost figures - run: python scripts/sync_copilot.py")

    def test_commands_are_not_always_on(self):
        data = context_cost.measure()
        commands = {c["name"] for c in data["commands"]}
        skills = {s["name"] for s in data["skills"]}
        self.assertFalse(commands & skills, "a component is counted both as command and as skill")
        on_disk = {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}
        self.assertEqual(commands | skills, on_disk)

    def test_tests_and_bytecode_are_not_counted_as_scripts(self):
        paths = [s["path"] for s in context_cost.measure()["scripts"]]
        self.assertIn("skills/commit/scripts/git_context.py", paths)
        self.assertIn("hooks/scripts/quiet_run.py", paths)
        self.assertFalse([p for p in paths if "__pycache__" in p or Path(p).name.startswith("test_")])

    def test_only_the_marked_block_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "COST-MODEL.md"
            doc.write_text(f"intro\n{context_cost.BEGIN}\nold numbers\n{context_cost.END}\noutro\n", encoding="utf-8")
            with mock.patch.object(context_cost, "COST_MODEL", doc):
                updated = context_cost.updated_cost_model()
        self.assertTrue(updated.startswith(f"intro\n{context_cost.BEGIN}"))
        self.assertTrue(updated.endswith(f"{context_cost.END}\noutro\n"))
        self.assertNotIn("old numbers", updated)

    def test_document_without_markers_is_left_alone_by_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "COST-MODEL.md"
            doc.write_text("hand-written only\n", encoding="utf-8")
            with mock.patch.object(context_cost, "COST_MODEL", doc), \
                    mock.patch.object(sync_copilot, "COST_MODEL", doc):
                self.assertNotIn(doc, sync_copilot.build())
                # Listed as existing but not expected would get it deleted as "stale".
                self.assertNotIn(doc, sync_copilot.current())


class MirrorSkipsBytecode(unittest.TestCase):
    def test_build_has_no_cache_files(self):
        # Importing skill scripts in this suite creates __pycache__ next to them.
        cached = [p for p in sync_copilot.build() if "__pycache__" in p.parts or p.suffix == ".pyc"]
        self.assertEqual(cached, [])

    def test_is_cache(self):
        self.assertTrue(sync_copilot.is_cache(Path("skills/x/scripts/__pycache__/a.cpython-313.pyc")))
        self.assertFalse(sync_copilot.is_cache(Path("skills/x/scripts/a.py")))


if __name__ == "__main__":
    unittest.main()
