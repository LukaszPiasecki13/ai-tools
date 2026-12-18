"""Tests for skills/commit/scripts/git_context.py, the one-call context for the commit skill.

Each test builds a throwaway repository, so the results do not depend on the state of this one.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from conftest import ROOT

SCRIPT = ROOT / "skills" / "commit" / "scripts" / "git_context.py"
GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True,
                              env=dict(os.environ, **GIT_ENV)).stdout

    def write(self, path: str, content: str = "x\n") -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def commit_all(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def context(self, *args: str) -> dict:
        result = subprocess.run([sys.executable, str(SCRIPT), *args, "--format", "json"], cwd=self.root,
                                capture_output=True, text=True, env=dict(os.environ, **GIT_ENV), timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def text(self, *args: str) -> str:
        result = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, capture_output=True,
                                text=True, env=dict(os.environ, **GIT_ENV), timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout


class CommitMode(Repo):
    def test_monorepo_areas_and_split_suggestion(self):
        self.write("backend/pyproject.toml")
        self.write("frontend/package.json", "{}\n")
        self.commit_all("chore: init")
        self.write("backend/app.py")
        self.write("frontend/src/App.tsx")
        report = self.context("commit")
        self.assertEqual(report["areas_detected"], ["backend", "frontend"])
        self.assertEqual(report["areas_touched"], {"backend": 1, "frontend": 1})
        self.assertIn("propose separate commits", self.text("commit"))

    def test_single_package_has_no_area(self):
        self.write("pyproject.toml")
        self.write("src/pkg/core.py")
        self.commit_all("feat: init")
        self.write("src/pkg/core.py", "y\n")
        report = self.context("commit")
        self.assertEqual(report["areas_detected"], [])
        self.assertIn("omit the `<area>/ ` prefix", self.text("commit"))

    def test_credentials_and_build_output_are_flagged(self):
        self.write("README.md")
        self.commit_all("docs: init")
        for path in (".env", "backend/.env.production", "deploy/key.pem", ".claude/settings.local.json",
                     "dist/bundle.js", "node_modules/x/index.js", ".env.example", "src/environment.ts"):
            self.write(path)
        self.git("add", ".env")
        flagged = {item["path"]: item for item in self.context("commit")["do_not_stage"]}
        self.assertTrue(flagged[".env"]["already_staged"])
        for path in ("backend/.env.production", "deploy/key.pem", ".claude/settings.local.json",
                     "dist/bundle.js", "node_modules/x/index.js"):
            self.assertIn(path, flagged)
        self.assertNotIn(".env.example", flagged)
        self.assertNotIn("src/environment.ts", flagged)
        self.assertIn("ALREADY STAGED", self.text("commit"))

    def test_type_hint_and_staged_diff(self):
        self.write("src/app.py")
        self.commit_all("feat: init")
        self.write("docs/guide.md", "new guide\n")
        self.git("add", "docs/guide.md")
        report = self.context("commit")
        self.assertTrue(report["type_hint"].startswith("docs"))
        self.assertEqual(report["diff_of"], "staged")
        self.assertIn("+new guide", report["diff"]["lines"])

    def test_requirements_only_change_is_build_not_docs(self):
        self.write("src/app.py")
        self.write("backend/requirements.txt", "flask==3.0.0\n")
        self.commit_all("chore: init")
        self.write("backend/requirements.txt", "flask==3.0.1\n")
        self.assertTrue(self.context("commit")["type_hint"].startswith("build"))

    def test_works_from_a_subdirectory(self):
        self.write("a.txt")
        self.commit_all("chore: init")
        self.write("sub/.env", "TOKEN=x\n")
        self.write("sub/new.py", "x = 1\n")
        result = subprocess.run([sys.executable, str(SCRIPT), "commit", "--format", "json"], cwd=self.root / "sub",
                                capture_output=True, text=True, env=dict(os.environ, **GIT_ENV), timeout=60)
        report = json.loads(result.stdout)
        self.assertEqual([i["path"] for i in report["do_not_stage"]], ["sub/.env"])
        self.assertEqual(sorted(i["path"] for i in report["untracked"]), ["sub/.env", "sub/new.py"])

    def test_diff_is_capped(self):
        self.write("a.txt")
        self.commit_all("chore: init")
        self.write("a.txt", "".join(f"line {i}\n" for i in range(500)))
        report = self.context("commit", "--max-diff-lines", "20")
        self.assertEqual(len(report["diff"]["lines"]), 20)
        self.assertTrue(report["diff"]["truncated"])

    def test_clean_tree_and_empty_repo(self):
        self.assertIn("working tree clean", self.text("commit"))
        self.write("a.txt")
        self.commit_all("chore: init")
        self.assertIn("working tree clean", self.text("commit"))


class OutsideARepo(unittest.TestCase):
    def test_reports_instead_of_failing(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, str(SCRIPT), "commit"], cwd=tmp, capture_output=True,
                                    text=True, env=dict(os.environ, GIT_CEILING_DIRECTORIES=tmp), timeout=60)
        self.assertEqual(result.returncode, 0)
        self.assertIn("not a git repository", result.stdout)


if __name__ == "__main__":
    unittest.main()
