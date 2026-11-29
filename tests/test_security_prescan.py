"""Tests for skills/security-scan/scripts/security_prescan.py.

Credential-shaped fixtures are assembled at runtime so this file never contains a string a
secret scanner (or GitHub push protection) would mistake for a real key.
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

SCRIPT = ROOT / "skills" / "security-scan" / "scripts" / "security_prescan.py"
sys.path.insert(0, str(SCRIPT.parent))

import security_prescan  # noqa: E402

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}
AWS_KEY = "AK" + "IA" + "Q" * 16
GITHUB_TOKEN = "gh" + "p_" + "a1B2" * 9


def rules(lines: list[str], path: str = "app/service.py") -> list[str]:
    files = {path: list(enumerate(lines, start=1))}
    return [c["rule"] for c in security_prescan.scan(files)]


class Patterns(unittest.TestCase):
    FLAGGED = {
        "secret.aws-access-key": f'key = "{AWS_KEY}"',
        "secret.github-token": f"token: {GITHUB_TOKEN}",
        "secret.private-key": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "secret.connection-string": "DB = 'postgres://app:" + "hunter22@db:5432/app'",
        "secret.assignment": 'api_key = "' + "q8Zr" * 4 + '"',
        "injection.sql-string-built": 'cur.execute(f"SELECT * FROM users WHERE id={uid}")',
        "injection.sql-template": "db.query(`SELECT * FROM t WHERE id = ${req.params.id}`)",
        "injection.shell": "subprocess.run(cmd, shell=True)",
        "injection.code-eval": "result = eval(user_input)",
        "injection.path-from-request": "return send_file(os.path.join(BASE, request.args['name']))",
        "xss.raw-html": "<div dangerouslySetInnerHTML={{ __html: body }} />",
        "deserialize.unsafe": "data = yaml.load(stream)",
        "transport.tls-verify-off": "requests.get(url, verify=False)",
        "crypto.weak-hash": "digest = hashlib.md5(password.encode())",
        "token.browser-storage": "localStorage.setItem('access_token', token)",
        "jwt.verification-off": 'jwt.decode(t, options={"verify_signature": False})',
        "cors.wildcard": 'app.add_middleware(CORSMiddleware, allow_origins=["*"])',
        "config.debug-on": "DEBUG = True",
        "errors.detail-to-client": "raise HTTPException(500, detail=str(e))",
    }

    CLEAN = [
        "cur.execute('SELECT * FROM users WHERE id = %s', (uid,))",
        "subprocess.run(['git', 'status'], check=True)",
        "data = yaml.safe_load(stream)",
        "data = yaml.load(stream, Loader=yaml.SafeLoader)",
        "password = os.environ['DB_PASSWORD']",
        'api_key = "your-api-key-here"',
        'password = "${DB_PASSWORD}"',
        "digest = hashlib.sha256(data).hexdigest()",
        "pattern.exec(text)",
        "requests.get(url, timeout=5)",
        "element.textContent = body",
    ]

    def test_each_rule_fires_on_its_example(self):
        for rule, line in self.FLAGGED.items():
            with self.subTest(rule=rule):
                self.assertIn(rule, rules([line]))

    def test_safe_equivalents_are_not_flagged(self):
        for line in self.CLEAN:
            with self.subTest(line=line):
                self.assertEqual(rules([line]), [])

    def test_placeholder_words_only_exempt_placeholder_values(self):
        self.assertEqual(rules(['client_secret = "Fastest2024Prod!"']), ["secret.assignment"])
        self.assertEqual(rules(['password = "latest-prod-pw1"']), ["secret.assignment"])
        self.assertEqual(rules(['password = "test-password-1"']), [])
        self.assertEqual(rules(['api_key = "your-api-key-here"']), [])

    def test_secret_values_are_masked(self):
        (candidate,) = security_prescan.scan({"a.py": [(3, f'key = "{AWS_KEY}"')]})
        self.assertNotIn(AWS_KEY, candidate["snippet"])
        self.assertIn("(masked)", candidate["snippet"])
        self.assertEqual(candidate["line"], 3)

    def test_test_files_are_marked(self):
        (candidate,) = security_prescan.scan({"tests/test_api.py": [(1, "requests.get(u, verify=False)")]})
        self.assertTrue(candidate["test_file"])


class DiffScope(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        (self.root / "app.py").write_text("import os\n\n\ndef run(cmd):\n    return cmd\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True,
                       env=dict(os.environ, **GIT_ENV))

    def prescan(self, *args: str) -> dict:
        result = subprocess.run([sys.executable, str(SCRIPT), *args, "--format", "json"], cwd=self.root,
                                capture_output=True, text=True, timeout=60, env=dict(os.environ, **GIT_ENV))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_only_added_lines_with_correct_line_numbers(self):
        (self.root / "app.py").write_text(
            "import os\n\n\ndef run(cmd):\n    return os.system(cmd)\n", encoding="utf-8")
        data = self.prescan()
        self.assertEqual([(c["rule"], c["path"], c["line"]) for c in data["candidates"]],
                         [("injection.shell", "app.py", 5)])

    def test_untracked_files_and_manifests_are_included(self):
        (self.root / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
        (self.root / "web.py").write_text("app.run(debug=True)\n", encoding="utf-8")
        data = self.prescan()
        self.assertEqual(data["manifests_changed"], ["requirements.txt"])
        self.assertIn("config.debug-on", [c["rule"] for c in data["candidates"]])

    def test_untracked_file_is_scanned_from_a_subdirectory(self):
        (self.root / "sub").mkdir()
        (self.root / "sub" / "new.py").write_text('password = "' + "Zk9q" * 3 + '"\n', encoding="utf-8")
        result = subprocess.run([sys.executable, str(SCRIPT), "--format", "json"], cwd=self.root / "sub",
                                capture_output=True, text=True, timeout=60, env=dict(os.environ, **GIT_ENV))
        data = json.loads(result.stdout)
        self.assertEqual([(c["rule"], c["path"]) for c in data["candidates"]], [("secret.assignment", "sub/new.py")])

    def test_clean_tree_falls_back_to_last_commit(self):
        (self.root / "app.py").write_text("x = eval(input())\n", encoding="utf-8")
        self.git("commit", "-q", "-am", "change")
        data = self.prescan()
        self.assertIn("last commit", data["scope"])
        self.assertEqual([c["rule"] for c in data["candidates"]], ["injection.code-eval"])

    def test_ref_and_path_scopes(self):
        self.git("checkout", "-q", "-b", "feature")
        (self.root / "app.py").write_text("x = pickle.loads(blob)\n", encoding="utf-8")
        self.git("commit", "-q", "-am", "feature")
        self.assertIn("main...HEAD", self.prescan("main")["scope"])
        self.assertEqual([c["rule"] for c in self.prescan("main")["candidates"]], ["deserialize.unsafe"])
        self.assertEqual([c["rule"] for c in self.prescan("app.py")["candidates"]], ["deserialize.unsafe"])
        self.assertIn("neither a path nor a git ref", self.prescan("no-such-thing")["scope"])


if __name__ == "__main__":
    unittest.main()
