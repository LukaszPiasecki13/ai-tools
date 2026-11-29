#!/usr/bin/env python3
"""Profile a repository for onboarding: stack, package managers, exact commands, quality gates.

Onboarding used to have the model open a dozen manifests to answer questions a parser answers
exactly: which lockfile is present, which scripts package.json declares, which environments
platformio.ini defines, which commands CI runs. This script reads them and prints one report,
with every fact tied to the file it came from.

Commands are labelled by where they come from:
    declared  the project itself defines it (package.json script, Makefile target, CI step)
    derived   inferred from the tooling present (a pytest config implies `pytest`); verify
              before writing it into CLAUDE.md

Usage:
    python project_profile.py [PATH] [--format text|json]

Stdlib only. Exit code 0 whenever a report was printed (it is injected into a skill before
the model runs); 2 for unusable arguments.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path

SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "env", "dist", "build", "out", "target", ".pio",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".next", ".nuxt", ".angular",
    "coverage", ".tox", ".nox", "vendor", ".gradle", ".idea", ".vscode",
}
MAX_DEPTH = 3

# Mirrors PROFILES in scripts/install.py; tests keep the two in agreement.
PROFILE_RULES = {
    "python": ("python-coding-standards", "error-handling-patterns", "security-checklist"),
    "typescript": ("typescript-coding-standards", "error-handling-patterns", "security-checklist"),
    "powershell": ("powershell-coding-standards", "security-checklist"),
    "embedded": ("cpp-embedded-coding-standards",),
    "adr": ("architecture-decisions",),
    "knowledge-base": ("knowledge-base",),
}
ADR_DIRS = ("docs/adr", "docs/decisions", "docs/business/bdr", "docs/business/adr", "docs/technical/adr")

NODE_LOCKS = (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"), ("bun.lock", "bun"),
              ("package-lock.json", "npm"))
PY_LOCKS = (("uv.lock", "uv"), ("poetry.lock", "poetry"), ("Pipfile.lock", "pipenv"), ("pdm.lock", "pdm"))
INTERESTING_SCRIPTS = ("test", "lint", "typecheck", "type-check", "tsc", "check", "build", "format", "dev",
                       "start", "e2e", "ci")
PY_TOOL_CONFIG = {
    "pytest": ("[tool.pytest.ini_options]", "pytest.ini", "[pytest]"),
    "ruff": ("[tool.ruff", "ruff.toml", ".ruff.toml"),
    "mypy": ("[tool.mypy]", "mypy.ini", ".mypy.ini", "[mypy]"),
    "black": ("[tool.black]",),
    "pyright": ("[tool.pyright]", "pyrightconfig.json"),
}
PY_FRAMEWORKS = ("fastapi", "django", "flask", "litestar", "starlette", "celery", "sqlalchemy", "pydantic")
JS_FRAMEWORKS = (("@angular/core", "angular"), ("next", "next.js"), ("react", "react"), ("vue", "vue"),
                 ("svelte", "svelte"), ("express", "express"), ("@nestjs/core", "nestjs"), ("vite", "vite"),
                 ("vitest", "vitest"), ("jest", "jest"), ("@playwright/test", "playwright"), ("eslint", "eslint"),
                 ("typescript", "typescript"))
QUALITY_FILES = (".pre-commit-config.yaml", ".editorconfig", "eslint.config.js", "eslint.config.mjs",
                 "eslint.config.ts", ".eslintrc", ".eslintrc.js", ".eslintrc.json", ".eslintrc.cjs",
                 ".prettierrc", ".prettierrc.json", "prettier.config.js", "ruff.toml", ".ruff.toml",
                 "mypy.ini", ".clang-format", ".clang-tidy", "PSScriptAnalyzerSettings.psd1")
CI_FILES = (".github/workflows/*.yml", ".github/workflows/*.yaml", ".gitlab-ci.yml", "azure-pipelines.yml",
            "Jenkinsfile", "bitbucket-pipelines.yml")


def walk(root: Path, names: set[str], depth: int = MAX_DEPTH) -> list[Path]:
    """Files named in `names`, at most `depth` directories down, skipping vendored trees."""
    found: list[Path] = []

    def visit(directory: Path, level: int) -> None:
        try:
            entries = sorted(directory.iterdir())
        except OSError:
            return
        for entry in entries:
            if entry.is_dir():
                if level < depth and entry.name not in SKIP_DIRS and not entry.name.startswith("."):
                    visit(entry, level + 1)
            elif entry.name in names or any(entry.match(n) for n in names if "*" in n):
                found.append(entry)

    visit(root, 0)
    return found


def read(path: Path, limit: int = 400_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix() or "."
    except ValueError:
        return path.as_posix()


def prefix_for(directory: Path, root: Path) -> str:
    """`cd <dir> && ` for a package outside the root, so the command is copy-pasteable."""
    where = rel(directory, root)
    return "" if where == "." else f"cd {shlex.quote(where)} && "


# --- node --------------------------------------------------------------------------------------

def node_packages(root: Path) -> list[dict]:
    packages = []
    for manifest in walk(root, {"package.json"}):
        try:
            data = json.loads(read(manifest))
        except json.JSONDecodeError:
            packages.append({"path": rel(manifest, root), "error": "package.json is not valid JSON"})
            continue
        if not isinstance(data, dict):
            continue
        directory = manifest.parent
        manager, lock = "npm", ""
        for probe in [directory, *directory.parents]:
            hit = next(((f, m) for f, m in NODE_LOCKS if (probe / f).exists()), None)
            if hit:
                lock, manager = rel(probe / hit[0], root), hit[1]
                break
            if probe == root:
                break
        declared = str(data.get("packageManager", ""))
        if declared:
            manager = declared.split("@")[0] or manager
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        scripts = data.get("scripts", {}) if isinstance(data.get("scripts"), dict) else {}
        run = {"npm": "npm run", "pnpm": "pnpm", "yarn": "yarn", "bun": "bun run"}.get(manager, f"{manager} run")
        commands = []
        install = {"npm": "npm ci" if lock else "npm install", "pnpm": "pnpm install --frozen-lockfile",
                   "yarn": "yarn install --frozen-lockfile", "bun": "bun install"}.get(manager, f"{manager} install")
        commands.append({"kind": "install", "command": prefix_for(directory, root) + install,
                         "source": "derived from " + (lock or "package.json (no lockfile)")})
        for name, body in scripts.items():
            if name.split(":")[0] in INTERESTING_SCRIPTS:
                invoke = "npm test" if (manager == "npm" and name == "test") else f"{run} {name}"
                commands.append({"kind": name, "command": prefix_for(directory, root) + invoke,
                                 "runs": str(body)[:120], "source": f"declared in {rel(manifest, root)}"})
        packages.append({
            "path": rel(manifest, root),
            "name": data.get("name", ""),
            "manager": manager,
            "lockfile": lock,
            "workspaces": bool(data.get("workspaces")),
            "frameworks": [label for dep, label in JS_FRAMEWORKS if dep in deps],
            "commands": commands,
        })
    return packages


# --- python ------------------------------------------------------------------------------------

def python_projects(root: Path) -> list[dict]:
    projects = []
    manifests = walk(root, {"pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "requirements-dev.txt",
                            "Pipfile"})
    for directory in sorted({m.parent for m in manifests}):
        names = {m.name for m in manifests if m.parent == directory}
        pyproject = read(directory / "pyproject.toml")
        texts = pyproject + "".join(read(directory / n) for n in ("setup.cfg", "pytest.ini", "mypy.ini", "tox.ini"))
        manager = next((m for f, m in PY_LOCKS if (directory / f).exists()), "")
        if not manager and "[tool.poetry]" in pyproject:
            manager = "poetry"
        if not manager and "[tool.uv]" in pyproject:
            manager = "uv"
        manager = manager or "pip"
        tools = [tool for tool, markers in PY_TOOL_CONFIG.items()
                 if any((m in texts) if m.startswith("[") else (directory / m).exists() for m in markers)]
        if not {"pytest"} & set(tools) and (directory / "tests").is_dir():
            tools.append("pytest (tests/ directory, no config)")
        dependency_text = (pyproject + read(directory / "requirements.txt") + read(directory / "Pipfile")).lower()
        frameworks = [f for f in PY_FRAMEWORKS if re.search(rf"(^|[\s\"'\[,]){f}\b", dependency_text, re.M)]
        venv = next((d for d in (".venv", "venv", "env") if (directory / d / "pyvenv.cfg").exists()), "")
        run = {"uv": "uv run ", "poetry": "poetry run ", "pipenv": "pipenv run ", "pdm": "pdm run "}.get(manager, "")
        where = prefix_for(directory, root)
        commands = []
        install = {"uv": "uv sync", "poetry": "poetry install", "pipenv": "pipenv install --dev",
                   "pdm": "pdm install"}.get(manager)
        if not install:
            requirements = "requirements-dev.txt" if "requirements-dev.txt" in names else \
                "requirements.txt" if "requirements.txt" in names else ""
            install = f"python -m pip install -r {requirements}" if requirements else "python -m pip install -e ."
            install += "   (inside the project venv)"
        commands.append({"kind": "install", "command": where + install, "source": f"derived from {manager}"})
        for tool, invocation in (("pytest", "pytest"), ("ruff", "ruff check ."), ("mypy", "mypy ."),
                                 ("black", "black --check ."), ("pyright", "pyright")):
            if any(t.startswith(tool) for t in tools):
                commands.append({"kind": tool, "command": where + run + invocation,
                                 "source": "derived from its configuration"})
        projects.append({
            "path": rel(directory, root),
            "manifests": sorted(names),
            "manager": manager,
            "venv": venv,
            "tools": tools,
            "frameworks": frameworks,
            "migrations": "alembic" if (directory / "alembic.ini").exists() else
                          "django" if list(directory.glob("*/migrations/__init__.py")) else "",
            "commands": commands,
        })
    return projects


# --- firmware, make, ci, quality ----------------------------------------------------------------

def platformio_projects(root: Path) -> list[dict]:
    projects = []
    for ini in walk(root, {"platformio.ini"}):
        text = read(ini)
        envs = re.findall(r"^\[env:([^\]]+)\]", text, re.M)
        where = prefix_for(ini.parent, root)
        commands = [{"kind": "build", "command": f"{where}pio run -e {env}", "source": f"declared in {rel(ini, root)} [env:{env}]"}
                    for env in envs if env != "native"]
        if (ini.parent / "test").is_dir():
            target = "native" if "native" in envs else (envs[0] if envs else "")
            commands.append({"kind": "test", "command": f"{where}pio test" + (f" -e {target}" if target else ""),
                             "source": "derived from the test/ directory"})
        boards = sorted(set(re.findall(r"^\s*board\s*=\s*(\S+)", text, re.M)))
        projects.append({"path": rel(ini, root), "envs": envs, "boards": boards, "commands": commands})
    return projects


def make_targets(root: Path) -> list[dict]:
    targets = []
    for makefile in walk(root, {"Makefile", "makefile", "GNUmakefile"}, depth=1):
        names = re.findall(r"^([A-Za-z][\w-]*)\s*:(?!=)", read(makefile), re.M)
        for name in dict.fromkeys(names):
            if name.split("-")[0] in INTERESTING_SCRIPTS + ("install", "setup", "run", "clean", "fmt"):
                targets.append({"kind": name, "command": prefix_for(makefile.parent, root) + f"make {name}",
                                "source": f"declared in {rel(makefile, root)}"})
    return targets


def ci_commands(root: Path, limit: int = 25) -> list[dict]:
    """Shell steps from CI files: `run:`/`script:` with an inline value, a block scalar or a list."""
    steps: list[dict] = []
    files: list[Path] = []
    for pattern in CI_FILES:
        files.extend(sorted(root.glob(pattern)))
    key = re.compile(r"^(\s*)(?:-\s+)?(?:run|(?:before_|after_)?script):\s*(\|[-+]?|>[-+]?)?\s*(.*)$")
    for path in files:
        lines = read(path).splitlines()
        source = rel(path, root)
        i = 0
        while i < len(lines) and len(steps) < limit:
            match = key.match(lines[i])
            i += 1
            if not match:
                continue
            key_indent = len(match.group(1))
            if match.group(2):  # block scalar: the indented lines that follow
                indent = None
                while i < len(lines):
                    line = lines[i]
                    stripped = line.strip()
                    current = len(line) - len(line.lstrip())
                    if stripped and indent is None:
                        indent = current
                    if stripped and current < (indent or 0):
                        break
                    if stripped and not stripped.startswith("#"):
                        steps.append({"command": stripped[:160], "source": source})
                    i += 1
            elif match.group(3).strip():
                steps.append({"command": match.group(3).strip()[:160], "source": source})
            else:  # GitLab / Bitbucket: `script:` followed by a `- command` list
                while i < len(lines):
                    line = lines[i]
                    item = re.match(r"^(\s*)-\s+(.*)$", line)
                    if not line.strip() or line.strip().startswith("#"):
                        i += 1
                    elif item and len(item.group(1)) >= key_indent:
                        text = item.group(2).strip().strip("\"'")
                        if text:
                            steps.append({"command": text[:160], "source": source})
                        i += 1
                    else:
                        break
    return steps[:limit]


def quality_gates(root: Path) -> list[str]:
    found = [rel(p, root) for p in walk(root, set(QUALITY_FILES), depth=2)]
    precommit = root / ".pre-commit-config.yaml"
    if precommit.exists():
        hooks = re.findall(r"^\s*-\s+id:\s*(\S+)", read(precommit), re.M)
        if hooks:
            found.append("pre-commit hooks: " + ", ".join(dict.fromkeys(hooks)))
    return found


def toolkit_state(root: Path) -> dict:
    claude_md = root / "CLAUDE.md"
    rules_dir = root / ".claude" / "rules"
    return {
        "CLAUDE.md": f"{len(read(claude_md).splitlines())} lines" if claude_md.exists() else "",
        ".claude/settings.json": (root / ".claude" / "settings.json").exists(),
        ".claude/rules": sorted(rel(p, rules_dir) for p in rules_dir.rglob("*.md")) if rules_dir.is_dir() else [],
        ".mcp.json": (root / ".mcp.json").exists(),
        "settings.local.json gitignored": ".claude/settings.local.json" in read(root / ".gitignore")
                                          or "settings.local.json" in read(root / ".gitignore"),
    }


def detect_profiles(root: Path, python: list, node: list, firmware: list) -> dict[str, str]:
    """Profile -> evidence. Same signals as scripts/install.py detect(), plus the evidence."""
    profiles: dict[str, str] = {}
    if python:
        profiles["python"] = python[0]["path"] + "/" + python[0]["manifests"][0]
    if node:
        profiles["typescript"] = node[0]["path"]
    powershell = walk(root, {"*.ps1", "*.psm1"}, depth=6)
    if powershell:
        profiles["powershell"] = rel(powershell[0], root)
    if firmware:
        profiles["embedded"] = firmware[0]["path"]
    adr = next((d for d in ADR_DIRS if (root / d).is_dir()), None)
    if adr:
        profiles["adr"] = adr + "/"
    if (root / "docs" / "00_KNOWLEDGE-MAP.md").is_file():
        profiles["knowledge-base"] = "docs/00_KNOWLEDGE-MAP.md"
    return profiles


def profile(root: Path) -> dict:
    python, node, firmware = python_projects(root), node_packages(root), platformio_projects(root)
    profiles = detect_profiles(root, python, node, firmware)
    rules = sorted({rule for p in profiles for rule in PROFILE_RULES.get(p, ())})
    return {
        "root": root.as_posix(),
        "profiles": profiles,
        "recommended_rules": rules,
        "python": python,
        "node": node,
        "platformio": firmware,
        "make": make_targets(root),
        "ci": ci_commands(root),
        "quality_gates": quality_gates(root),
        "toolkit": toolkit_state(root),
    }


def render(report: dict) -> str:
    out = [f"# project profile: {report['root']}"]
    if report["profiles"]:
        out.append("stack (profile <- evidence): " + ", ".join(f"{p} <- {e}" for p, e in report["profiles"].items()))
    else:
        out.append("stack: nothing recognised - ask the user what the project is")
    out.append("recommended rules: " + (", ".join(report["recommended_rules"]) or "none"))

    def commands(items: list[dict]) -> None:
        for item in items:
            runs = f"   -> {item['runs']}" if item.get("runs") else ""
            out.append(f"    {item['kind']:<10} `{item['command']}`   [{item['source']}]{runs}")

    for project in report["python"]:
        extras = [f"manager {project['manager']}"]
        if project["venv"]:
            extras.append(f"venv {project['venv']}/")
        if project["frameworks"]:
            extras.append("frameworks " + ", ".join(project["frameworks"]))
        if project["migrations"]:
            extras.append(f"migrations {project['migrations']}")
        if project["tools"]:
            extras.append("tools " + ", ".join(project["tools"]))
        out.append(f"python {project['path']} ({', '.join(project['manifests'])}): " + "; ".join(extras))
        commands(project["commands"])
    for package in report["node"]:
        if package.get("error"):
            out.append(f"node {package['path']}: {package['error']}")
            continue
        extras = [f"manager {package['manager']}" + (f" ({package['lockfile']})" if package["lockfile"] else " (no lockfile)")]
        if package["frameworks"]:
            extras.append(", ".join(package["frameworks"]))
        if package["workspaces"]:
            extras.append("workspaces root")
        out.append(f"node {package['path']}: " + "; ".join(extras))
        commands(package["commands"])
    for project in report["platformio"]:
        out.append(f"platformio {project['path']}: envs {', '.join(project['envs']) or '(none)'}; "
                   f"boards {', '.join(project['boards']) or '(none)'}")
        commands(project["commands"])
    if report["make"]:
        out.append("make targets:")
        commands(report["make"])
    if report["ci"]:
        out.append("CI steps (what the project actually runs):")
        out.extend(f"    `{s['command']}`   [{s['source']}]" for s in report["ci"])
    if report["quality_gates"]:
        out.append("quality gates: " + "; ".join(report["quality_gates"]))
    state = report["toolkit"]
    out.append("toolkit state: "
               f"CLAUDE.md {state['CLAUDE.md'] or 'missing'}; "
               f".claude/settings.json {'present' if state['.claude/settings.json'] else 'missing'}; "
               f"rules {len(state['.claude/rules'])}; "
               f".mcp.json {'present' if state['.mcp.json'] else 'missing'}; "
               f"settings.local.json {'gitignored' if state['settings.local.json gitignored'] else 'NOT gitignored'}")
    out.append("`declared` commands come from the project; `derived` ones are inferred - run each before writing it down.")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", default=".")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    target = args.path.strip()
    if target in {"", "$ARGUMENTS", "${ARGUMENTS}"}:  # skill argument left unsubstituted
        target = "."
    root = Path(target).expanduser().resolve()
    if not root.is_dir():
        print(f"# project profile\nerror: {root} is not a directory")
        return 0
    report = profile(root)
    print(json.dumps(report, indent=2) if args.format == "json" else render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
