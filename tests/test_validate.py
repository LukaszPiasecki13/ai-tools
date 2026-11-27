"""Validation tests for the toolkit structure.

Run: pytest  (or: python -m unittest discover -s tests -v)

Verifies that all components have correct schemas, manifests, frontmatter,
links, and contain no committed secrets. Runs validate_toolkit.py as a unit test.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from conftest import ROOT, SCRIPTS


class ToolkitValidation(unittest.TestCase):
	"""Toolkit structure and integrity validation."""

	def test_validate_toolkit(self) -> None:
		"""Run validate_toolkit.py and assert no errors or warnings."""
		validator = SCRIPTS / "validate_toolkit.py"

		result = subprocess.run(
			[sys.executable, str(validator)],
			capture_output=True,
			text=True,
			timeout=30,
		)

		# Print output for debugging
		if result.stdout:
			print(result.stdout)
		if result.stderr:
			print(result.stderr, file=sys.stderr)

		self.assertEqual(
			result.returncode,
			0,
			msg="Toolkit validation failed — see output above",
		)

	def test_check_hooks_uses_tempfile_not_fixed_tmp(self) -> None:
		"""Compiling the hook scripts must not depend on a /tmp directory existing (Windows)."""
		sys.path.insert(0, str(SCRIPTS))
		try:
			import validate_toolkit
		finally:
			sys.path.remove(str(SCRIPTS))

		compiled: list[Path] = []

		def fake_compile(file: str, cfile: str | None = None, doraise: bool = False) -> None:
			compiled.append(Path(cfile or ""))

		report = validate_toolkit.Report()
		with mock.patch.object(validate_toolkit.py_compile, "compile", fake_compile):
			validate_toolkit.check_hooks(report)

		self.assertEqual(report.errors, [])
		self.assertTrue(compiled, "no hook script was compiled")
		temp_root = Path(tempfile.gettempdir()).resolve()
		for cfile in compiled:
			self.assertTrue(cfile.resolve().is_relative_to(temp_root), f"{cfile} is outside {temp_root}")

	def test_workflow_runs_kb_tests_and_hard_manifest_check(self) -> None:
		"""CI runs the knowledge-base tests and fails the build on an invalid plugin manifest."""
		workflow = (ROOT / ".github" / "workflows" / "validate-toolkit.yml").read_text(encoding="utf-8")
		self.assertIn("unittest discover -s skills/knowledge-base/scripts", workflow)

		steps = workflow.split("\n      - ")
		manifest_steps = [step for step in steps if "claude plugin validate ." in step]
		self.assertEqual(len(manifest_steps), 1, "expected exactly one step running 'claude plugin validate .'")
		self.assertNotIn("continue-on-error", manifest_steps[0])
		self.assertNotIn("skipping", manifest_steps[0])

	def test_claude_md_documents_fail_open_probe_and_warning(self) -> None:
		"""The authoring rule for hooks states how they fail, find Python, and warn without it."""
		text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
		paragraph = text.split("**Hooks.**", 1)[1].split("\n\n", 1)[0]
		for phrase in ("fail open", "python3, python, py", "systemMessage", "Python 3"):
			with self.subTest(phrase=phrase):
				self.assertIn(phrase, paragraph)
		self.assertNotIn("onFailure", paragraph)


if __name__ == "__main__":
	unittest.main()
