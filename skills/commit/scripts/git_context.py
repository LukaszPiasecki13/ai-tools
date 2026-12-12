#!/usr/bin/env python3
"""Collect everything the commit skill needs from git, in one call (stdlib only).

Committing used to spend several model turns on mechanical work: list the changes, map
them to project areas, spot files that must never be staged. This script does that
deterministically, so the model reads one compact report and spends its tokens on the
message itself.

Usage:
    python git_context.py commit [--max-diff-lines N] [--format text|json]

Exit code is 0 whenever a report was printed, including "not a git repository": the report
is injected into a skill before the model runs, and a non-zero exit there would abort the
command instead of explaining the problem. Exit code 2 means unusable arguments.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MANIFESTS = (
    "package.json", "pyproject.toml", "setup.py", "requirements.txt", "platformio.ini",
    "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts", "composer.json",
)
KNOWN_AREAS = {
    "backend", "frontend", "firmware", "docs", "infra", "mobile", "web", "api", "server",
    "client", "shared", "common", "deploy", "scripts", "tools",
}
NESTED_AREAS = {"apps", "packages", "services", "libs", "modules"}

DO_NOT_STAGE = [
    (re.compile(r"(^|/)\.env($|\.(?!example$|sample$|template$|dist$)[^/]*$)"), "environment file with credentials"),
    (re.compile(r"\.(pem|key|p12|pfx|jks|keystore|ppk)$", re.I), "private key or keystore"),
    (re.compile(r"(^|/)id_(rsa|dsa|ecdsa|ed25519)$"), "SSH private key"),
    (re.compile(r"(^|/)(credentials|secrets?)(\.[\w.-]+)?$", re.I), "credentials file"),
    (re.compile(r"service[-_]?account[^/]*\.json$", re.I), "service-account key"),
    (re.compile(r"(^|/)settings\.local\.json$"), "machine-local settings"),
    (re.compile(r"(^|/)(node_modules|__pycache__|\.venv|venv|\.pytest_cache|\.mypy_cache|\.ruff_cache"
                r"|\.pio|coverage|htmlcov|\.next|\.nuxt|\.angular)/"), "dependency or tool cache"),
    (re.compile(r"(^|/)(dist|build|out|target|bin/(Debug|Release)|obj)/"), "build output"),
    (re.compile(r"\.(pyc|pyo|o|obj|class|so|dll|exe|elf|bin|map)$", re.I), "compiled artifact"),
]
LARGE_FILE_BYTES = 5 * 1024 * 1024

# No `.txt`: requirements.txt and CMakeLists.txt are build files, not documentation.
DOC_FILE = re.compile(r"(^|/)docs?/|\.(md|mdx|rst|adoc)$|(^|/)(README|CHANGELOG|LICENSE)", re.I)
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]+\.py$|_test\.(py|go)$"
                       r"|\.(test|spec)\.[cm]?[jt]sx?$", re.I)
CI_FILE = re.compile(r"(^|/)(\.github/workflows|\.gitlab-ci|azure-pipelines|Jenkinsfile)", re.I)
BUILD_FILE = re.compile(r"(^|/)(package(-lock)?\.json|pnpm-lock\.yaml|yarn\.lock|pyproject\.toml|poetry\.lock"
                        r"|uv\.lock|requirements[^/]*\.txt|Dockerfile|Makefile|platformio\.ini|[^/]+\.csproj)$")

CONVENTIONAL = re.compile(r"^(?:[\w./-]+/ )?(feat|fix|refactor|perf|docs|test|build|ci|chore|style|revert)"
                          r"(\([^)]*\))?!?: ")
AREA_PREFIX = re.compile(r"^[\w.-]+/ ")


def git(*args: str, cwd: Path | None = None) -> tuple[int, str]:
    try:
        result = subprocess.run(
            ["git", "-c", "core.quotepath=false", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd,
        )
    except OSError as exc:
        return 127, str(exc)
    return result.returncode, result.stdout


def repo_root() -> Path | None:
    code, out = git("rev-parse", "--show-toplevel")
    return Path(out.strip()) if code == 0 and out.strip() else None


# --- areas -------------------------------------------------------------------------------------

def detect_layout(root: Path) -> list[str]:
    """Top-level areas when the repository is split into them; empty for a single package."""
    areas = []
    try:
        entries = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return []
    for entry in entries:
        if entry.name in NESTED_AREAS:
            areas.extend(f"{entry.name}/{child.name}" for child in sorted(entry.iterdir()) if child.is_dir())
        elif entry.name in KNOWN_AREAS or any((entry / m).exists() for m in MANIFESTS):
            areas.append(entry.name)
    has_root_manifest = any((root / m).exists() for m in MANIFESTS)
    project_areas = [a for a in areas if a.split("/")[0] not in {"docs", "scripts", "tools"}]
    if len(project_areas) >= 2 or (project_areas and not has_root_manifest):
        return areas
    return []


def area_of(path: str, areas: list[str]) -> str:
    if not areas:
        return ""
    parts = path.split("/")
    if len(parts) >= 3 and parts[0] in NESTED_AREAS:
        return f"{parts[0]}/{parts[1]}"
    return parts[0] if len(parts) > 1 else "(root)"


# --- changes -----------------------------------------------------------------------------------

def status_entries() -> list[dict]:
    code, out = git("status", "--porcelain=v1", "-z", "--untracked-files=all")
    if code != 0:
        return []
    entries, fields, i = [], out.split("\0"), 0
    while i < len(fields):
        field = fields[i]
        i += 1
        if len(field) < 4:
            continue
        x, y, path = field[0], field[1], field[3:]
        if x in "RC":
            i += 1  # the rename source follows as its own field
        entries.append({"x": x, "y": y, "path": path})
    return entries


def numstat(*args: str) -> dict[str, tuple[str, str]]:
    code, out = git("diff", "--numstat", "-M", *args)
    stats = {}
    if code == 0:
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 3:
                path = parts[-1]
                if " => " in path:  # rename: keep the destination
                    path = re.sub(r"\{[^}]* => ([^}]*)\}", r"\1", path).split(" => ")[-1].replace("//", "/")
                stats[path] = (parts[0], parts[1])
    return stats


def do_not_stage(path: str, root: Path) -> str:
    for pattern, reason in DO_NOT_STAGE:
        if pattern.search(path):
            return reason
    try:
        if (root / path).is_file() and (root / path).stat().st_size > LARGE_FILE_BYTES:
            return "file larger than 5 MB"
    except OSError:
        pass
    return ""


def type_hint(paths: list[str]) -> str:
    if not paths:
        return ""
    if all(BUILD_FILE.search(p) for p in paths):
        return "build (only build or dependency files changed)"
    if all(DOC_FILE.search(p) for p in paths):
        return "docs (only documentation changed)"
    if all(TEST_FILE.search(p) for p in paths):
        return "test (only tests changed)"
    if all(CI_FILE.search(p) for p in paths):
        return "ci (only CI configuration changed)"
    return ""


def recent_subjects(count: int = 10) -> list[str]:
    code, out = git("log", f"-{count}", "--format=%s")
    return out.splitlines() if code == 0 else []


def style_of(subjects: list[str]) -> str:
    if not subjects:
        return "no commits yet"
    area = sum(1 for s in subjects if AREA_PREFIX.match(s))
    conventional = sum(1 for s in subjects if CONVENTIONAL.match(s))
    return f"{area}/{len(subjects)} subjects start with an `<area>/ ` prefix, {conventional}/{len(subjects)} are Conventional Commits"


def capped_diff(args: list[str], limit: int) -> dict:
    code, out = git("diff", "-M", *args)
    lines = out.splitlines() if code == 0 else []
    return {"lines": lines[:limit], "total": len(lines), "truncated": len(lines) > limit}


# --- reports -----------------------------------------------------------------------------------

def commit_report(root: Path, max_diff: int) -> dict:
    areas = detect_layout(root)
    entries = status_entries()
    staged_stats, unstaged_stats = numstat("--cached"), numstat()
    report: dict = {"mode": "commit", "branch": current_branch(), "upstream": upstream(),
                    "areas_detected": areas, "staged": [], "unstaged": [], "untracked": [],
                    "do_not_stage": []}
    for entry in entries:
        path = entry["path"]
        item = {"path": path, "area": area_of(path, areas)}
        if entry["x"] == "?":
            report["untracked"].append(item)
        else:
            if entry["x"] not in " ":
                report["staged"].append(dict(item, status=entry["x"], stat=staged_stats.get(path)))
            if entry["y"] not in " ":
                report["unstaged"].append(dict(item, status=entry["y"], stat=unstaged_stats.get(path)))
        reason = do_not_stage(path, root)
        if reason:
            report["do_not_stage"].append({"path": path, "reason": reason,
                                           "already_staged": entry["x"] not in " ?"})

    code, tracked_ignored = git("ls-files", "--full-name", "-ci", "--exclude-standard")
    for path in tracked_ignored.splitlines() if code == 0 else []:
        if any(path == e["path"] for e in entries) and not any(d["path"] == path for d in report["do_not_stage"]):
            report["do_not_stage"].append({"path": path, "reason": "matched by .gitignore", "already_staged": False})

    scope = report["staged"] or report["unstaged"]
    changed = [i["path"] for i in report["staged"]] or \
              [i["path"] for i in report["unstaged"] + report["untracked"]]
    report["areas_touched"] = count_areas(changed, areas)
    report["type_hint"] = type_hint(changed)
    report["recent_subjects"] = recent_subjects()
    report["style"] = style_of(report["recent_subjects"])
    report["diff_of"] = "staged" if report["staged"] else "unstaged"
    report["diff"] = capped_diff(["--cached"] if report["staged"] else [], max_diff) if scope else \
        {"lines": [], "total": 0, "truncated": False}
    return report


def current_branch() -> str:
    code, out = git("branch", "--show-current")
    return out.strip() if code == 0 and out.strip() else "(detached HEAD)"


def upstream() -> str:
    code, out = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if code != 0:
        return ""
    name = out.strip()
    code, counts = git("rev-list", "--left-right", "--count", f"{name}...HEAD")
    if code == 0 and len(counts.split()) == 2:
        behind, ahead = counts.split()
        return f"{name} (ahead {ahead}, behind {behind})"
    return name


def count_areas(paths: list[str], areas: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in paths:
        area = area_of(path, areas)
        if area:
            counts[area] = counts.get(area, 0) + 1
    return counts


def stat_text(stat: tuple[str, str] | None) -> str:
    if not stat:
        return ""
    return " binary" if stat[0] == "-" else f" +{stat[0]} -{stat[1]}"


def render(report: dict) -> str:
    out = [f"# git context ({report['mode']})"]
    branch = f"branch: {report['branch']}"
    if report.get("upstream"):
        branch += f"   upstream: {report['upstream']}"
    out.append(branch)
    areas = report.get("areas_detected") or []
    out.append(f"layout: split into areas ({', '.join(areas)})" if areas else
               "layout: single package - omit the `<area>/ ` prefix")

    def listing(title: str, items: list[dict]) -> None:
        if not items:
            return
        out.append(f"{title} ({len(items)}):")
        for item in items[:60]:
            status = item.get("status", "?")
            area = f"  [{item['area']}]" if item.get("area") else ""
            out.append(f"  {status} {item['path']}{stat_text(item.get('stat'))}{area}")
        if len(items) > 60:
            out.append(f"  ... {len(items) - 60} more")

    listing("staged", report["staged"])
    listing("unstaged", report["unstaged"])
    listing("untracked", report["untracked"])
    if not (report["staged"] or report["unstaged"] or report["untracked"]):
        out.append("working tree clean - nothing to commit")

    touched = report.get("areas_touched") or {}
    if touched:
        line = "areas touched: " + ", ".join(f"{a} ({n})" for a, n in sorted(touched.items()))
        if len(touched) > 1:
            line += " -> more than one area: propose separate commits"
        out.append(line)

    if report.get("do_not_stage"):
        out.append("DO NOT STAGE - stop and tell the user:")
        for item in report["do_not_stage"]:
            staged = " (ALREADY STAGED: unstage it)" if item.get("already_staged") else ""
            out.append(f"  {item['path']} - {item['reason']}{staged}")

    if report.get("type_hint"):
        out.append(f"type hint: {report['type_hint']}")
    out.append(f"style: {report['style']}")
    if report["recent_subjects"]:
        out.append("recent subjects:")
        out.extend(f"  {s}" for s in report["recent_subjects"])

    diff = report.get("diff") or {}
    if diff.get("lines"):
        label = report["diff_of"]
        out.append(f"--- diff ({label}, {diff['total']} lines{', truncated' if diff['truncated'] else ''}) ---")
        out.extend(diff["lines"])
        if report.get("untracked"):
            out.append("--- untracked files are not in the diff above: read them before writing the message ---")
        if diff["truncated"]:
            out.append(f"--- {diff['total'] - len(diff['lines'])} more diff lines: read them per file with git diff -- <path> ---")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=["commit"])
    parser.add_argument("--max-diff-lines", type=int, default=400)
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    root = repo_root()
    if root is None:
        print("# git context\nerror: not a git repository (or git is not installed)")
        return 0

    report = commit_report(root, args.max_diff_lines)
    print(json.dumps(report, indent=2) if args.format == "json" else render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
