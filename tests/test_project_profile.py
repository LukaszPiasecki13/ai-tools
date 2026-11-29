"""Tests for skills/onboard-project/scripts/project_profile.py.

The profile is what onboarding writes into CLAUDE.md, so a wrong command here becomes a wrong
command in every later session. The fixture is a small monorepo with one of each stack.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from conftest import ROOT, SCRIPTS

sys.path.insert(0, str(ROOT / "skills" / "onboard-project" / "scripts"))
sys.path.insert(0, str(SCRIPTS))

import install  # noqa: E402
import project_profile  # noqa: E402

FILES = {
    "backend/pyproject.toml": (
        '[project]\nname = "api"\ndependencies = ["fastapi>=0.110", "sqlalchemy"]\n'
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n[tool.ruff]\nline-length = 100\n'
    ),
    "backend/uv.lock": "",
    "backend/alembic.ini": "",
    "backend/tests/test_api.py": "",
    "frontend/package.json": (
        '{"name":"web","scripts":{"dev":"vite","build":"vite build","test":"vitest run","lint":"eslint .",'
        '"test:e2e":"playwright test","postinstall":"x"},'
        '"dependencies":{"react":"^18.3.1"},"devDependencies":{"vitest":"^2.1.0","typescript":"^5.6.0"}}'
    ),
    "frontend/pnpm-lock.yaml": "",
    "frontend/node_modules/dep/package.json": '{"name":"dep"}',
    "firmware/platformio.ini": "[env:esp32dev]\nplatform = espressif32\nboard = esp32dev\n[env:native]\nplatform = native\n",
    "firmware/test/test_main.cpp": "",
    "scripts/deploy.ps1": "",
    "docs/adr/adr-001.md": "",
    ".github/workflows/ci.yml": (
        "name: ci\non: push\njobs:\n  t:\n    steps:\n      - run: uv run pytest -q\n"
        "      - run: |\n          pnpm install\n          pnpm test\n      - uses: actions/checkout@v4\n"
    ),
    "Makefile": "test:\n\tpytest\nlint:\n\truff check .\nVAR := 1\n",
    ".pre-commit-config.yaml": "repos:\n  - repo: x\n    hooks:\n      - id: ruff\n      - id: mypy\n",
}


class Profile(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        for path, content in FILES.items():
            target = cls.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        cls.report = project_profile.profile(cls.root)
        cls.text = project_profile.render(cls.report)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def commands(self, section: str) -> dict[str, str]:
        return {c["kind"]: c["command"] for item in self.report[section] for c in item["commands"]}

    def test_python_project(self):
        (project,) = self.report["python"]
        self.assertEqual((project["path"], project["manager"], project["migrations"]), ("backend", "uv", "alembic"))
        self.assertEqual(project["frameworks"], ["fastapi", "sqlalchemy"])
        commands = self.commands("python")
        self.assertEqual(commands["install"], "cd backend && uv sync")
        self.assertEqual(commands["pytest"], "cd backend && uv run pytest")
        self.assertEqual(commands["ruff"], "cd backend && uv run ruff check .")

    def test_node_package_uses_its_lockfile_and_skips_node_modules(self):
        (package,) = self.report["node"]
        self.assertEqual((package["path"], package["manager"]), ("frontend/package.json", "pnpm"))
        self.assertIn("react", package["frameworks"])
        commands = self.commands("node")
        self.assertEqual(commands["test"], "cd frontend && pnpm test")
        self.assertEqual(commands["test:e2e"], "cd frontend && pnpm test:e2e")
        self.assertNotIn("postinstall", commands)

    def test_platformio_envs(self):
        (project,) = self.report["platformio"]
        self.assertEqual(project["envs"], ["esp32dev", "native"])
        commands = self.commands("platformio")
        self.assertEqual(commands["build"], "cd firmware && pio run -e esp32dev")
        self.assertEqual(commands["test"], "cd firmware && pio test -e native")

    def test_make_ci_and_quality_gates(self):
        self.assertEqual([t["command"] for t in self.report["make"]], ["make test", "make lint"])
        self.assertEqual([s["command"] for s in self.report["ci"]], ["uv run pytest -q", "pnpm install", "pnpm test"])
        self.assertIn("pre-commit hooks: ruff, mypy", self.report["quality_gates"])

    def test_rules_agree_with_the_installer(self):
        self.assertEqual(set(self.report["profiles"]), install.detect(self.root))
        self.assertEqual(self.report["recommended_rules"], install.resolve(install.detect(self.root), []))
        self.assertEqual(project_profile.PROFILE_RULES, install.PROFILES)

    def test_text_report_labels_command_sources(self):
        self.assertIn("[declared in frontend/package.json]", self.text)
        self.assertIn("[derived from", self.text)
        self.assertIn("settings.local.json NOT gitignored", self.text)

    def test_gitlab_script_lists_and_paths_with_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitlab-ci.yml").write_text(
                "test:\n  script:\n    - pytest -q\n    - 'ruff check .'\nbuild:\n  before_script:\n"
                "    - npm ci\n", encoding="utf-8")
            (root / "my app").mkdir()
            (root / "my app" / "package.json").write_text('{"scripts":{"test":"jest"}}', encoding="utf-8")
            report = project_profile.profile(root)
        self.assertEqual([s["command"] for s in report["ci"]], ["pytest -q", "ruff check .", "npm ci"])
        self.assertEqual([c["command"] for c in report["node"][0]["commands"] if c["kind"] == "test"],
                         ["cd 'my app' && npm test"])

    def test_empty_directory_and_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "package.json").write_text("{not json", encoding="utf-8")
            text = project_profile.render(project_profile.profile(Path(tmp)))
        self.assertIn("not valid JSON", text)


if __name__ == "__main__":
    unittest.main()
