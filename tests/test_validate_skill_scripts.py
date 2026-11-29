"""Tests for validate_toolkit.check_skill_scripts: the checks ADR-006 relies on.

Each case builds a throwaway skill tree and points the validator at it, so the real tree
passing (test_validate.py) is not the only evidence the checks can fail.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from conftest import SCRIPTS

sys.path.insert(0, str(SCRIPTS))

import validate_toolkit  # noqa: E402


class SkillScripts(unittest.TestCase):
    def check(self, files: dict[str, str]) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, content in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            (root / "scripts").mkdir(exist_ok=True)
            (root / "hooks" / "scripts").mkdir(parents=True, exist_ok=True)
            report = validate_toolkit.Report()
            with mock.patch.object(validate_toolkit, "ROOT", root):
                validate_toolkit.check_skill_scripts(report)
            return [str(e) for e in report.errors]

    SKILL = "---\nname: demo\ndescription: demo\n---\n\n# Demo\n\n{body}\n"

    def test_missing_referenced_script_is_an_error(self):
        errors = self.check({"skills/demo/SKILL.md": self.SKILL.format(
            body='!`python "${CLAUDE_SKILL_DIR}/scripts/gone.py"`')})
        self.assertEqual(len(errors), 1)
        self.assertIn("scripts/gone.py", errors[0])

    def test_existing_reference_and_sibling_skill_reference_pass(self):
        errors = self.check({
            "skills/demo/SKILL.md": self.SKILL.format(
                body='`${CLAUDE_SKILL_DIR}/scripts/tool.py` and `${CLAUDE_SKILL_DIR}/../other/scripts/o.py`'),
            "skills/demo/scripts/tool.py": "import json\n",
            "skills/other/SKILL.md": self.SKILL.format(body="x"),
            "skills/other/scripts/o.py": "import os\n",
        })
        self.assertEqual(errors, [])

    def test_third_party_import_is_an_error(self):
        errors = self.check({
            "skills/demo/SKILL.md": self.SKILL.format(body="x"),
            "skills/demo/scripts/tool.py": "import requests\n",
        })
        self.assertEqual(len(errors), 1)
        self.assertIn("requests", errors[0])

    def test_toolkit_and_stdlib_imports_pass(self):
        errors = self.check({
            "skills/demo/SKILL.md": self.SKILL.format(body="x"),
            "skills/demo/scripts/tool.py": "import json, re\nfrom pathlib import Path\nimport helper\n",
            "skills/demo/scripts/helper.py": "import sys\n",
        })
        self.assertEqual(errors, [])

    def test_hook_and_toolkit_scripts_are_checked_too(self):
        errors = self.check({
            "skills/demo/SKILL.md": self.SKILL.format(body="x"),
            "hooks/scripts/guard.py": "import yaml\n",
            "scripts/tool.py": "import requests\n",
        })
        self.assertEqual(len(errors), 2, errors)

    def test_nested_script_directories_are_checked(self):
        errors = self.check({
            "skills/demo/SKILL.md": self.SKILL.format(body="x"),
            "skills/demo/helpers/deep/tool.py": "import numpy\n",
        })
        self.assertEqual(len(errors), 1)
        self.assertIn("numpy", errors[0])

    def test_syntax_error_is_reported(self):
        errors = self.check({
            "skills/demo/SKILL.md": self.SKILL.format(body="x"),
            "skills/demo/scripts/tool.py": "def broken(:\n",
        })
        self.assertTrue(any("does not compile" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
