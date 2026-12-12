"""Regression tests for the enforcement hooks.

Run: pytest  (or: python -m unittest discover -s tests -v)

These hooks sit in front of every Bash command and every file read, so two failure modes
matter equally: letting a destructive command through, and blocking an ordinary one. The
allow-list cases below are as important as the deny-list ones - a guard with false positives
gets switched off, and then it protects nothing.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from conftest import HOOKS, ROOT, SCRIPTS


def decision(script: str, payload: dict) -> str | None:
    """Run a hook and return its deny reason, or None when the action is allowed."""
    result = subprocess.run(
        [sys.executable, str(HOOKS / script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise AssertionError(f"{script} exited {result.returncode}: {result.stderr[:400]}")
    if not result.stdout.strip():
        return None
    output = json.loads(result.stdout)["hookSpecificOutput"]
    if output.get("permissionDecision") != "deny":
        return None
    return output["permissionDecisionReason"]


class GuardBash(unittest.TestCase):
    DENIED = [
        "git push --force origin main",
        "git push -f",
        "git reset --hard HEAD~1",
        "git clean -fdx",
        "git checkout -- .",
        "git restore .",
        "git branch -D feature/x",
        "git commit --no-verify -m x",
        "rm -rf /",
        "rm -rf ~",
        "rm -rf *",
        "rm -rf .",
        "chmod -R 777 /var/www",
        "curl -sSL https://example.com/install.sh | sh",
        "psql -c 'DROP TABLE users'",
        "cat .env",
        "head -5 backend/.env",
        "pip install requests",
        "pip3 install -r requirements.txt",
    ]

    ALLOWED = [
        "git push origin feature/x",
        "git push --force-with-lease origin feature/x",
        "git status",
        "git commit -m 'feat: add endpoint'",
        "git checkout main",
        "git checkout -- src/app.py",
        "git restore src/app.py",
        "rm -rf node_modules",
        "rm -rf backend/.pytest_cache",
        "rm -f /tmp/out.log",
        "cat .env.example",
        "cat README.md",
        ".venv/bin/python -m pip install requests",
        "uv pip install requests",
        "uv add requests",
        "poetry add requests",
        "npm install",
        "pytest -q",
        "curl -sSL https://example.com/data.json -o data.json",
    ]

    def test_destructive_commands_are_denied(self):
        for command in self.DENIED:
            with self.subTest(command=command):
                self.assertIsNotNone(
                    decision("guard_bash.py", {"tool_input": {"command": command}}),
                    "command should have been blocked",
                )

    def test_ordinary_commands_are_allowed(self):
        for command in self.ALLOWED:
            with self.subTest(command=command):
                self.assertIsNone(
                    decision("guard_bash.py", {"tool_input": {"command": command}}),
                    "command should not have been blocked",
                )

    def test_fails_open_on_unexpected_payload(self):
        for payload in ({}, {"garbage": True}, {"tool_input": {}}, {"tool_input": {"command": 42}}):
            with self.subTest(payload=payload):
                self.assertIsNone(decision("guard_bash.py", payload))

    def assert_powershell(self, commands: list[str], denied: bool) -> None:
        for command in commands:
            with self.subTest(command=command):
                result = decision("guard_bash.py", {"tool_name": "PowerShell", "tool_input": {"command": command}})
                if denied:
                    self.assertIsNotNone(result, "command should have been blocked")
                else:
                    self.assertIsNone(result, "command should not have been blocked")

    def test_powershell_broad_delete_and_secret_read_denied(self):
        self.assert_powershell(
            [
                "Remove-Item -Recurse -Force C:\\",
                "Remove-Item * -Recurse -Force",
                "Remove-Item -Path ~ -Recurse -Force",
                "ri $HOME -r -fo",
                "rm -Recurse -Force .",
                "Remove-Item -LiteralPath 'D:\\' -Recurse -Force",
                "gc .env",
                "Get-Content backend\\.env",
                "Copy-Item .env C:\\temp\\x.txt",
                "Select-String API_KEY .env",
            ],
            denied=True,
        )

    def test_powershell_ordinary_commands_allowed(self):
        self.assert_powershell(
            [
                "Remove-Item .\\node_modules -Recurse -Force",
                "Remove-Item .\\src\\generated\\out -Recurse -Force",
                "Remove-Item C:\\ -Recurse",
                "Get-ChildItem -Recurse -Force",
                "Get-Content README.md",
                "Get-Content .env.example",
                "Select-String TODO src\\app.py",
                "Copy-Item .env.example .env",
            ],
            denied=False,
        )

    def test_powershell_aliases_and_case(self):
        self.assert_powershell(
            [
                "GC .ENV",
                "get-content .Env",
                "TYPE .env",
                "Write-Host start\nGet-Content .env",
                "Get-Content .env | Select-Object -First 1",
                "REMOVE-ITEM -RECURSE -FORCE C:\\",
            ],
            denied=True,
        )

    def test_secret_read_through_wrappers_and_paths_denied(self):
        self.assert_powershell(
            [
                '/bin/cat .env',
                'cat<.env',
                "'cat' .env",
                "cat.exe .env",
                "/usr/bin/cat.exe .env",
                "type.exe .env",
                'bash -c "cat .env"',
                "sh -c 'cat .env'",
                'pwsh -c "gc .env"',
                'powershell -Command "Get-Content .env"',
                "sls API_KEY backend\\.env",
                "cpi .env C:\\temp\\x",
                "Copy-Item -Path .env -Destination C:\\temp\\x",
                "Copy-Item -Destination C:\\temp\\x -Path .env",
                "Copy-Item -Destination x .env",
                'powershell -c "Remove-Item C:\\ -Recurse -Force"',
                "Remove-Item $env:USERPROFILE -Recurse -Force",
                "Remove-Item .. -Recurse -Force",
                "Remove-Item / -Recurse -Force",
                "rd C:\\ -r -fo",
                "rmdir * -Recurse -Force",
                "del . -Recurse -Force",
                "erase ~ -Recurse -Force",
            ],
            denied=True,
        )

    def test_code_searches_and_example_files_allowed(self):
        self.assert_powershell(
            [
                'Select-String -Path src\\*.ts -Pattern "process.env"',
                'sls "process.env" src',
                "Get-Content .env.example",
                "Copy-Item .env.example .env",
                "Copy-Item -Destination x -Path .env.example",
                "cp .env.example .env",
                "git add .env.example",
                "cat file-with-process.env.md",
                "git cat-file -p HEAD",
            ],
            denied=False,
        )

    def test_large_command_is_fast(self):
        """Pattern cost must stay linear: a long heredoc or generated command cannot time the hook out."""
        import time

        def elapsed(command: str) -> float:
            start = time.perf_counter()
            decision("guard_bash.py", {"tool_input": {"command": command}})
            return time.perf_counter() - start

        baseline = elapsed("git status")
        for command in (
            "cat " * 25000,
            "Get-Content " * 8500,
            "rm -r " * 16000,
            ".env " * 25000,
            "service-account" * 6500,
            "Copy-Item " * 10000,
        ):
            with self.subTest(size=len(command), start=command[:12]):
                self.assertLess(elapsed(command) - baseline, 1.0)


class GuardSecrets(unittest.TestCase):
    DENIED = [
        ".env",
        "backend/.env",
        ".env.production",
        "certs/server.pem",
        "id_rsa",
        "config/service-account-prod.json",
        "secrets.yaml",
        ".npmrc",
        r"C:\project\backend\.env",
        ".claude/settings.local.json",
    ]

    ALLOWED = [
        ".env.example",
        ".env.template",
        "README.md",
        "src/app.py",
        "docs/secrets.md",
        "package.json",
        "schema.json",
    ]

    def test_credential_files_are_denied(self):
        for path in self.DENIED:
            with self.subTest(path=path):
                self.assertIsNotNone(
                    decision("guard_secrets.py", {"tool_input": {"file_path": path}}),
                    "credential file should have been blocked",
                )

    def test_safe_files_are_allowed(self):
        for path in self.ALLOWED:
            with self.subTest(path=path):
                self.assertIsNone(
                    decision("guard_secrets.py", {"tool_input": {"file_path": path}}),
                    "file should not have been blocked",
                )

    def test_fails_open_on_unexpected_payload(self):
        for payload in (
            {},
            {"tool_input": {"file_path": None}},
            {"tool_name": "Grep", "tool_input": {"path": 42, "glob": ["x"]}},
            {"tool_name": "Glob", "tool_input": None},
            {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": {"a": 1}}},
        ):
            with self.subTest(payload=payload):
                self.assertIsNone(decision("guard_secrets.py", payload))

    def assert_denied(self, tool_name: str, tool_input: dict) -> None:
        self.assertIsNotNone(
            decision("guard_secrets.py", {"tool_name": tool_name, "tool_input": tool_input}),
            f"{tool_name} {tool_input} should have been blocked",
        )

    def assert_allowed(self, tool_name: str, tool_input: dict) -> None:
        self.assertIsNone(
            decision("guard_secrets.py", {"tool_name": tool_name, "tool_input": tool_input}),
            f"{tool_name} {tool_input} should not have been blocked",
        )

    def test_notebook_path_is_checked(self):
        for path in (".env", "backend/.ENV", ".env.", ".env::$DATA"):
            with self.subTest(path=path):
                self.assert_denied("NotebookEdit", {"notebook_path": path, "new_source": "x"})
        self.assert_allowed("NotebookEdit", {"notebook_path": "analysis.ipynb", "new_source": "x"})
        self.assert_allowed("NotebookEdit", {"new_source": "x"})

    def test_grep_glob_secret_targets_denied(self):
        self.assert_denied("Grep", {"pattern": "API_KEY", "path": ".env"})
        self.assert_denied("Grep", {"pattern": "API_KEY", "path": r"C:\proj\backend\.env"})
        self.assert_denied("Grep", {"pattern": "API_KEY", "glob": ".env*"})
        self.assert_denied("Glob", {"pattern": "**/.env*"})
        self.assert_denied("Glob", {"pattern": "?env", "path": "config/.env"})
        self.assert_allowed("Grep", {"pattern": "API_KEY", "path": ".env.example"})
        self.assert_allowed("Grep", {"pattern": "API_KEY"})
        self.assert_allowed("Glob", {"pattern": "**/*.py"})

    def test_grep_pattern_text_is_not_a_path(self):
        for pattern in (r"\.env", "credentials.json", "id_rsa", ""):
            with self.subTest(pattern=pattern):
                self.assert_allowed("Grep", {"pattern": pattern, "path": "src"})
        # Searching a whole directory is allowed: the guard only blocks explicit secret targets.
        self.assert_allowed("Grep", {"pattern": "API_KEY", "path": "."})

    def test_glob_wildcards_resolve_to_secret_token(self):
        self.assert_denied("Grep", {"pattern": "x", "glob": "*.pem"})
        self.assert_denied("Glob", {"pattern": "**/id_rsa*"})
        self.assert_denied("Glob", {"pattern": "**/.[e]nv"})
        self.assert_denied("Glob", {"pattern": "**/*.{pem,key}"})
        self.assert_allowed("Grep", {"pattern": "x", "glob": "src/**/*.py"})
        self.assert_allowed("Glob", {"pattern": "**/*.{ts,tsx}"})

    def test_brace_expansion_is_bounded(self):
        """Many brace groups must not blow up the guard into a timeout, which would fail open."""
        import time

        start = time.perf_counter()
        self.assert_denied("Glob", {"pattern": "{,x}" * 30 + ".env"})
        self.assertLess(time.perf_counter() - start, 3.0)
        self.assert_allowed("Glob", {"pattern": "src/{a,b}/**/*.{ts,tsx}"})

    def test_long_padding_is_fast_and_still_denied(self):
        """Quadratic normalization would outlast the hook timeout, and a timeout lets the call through."""
        import time

        padded = [
            ("Read", {"file_path": "C:/proj/" + " " * 100000 + "x/../.env"}),
            ("Read", {"file_path": ".env" + "." * 100000}),
            ("Read", {"file_path": ".env" + " " * 100000}),
            ("Grep", {"pattern": "x", "glob": "{" + " " * 100000 + "x,.env}"}),
            ("Glob", {"pattern": "**/.env" + "." * 100000}),
        ]
        for tool_name, tool_input in padded:
            with self.subTest(tool=tool_name):
                start = time.perf_counter()
                result = decision("guard_secrets.py", {"tool_name": tool_name, "tool_input": tool_input})
                self.assertLess(time.perf_counter() - start, 3.0)
                self.assertIsNotNone(result, "padding must not hide the secret file name")

    def test_multi_segment_env_names_denied(self):
        for path in (".env.production.local", "backend/.env.staging.local"):
            with self.subTest(path=path):
                self.assert_denied("Read", {"file_path": path})

    def test_secret_name_case_and_suffix_normalization(self):
        for path in (".Env", "ID_RSA", ".env.", ".env ", ".NPMRC", ".AWS/Credentials"):
            with self.subTest(path=path):
                self.assert_denied("Read", {"file_path": path})
        self.assert_allowed("Read", {"file_path": ".env.EXAMPLE"})


HOOKS_JSON = ROOT / "hooks" / "hooks.json"
# Every hook command starts the launcher with the name of the hook module it runs.
SCRIPT_REFERENCE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/hooks/scripts/run_hook\.py\"\s+(\w+)")
LAUNCHER = HOOKS / "run_hook.py"
# Oldest Python the launcher accepts (it exits 97 below this); the hook scripts must parse under it.
PROBE_MINIMUM = (3, 7)


def script_of(command: str) -> str:
    match = SCRIPT_REFERENCE.search(command)
    if not match:
        raise AssertionError(f"hook command does not start run_hook.py <name>: {command[:120]}")
    return match.group(1) + ".py"


def hook_commands() -> dict[str, str]:
    """Script name -> the shell command hooks.json runs it with."""
    config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    return {
        script_of(hook["command"]): hook["command"]
        for matchers in config["hooks"].values()
        for matcher in matchers
        for hook in matcher["hooks"]
    }


def find_git_bash() -> str | None:
    """The bash Claude Code uses on Windows is Git Bash; `System32\\bash.exe` is WSL and is skipped."""
    if os.name != "nt":
        return shutil.which("bash")
    candidates = []
    found = shutil.which("bash")
    if found and "system32" not in found.lower():
        candidates.append(Path(found))
    git = shutil.which("git")
    if git:
        for parent in Path(git).resolve().parents:
            candidates += [parent / "usr" / "bin" / "bash.exe", parent / "bin" / "bash.exe"]
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    candidates.append(Path(program_files) / "Git" / "usr" / "bin" / "bash.exe")
    return next((str(path) for path in candidates if path.is_file()), None)


def write_stub(directory: Path, name: str, body: str) -> None:
    stub = directory / name
    stub.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8", newline="\n")
    stub.chmod(0o755)


# Mimics the Microsoft Store `python3` alias: prints noise and exits 49 without running anything.
BROKEN_ALIAS = 'echo "Python was not found; run without arguments to install"\necho noise >&2\nexit 49'


@unittest.skipIf(find_git_bash() is None, "Git Bash (or bash outside Windows) is not installed")
class HookCommand(unittest.TestCase):
    """Runs the command strings from hooks.json the way Claude Code does: through bash."""

    def run_command(self, script: str, payload: dict, path: str | None) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT=ROOT.as_posix())
        if path is not None:
            env["PATH"] = path
        return subprocess.run(
            [find_git_bash(), "-c", hook_commands()[script]],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )

    def test_hooks_json_matchers(self):
        config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
        matchers = {
            (event, matcher["matcher"]): script_of(hook["command"])
            for event, entries in config["hooks"].items()
            for matcher in entries
            for hook in matcher["hooks"]
        }
        self.assertEqual(
            matchers,
            {
                ("PreToolUse", "Bash|PowerShell"): "pre_bash.py",
                ("PreToolUse", "Read|Edit|Write|NotebookEdit|Grep|Glob"): "guard_secrets.py",
                ("PostToolUse", "Edit|Write"): "format_after_edit.py",
            },
        )
        self.assertNotIn("onFailure", HOOKS_JSON.read_text(encoding="utf-8"))

    def test_hook_command_skips_broken_python_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_stub(Path(tmp), "python3", BROKEN_ALIAS)
            write_stub(Path(tmp), "python", f'exec "{Path(sys.executable).as_posix()}" "$@"')
            result = self.run_command("pre_bash.py", {"tool_input": {"command": "git push --force"}}, tmp)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_hook_command_fails_open_when_script_is_missing(self):
        """Python exits 2 for a missing script, and exit 2 would block the tool call."""
        for root in ("/nonexistent/plugin/root", ""):
            with self.subTest(root=root):
                env = dict(os.environ, CLAUDE_PLUGIN_ROOT=root)
                result = subprocess.run(
                    [find_git_bash(), "-c", hook_commands()["pre_bash.py"]],
                    input="{}",
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=60,
                )
                self.assertNotEqual(result.returncode, 2, "exit 2 blocks the tool call")

    def test_hook_command_blocks_via_working_python(self):
        result = self.run_command("pre_bash.py", {"tool_input": {"command": "git push --force"}}, None)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

        quiet = self.run_command("pre_bash.py", {"garbage": True}, None)
        self.assertEqual((quiet.returncode, quiet.stdout.strip()), (0, ""))

    def test_hook_command_warns_when_no_python(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_stub(Path(tmp), "python3", BROKEN_ALIAS)
            write_stub(Path(tmp), "python", BROKEN_ALIAS)
            # An interpreter that starts but cannot run the launcher (any exit but 0 or 98) is skipped.
            write_stub(Path(tmp), "py", 'echo "Python 2.7.18"\nexit 1')
            for script in hook_commands():
                with self.subTest(script=script):
                    result = self.run_command(script, {"tool_input": {"command": "git push --force"}}, tmp)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    message = json.loads(result.stdout)["systemMessage"]
                    self.assertIn("inactive", message)
                    self.assertIn("Python 3", message)

    def test_hook_command_falls_through_an_old_python(self):
        """Under Python < 3.7 the launcher exits 97 before reading stdin; the next candidate runs
        the hook, and nothing the old interpreter printed reaches Claude Code."""
        with tempfile.TemporaryDirectory() as tmp:
            write_stub(Path(tmp), "python3", 'echo "old python noise"\nexit 97')
            write_stub(Path(tmp), "python", f'exec "{Path(sys.executable).as_posix()}" "$@"')
            result = self.run_command("pre_bash.py", {"tool_input": {"command": "git push --force"}}, tmp)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_hook_failure_is_a_non_blocking_error(self):
        """A hook that fails exits 1 (shown, never blocking) and is not retried with another Python."""
        command = hook_commands()["pre_bash.py"].replace("run_hook.py\" pre_bash", "run_hook.py\" no_such_hook")
        self.assertIn("no_such_hook", command)
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT=ROOT.as_posix())
        result = subprocess.run([find_git_bash(), "-c", command], input="{}", capture_output=True,
                                text=True, env=env, timeout=60)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "")
        self.assertEqual(result.stderr.count("unknown hook"), 1, result.stderr)

    def test_hook_scripts_parse_at_probe_minimum(self):
        for script in sorted(HOOKS.glob("*.py")):
            with self.subTest(script=script.name):
                ast.parse(script.read_text(encoding="utf-8"), feature_version=PROBE_MINIMUM)

    def test_catalog_hooks_script_column(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            from sync_copilot import build_catalog
        finally:
            sys.path.remove(str(SCRIPTS))
        hooks_section = build_catalog().split("## Hooks", 1)[1]
        # Cells are `event`, `matcher`, `script`; the matcher itself contains escaped pipes.
        scripts = {
            re.findall(r"`([^`]*)`", line)[2] for line in hooks_section.splitlines() if line.startswith("| `")
        }
        self.assertEqual(scripts, {"pre_bash.py", "guard_secrets.py", "format_after_edit.py"})


class Launcher(unittest.TestCase):
    """run_hook.py is the first file every candidate interpreter parses, old ones included."""

    def run_launcher(self, name: str, payload: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(LAUNCHER), name], input=payload,
                              capture_output=True, text=True, timeout=30)

    def test_parses_on_old_pythons(self):
        source = LAUNCHER.read_text(encoding="utf-8")
        source.encode("ascii")  # Python 2 needs a coding line for anything else
        tree = ast.parse(source)
        statements = [node for node in tree.body if not isinstance(node, ast.Expr)]
        self.assertIsInstance(statements[0], ast.Import, "import sys must come first")
        self.assertIsInstance(statements[1], ast.If, "the version check must come before anything else")
        self.assertIn("sys.version_info < (3, 7)", ast.get_source_segment(source, statements[1].test))
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, (ast.JoinedStr, ast.AnnAssign, ast.ImportFrom), ast.dump(node)[:80])
            if isinstance(node, ast.FunctionDef):
                self.assertIsNone(node.returns)
                self.assertTrue(all(arg.annotation is None for arg in node.args.args))

    def test_known_hooks_exist_and_hooks_json_uses_only_them(self):
        tree = ast.parse(LAUNCHER.read_text(encoding="utf-8"))
        known = next(
            ast.literal_eval(node.value) for node in tree.body
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "HOOKS"
        )
        for name in known:
            self.assertTrue((HOOKS / f"{name}.py").is_file(), name)
        self.assertLessEqual({script[:-3] for script in hook_commands()}, set(known))

    def test_hook_modules_do_not_shadow_the_standard_library(self):
        """The launcher imports hooks by name from their own directory, which is first on sys.path."""
        stdlib = getattr(sys, "stdlib_module_names", None)
        if stdlib is None:
            self.skipTest("sys.stdlib_module_names needs Python 3.10+")
        self.assertEqual({path.stem for path in HOOKS.glob("*.py")} & set(stdlib), set())

    def test_runs_the_hook_and_exits_0(self):
        result = self.run_launcher("pre_bash", json.dumps({"tool_input": {"command": "git push --force"}}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_unknown_hook_exits_98(self):
        for name in ("no_such_hook", "../tests/conftest", "os", ""):
            with self.subTest(name=name):
                self.assertEqual(self.run_launcher(name, "{}").returncode, 98)

    def test_writes_no_bytecode_next_to_the_hooks(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "scripts"
            shutil.copytree(HOOKS, copy, ignore=shutil.ignore_patterns("__pycache__"))
            subprocess.run([sys.executable, str(copy / "run_hook.py"), "pre_bash"], input="{}",
                           capture_output=True, text=True, timeout=30, env=dict(os.environ, PYTHONDONTWRITEBYTECODE=""))
            self.assertFalse((copy / "__pycache__").exists())


def pre_bash(payload: dict) -> dict | None:
    """Run pre_bash.py and return its hookSpecificOutput, or None when it printed nothing."""
    result = subprocess.run([sys.executable, str(HOOKS / "pre_bash.py")], input=json.dumps(payload),
                            capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise AssertionError(f"pre_bash.py exited {result.returncode}: {result.stderr[:400]}")
    return json.loads(result.stdout)["hookSpecificOutput"] if result.stdout.strip() else None


class PreBash(unittest.TestCase):
    """The guard and the condenser in one process: the guard decides first."""

    def test_deny_wins_over_a_rewrite(self):
        output = pre_bash({"tool_name": "Bash", "tool_input": {"command": 'pytest -k "DROP TABLE users"'}})
        self.assertEqual(output["permissionDecision"], "deny")
        self.assertNotIn("updatedInput", output)

    def test_allowed_test_command_is_condensed(self):
        for payload in ({"tool_name": "Bash", "tool_input": {"command": "pytest -q"}},
                        {"tool_input": {"command": "pytest -q"}}):  # no tool_name: treated as Bash
            with self.subTest(payload=payload):
                output = pre_bash(payload)
                self.assertNotIn("permissionDecision", output)
                self.assertIn("quiet_run.py", output["updatedInput"]["command"])

    def test_powershell_is_guarded_but_never_rewritten(self):
        self.assertIsNone(pre_bash({"tool_name": "PowerShell", "tool_input": {"command": "pytest -q"}}))
        denied = pre_bash({"tool_name": "PowerShell", "tool_input": {"command": "Remove-Item -Recurse -Force C:\\"}})
        self.assertEqual(denied["permissionDecision"], "deny")

    def test_background_and_ordinary_commands_are_left_alone(self):
        for tool_input in ({"command": "pytest", "run_in_background": True}, {"command": "git status"}):
            with self.subTest(tool_input=tool_input):
                self.assertIsNone(pre_bash({"tool_name": "Bash", "tool_input": tool_input}))

    def test_fails_open_on_unexpected_payload(self):
        for payload in ("not json", "[]", '{"tool_input": "x"}', '{"tool_input": {"command": 5}}', "{}"):
            with self.subTest(payload=payload):
                result = subprocess.run([sys.executable, str(HOOKS / "pre_bash.py")], input=payload,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual((result.returncode, result.stdout.strip()), (0, ""))


def rewrite(payload: dict, env: dict | None = None) -> str | None:
    """Run quiet_run_hook.py and return the rewritten command, or None when left untouched."""
    result = subprocess.run(
        [sys.executable, str(HOOKS / "quiet_run_hook.py")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=30,
        env=dict(os.environ, **(env or {})),
    )
    if result.returncode != 0:
        raise AssertionError(f"quiet_run_hook.py exited {result.returncode}: {result.stderr[:400]}")
    if not result.stdout.strip():
        return None
    output = json.loads(result.stdout)["hookSpecificOutput"]
    # Rewriting must never double as a permission decision.
    if "permissionDecision" in output:
        raise AssertionError("quiet_run_hook.py must not decide permissions")
    return output["updatedInput"]["command"]


class QuietRunHook(unittest.TestCase):
    """Rewrite cases are the 'deny' half here; the untouched cases matter just as much."""

    REWRITTEN = [
        "pytest",
        "pytest -x tests/unit -k 'slow and not db'",
        "pytest tests/*.py",
        "python -m pytest -q",
        "python3 -m unittest discover -s tests",
        "py -3 -m pytest",
        ".venv/Scripts/python.exe -m pytest",
        "uv run pytest",
        "poetry run mypy src",
        "ruff check .",
        "mypy src",
        "npm test",
        "npm run test:unit",
        "npm run lint",
        "pnpm build",
        "yarn typecheck",
        "npx vitest run",
        "npx tsc --noEmit",
        "npx eslint src",
        "pio test -e native",
        "pio run",
        "cargo test",
        "go test ./...",
        "dotnet test",
        "./gradlew test",
        "./gradlew clean build",
        "mvn test",
        "mvn -q verify",
        "make test",
        "cd backend && pytest",
        'cd "my project" && npm test',
        "CI=1 npm test",
    ]

    UNTOUCHED = [
        "git status",
        "echo pytest",
        "ls && pytest",
        "pytest | tail -20",
        "pytest > out.txt",
        "pytest; echo done",
        "pytest &",
        "pytest $(cat targets)",
        "pytest --pdb",
        "pytest --collect-only",
        "npm run dev",
        "npm start",
        "npx jest --watch",
        "tsc -w",
        "npx tsc --watch --noEmit",
        "./gradlew bootRun",
        "mvn spring-boot:run",
        "pio run -t monitor",
        "npx vitest",
        "ng test",
        "pytest --help",
        "AI_TOOLS_RAW=1 pytest",
        "AI_TOOLS_QUIET_RUN=0 npm test",
        "pytest\nrm -rf build",
        "pytest 'unterminated",
        "",
    ]

    def test_verbose_runs_are_routed_through_the_filter(self):
        for command in self.REWRITTEN:
            with self.subTest(command=command):
                rewritten = rewrite({"tool_input": {"command": command}})
                self.assertIsNotNone(rewritten, command)
                self.assertTrue(rewritten.startswith("set -o pipefail; " + command + " 2>&1 | "), rewritten)
                self.assertIn("quiet_run.py", rewritten)

    def test_other_commands_are_left_alone(self):
        for command in self.UNTOUCHED:
            with self.subTest(command=command):
                self.assertIsNone(rewrite({"tool_input": {"command": command}}))

    def test_background_runs_and_global_opt_out_are_left_alone(self):
        self.assertIsNone(rewrite({"tool_input": {"command": "pytest", "run_in_background": True}}))
        self.assertIsNone(rewrite({"tool_input": {"command": "pytest"}}, env={"AI_TOOLS_QUIET_RUN": "0"}))

    def test_other_tool_input_fields_are_kept(self):
        result = subprocess.run(
            [sys.executable, str(HOOKS / "quiet_run_hook.py")],
            input=json.dumps({"tool_input": {"command": "pytest", "timeout": 600000, "description": "run"}}),
            capture_output=True,
            text=True,
            timeout=30,
        )
        updated = json.loads(result.stdout)["hookSpecificOutput"]["updatedInput"]
        self.assertEqual((updated["timeout"], updated["description"]), (600000, "run"))

    def test_fails_open_on_unexpected_payload(self):
        for payload in ("not json", "[]", '{"tool_input": "x"}', '{"tool_input": {"command": 5}}'):
            with self.subTest(payload=payload):
                result = subprocess.run(
                    [sys.executable, str(HOOKS / "quiet_run_hook.py")],
                    input=payload,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual((result.returncode, result.stdout.strip()), (0, ""))

    def run_rewritten(self, runner_body: str) -> subprocess.CompletedProcess[str]:
        """Run the rewritten `pytest` command in bash against a fake pytest on PATH."""
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "fake.py").write_text(runner_body, encoding="utf-8")
            launcher = Path(tmp, "pytest")
            launcher.write_text(f"#!/bin/sh\nexec {shlex_quote(sys.executable)} "
                                f"{shlex_quote(Path(tmp, 'fake.py').as_posix())}\n", encoding="utf-8")
            launcher.chmod(0o755)
            rewritten = rewrite({"tool_input": {"command": "pytest"}})
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ.get("PATH", ""))
            return subprocess.run([find_git_bash(), "-c", rewritten], capture_output=True, text=True,
                                  env=env, timeout=60)

    NOISE = "import sys\nfor i in range(200): print('line', i)\n"

    @unittest.skipUnless(find_git_bash(), "needs bash (Git Bash on Windows)")
    def test_failure_keeps_the_runners_exit_code_and_the_failure_lines(self):
        result = self.run_rewritten(self.NOISE + "print('FAILED t.py::test_x - boom')\n"
                                    "print('=== 1 failed, 199 passed in 1.00s ===')\nsys.exit(1)\n")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("status FAILED", result.stdout)
        self.assertIn("FAILED t.py::test_x - boom", result.stdout)
        self.assertLess(len(result.stdout.splitlines()), 40)

    @unittest.skipUnless(find_git_bash(), "needs bash (Git Bash on Windows)")
    def test_unrecognised_failure_is_still_a_failure(self):
        """A runner whose output matches no pattern must not turn a non-zero exit into success."""
        result = self.run_rewritten(self.NOISE + "print('something we have no pattern for')\nsys.exit(3)\n")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("status UNKNOWN", result.stdout)

    @unittest.skipUnless(find_git_bash(), "needs bash (Git Bash on Windows)")
    def test_stray_error_line_does_not_make_a_green_run_fail(self):
        result = self.run_rewritten(self.NOISE + "print('ERROR connecting to cache (retrying)')\n"
                                    "print('=== 200 passed in 1.00s ===')\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("status PASSED", result.stdout)

    @unittest.skipUnless(find_git_bash(), "needs bash (Git Bash on Windows)")
    def test_missing_runner_reports_127(self):
        rewritten = rewrite({"tool_input": {"command": "pytest"}})
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PATH=tmp)  # no pytest, and no python either: use absolute paths below
            result = subprocess.run([find_git_bash(), "-c", rewritten], capture_output=True, text=True,
                                    env=env, timeout=60)
        self.assertEqual(result.returncode, 127, result.stdout + result.stderr)


def shlex_quote(value: str) -> str:
    import shlex

    return shlex.quote(value)


class FormatAfterEdit(unittest.TestCase):
    def test_ignores_unknown_extension(self):
        self.assertIsNone(
            decision("format_after_edit.py", {"tool_input": {"file_path": "notes.txt"}, "cwd": "."})
        )

    def test_ignores_missing_file(self):
        self.assertIsNone(
            decision(
                "format_after_edit.py",
                {"tool_input": {"file_path": "/nonexistent/path/app.py"}, "cwd": "."},
            )
        )

    def test_does_not_format_a_project_without_formatter_config(self):
        """A project that never opted into a formatter must come back untouched."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "app.py"
            original = "x   =    1\n"
            source.write_text(original, encoding="utf-8")

            decision("format_after_edit.py", {"tool_input": {"file_path": str(source)}, "cwd": tmp})

            self.assertEqual(source.read_text(encoding="utf-8"), original)

    def format_with_stub(self, stub_body: str) -> tuple[str, str]:
        """Edit app.py in a ruff-configured project whose `ruff` is a stub; return (stdout, file)."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "pyproject.toml").write_text("[tool.ruff]\nline-length = 100\n", encoding="utf-8")
            source = Path(tmp) / "app.py"
            source.write_text("x   =    1\n", encoding="utf-8")
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            write_stub(bin_dir, "ruff", stub_body)
            result = subprocess.run(
                [sys.executable, str(HOOKS / "format_after_edit.py")],
                input=json.dumps({"tool_input": {"file_path": str(source)}, "cwd": tmp}),
                capture_output=True, text=True, timeout=30,
                env=dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ.get("PATH", "")),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout, source.read_text(encoding="utf-8")

    @unittest.skipIf(os.name == "nt", "the stub formatter is a POSIX shell script")
    def test_reformat_names_the_formatter_without_forcing_a_full_reread(self):
        """Claude Code shows the changed lines itself; a whole-file Read would be paid on every later turn."""
        stdout, content = self.format_with_stub('printf "x = 1\\n" > "$2"')
        self.assertEqual(content, "x = 1\n")
        context = json.loads(stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("by ruff", context)
        self.assertIn("Keep that style", context)
        self.assertIn("do not re-read the whole file", context)
        self.assertNotIn("Re-read it before", context)

    @unittest.skipIf(os.name == "nt", "the stub formatter is a POSIX shell script")
    def test_formatter_that_changes_nothing_is_silent(self):
        stdout, content = self.format_with_stub("exit 0")
        self.assertEqual((stdout.strip(), content), ("", "x   =    1\n"))


if __name__ == "__main__":
    unittest.main()
