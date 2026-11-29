#!/usr/bin/env python3
"""Deterministic first pass for /security-scan: pattern candidates in the changed lines.

The reviewer agent used to find hardcoded keys, `shell=True`, string-built SQL and raw HTML
sinks by reading every changed line itself. A regex finds those in milliseconds, so the agent
can start from a list of candidates and spend its judgment on what patterns cannot see:
authorization, data flow, and whether each candidate is real.

A candidate is not a finding. Each one names the rule, the file and line, and the matched text
(secret values masked), and the reviewer confirms or dismisses it.

Usage:
    python security_prescan.py [TARGET] [--format text|json]

TARGET (optional) narrows the scope:
    (none)       uncommitted changes against HEAD, including untracked files; the last commit
                 when the working tree is clean
    a path       every line of the files under that path, changed or not
    a git ref    the changes on this branch since that ref (REF...HEAD)

Stdlib only. Exit code 0 whenever a report was printed (it is injected into a skill before the
agent runs), 2 for unusable arguments.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MAX_CANDIDATES = 80
MAX_FILE_BYTES = 1_000_000
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz", ".woff", ".woff2", ".ttf",
                   ".bin", ".elf", ".exe", ".dll", ".so", ".pyc", ".lock"}
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|fixtures?)/|(^|/)test_[^/]+$|[._-](test|spec)\.\w+$", re.I)
MANIFEST = re.compile(r"(^|/)(package\.json|pyproject\.toml|requirements[^/]*\.txt|Pipfile|setup\.(py|cfg)"
                      r"|platformio\.ini|go\.mod|Cargo\.toml|pom\.xml|build\.gradle(\.kts)?|[^/]+\.csproj)$")
# Applied to the assigned value only, anchored to its start: "latest-prod-pw1" contains "test"
# and is still a secret; "test-password" and "your-api-key" are not.
PLACEHOLDER = re.compile(r"(?i)^(change.?me|example|dummy|placeholder|your[_-]|x{4,}|\*{3,}|<[^>]*>|\$\{|\{\{|%\(|redacted"
                         r"|fake|mock|test(ing)?([_-]|$)|secret$|password$|none$|null$)")

# (rule id, category, pattern, is_secret). Secret matches are masked in the output.
RULES = [
    ("secret.private-key", "secrets", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY"), True),
    ("secret.aws-access-key", "secrets", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), True),
    ("secret.github-token", "secrets", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}"), True),
    ("secret.slack-token", "secrets", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"), True),
    ("secret.stripe-key", "secrets", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}"), True),
    ("secret.google-api-key", "secrets", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), True),
    ("secret.llm-api-key", "secrets", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{24,}"), True),
    ("secret.jwt", "secrets", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"), True),
    ("secret.connection-string", "secrets",
     re.compile(r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|amqps?|mssql)://[^\s:/@]+:[^\s@/]{3,}@"), True),
    ("secret.assignment", "secrets",
     re.compile(r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret"
                r"|private[_-]?key)\b[\"']?\s*[:=]\s*[\"'](?P<value>[^\"'\s]{8,})[\"']"), True),

    ("injection.sql-string-built", "injection",
     re.compile(r"(?i)\b(?:execute|executemany|executescript|raw|query|text|exec_driver_sql)\s*\(\s*"
                r"(?:f[\"']|[\"'][^\"']*\b(?:select|insert|update|delete|where)\b[^\"']*[\"']\s*(?:%|\+|\.format\b))"), False),
    ("injection.sql-template", "injection",
     re.compile(r"(?i)\b(?:query|execute|raw|sql)\s*\(\s*`[^`]*\b(?:select|insert|update|delete|where)\b[^`]*\$\{"), False),
    ("injection.shell", "injection",
     re.compile(r"\bshell\s*=\s*True\b|\bos\.(?:system|popen)\s*\(|\bchild_process\b.*\bexec(?:Sync)?\s*\("
                r"|\bexec(?:Sync)?\s*\(\s*`[^`]*\$\{|\bInvoke-Expression\b|\biex\s+\$"), False),
    ("injection.code-eval", "injection", re.compile(r"(?<![\w.])eval\s*\(|\bnew Function\s*\(|(?<![\w.])exec\s*\(\s*(?![\"']{3})"), False),
    ("injection.path-from-request", "injection",
     re.compile(r"(?i)\b(?:open|send_file|sendFile|readFile(?:Sync)?|path\.join|os\.path\.join|FileResponse)\s*\("
                r"[^)]*\b(?:request|req)\.(?:args|params|query|body|form|files|GET|POST)"), False),

    ("xss.raw-html", "xss",
     re.compile(r"dangerouslySetInnerHTML|\.innerHTML\s*=|\.outerHTML\s*=|\[innerHTML\]|bypassSecurityTrust\w+"
                r"|\bv-html\b|\|\s*safe\b|\bmark_safe\s*\(|\bMarkup\s*\(|document\.write\s*\("), False),

    ("deserialize.unsafe", "deserialization",
     re.compile(r"\bpickle\.loads?\s*\(|\bcPickle\.loads?\s*\(|\bmarshal\.loads?\s*\(|\bjsonpickle\.decode\s*\("
                r"|\byaml\.load\s*\((?![^)]*SafeLoader)|\byaml\.unsafe_load\s*\(|\bBinaryFormatter\b"), False),
    ("transport.tls-verify-off", "transport",
     re.compile(r"\bverify\s*=\s*False\b|rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED"
                r"|InsecureSkipVerify\s*:\s*true|\.setInsecure\s*\(\s*\)|CERT_NONE\b|check_hostname\s*=\s*False"), False),
    ("crypto.weak-hash", "crypto",
     re.compile(r"\bhashlib\.(?:md5|sha1)\s*\(|createHash\s*\(\s*[\"'](?:md5|sha1)[\"']|\bMD5\.Create\s*\("
                r"|\bSHA1\.Create\s*\("), False),
    ("crypto.insecure-random", "crypto",
     re.compile(r"(?i)(?:token|secret|password|nonce|salt|otp)\w*\s*[:=][^\n]*\b(?:Math\.random\s*\(|random\.(?:random|randint|choice)\s*\()"), False),
    ("token.browser-storage", "token storage",
     re.compile(r"(?i)\b(?:localStorage|sessionStorage)\.setItem\s*\([^)]*(?:token|jwt|auth|session)"), False),
    ("jwt.verification-off", "auth",
     re.compile(r"(?i)[\"']?verify_signature[\"']?\s*:\s*False|algorithms\s*=\s*\[\s*[\"']none[\"']"
                r"|\bjwt\.decode\s*\([^)]*verify\s*=\s*False|algorithm\s*:\s*[\"']none[\"']"), False),
    ("cors.wildcard", "configuration",
     re.compile(r"allow_origins\s*=\s*\[\s*[\"']\*[\"']|Access-Control-Allow-Origin[\"']?\s*[:,]\s*[\"']\*"
                r"|\borigin\s*:\s*[\"']\*[\"']|AllowAnyOrigin\s*\("), False),
    ("config.debug-on", "configuration",
     re.compile(r"^\s*DEBUG\s*=\s*True\b|\.run\s*\([^)]*\bdebug\s*=\s*True"), False),
    ("errors.detail-to-client", "error handling",
     re.compile(r"(?i)(?:detail|message|error)\s*[:=]\s*(?:str\s*\(\s*(?:e|exc|err|error)\s*\)|traceback\.format_exc\s*\()"
                r"|res\.\w+\([^)]*\b(?:err|error)\.stack\b"), False),
]

NOT_COVERED = (
    "authorization on every new endpoint or route (who may call it)",
    "object-level access (may this user touch this record)",
    "input validation at the boundary (schemas, bounds, enums)",
    "rate limiting on auth and other abuse-prone endpoints",
    "whether each new dependency's version floor is itself vulnerable",
)


def git(*args: str) -> tuple[int, str]:
    try:
        result = subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
    except OSError as exc:
        return 127, str(exc)
    return result.returncode, result.stdout


def added_lines(diff: str) -> dict[str, list[tuple[int, str]]]:
    """{path: [(line number, text)]} for every added line of a unified diff."""
    files: dict[str, list[tuple[int, str]]] = {}
    path, number = None, 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            path = None if target == "/dev/null" else target[2:] if target.startswith("b/") else target
            if path is not None:
                files.setdefault(path, [])
        elif line.startswith("@@"):
            match = re.search(r"\+(\d+)", line)
            number = int(match.group(1)) if match else 0
        elif path is not None and line.startswith("+"):
            files[path].append((number, line[1:]))
            number += 1
        elif path is not None and not line.startswith("-"):
            number += 1
    return files


def whole_files(paths: list[Path], root: Path) -> dict[str, list[tuple[int, str]]]:
    files = {}
    for path in paths:
        if path.suffix.lower() in BINARY_SUFFIXES or not path.is_file():
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        try:
            name = path.resolve().relative_to(root).as_posix()
        except ValueError:
            name = path.as_posix()
        files[name] = list(enumerate(text.splitlines(), start=1))
    return files


def collect(target: str, root: Path) -> tuple[str, dict[str, list[tuple[int, str]]]]:
    """(scope description, lines to scan)."""
    if target:
        candidate = Path(target)
        if candidate.exists():
            if candidate.is_dir():
                code, out = git("ls-files", "--full-name", "--cached", "--others", "--exclude-standard", "--", target)
                paths = [root / p for p in out.splitlines()] if code == 0 and out.strip() else \
                    [p for p in candidate.rglob("*") if p.is_file()]
            else:
                paths = [candidate]
            return f"all lines of {target}", whole_files(paths, root)
        if git("rev-parse", "--verify", "--quiet", target + "^{commit}")[0] == 0:
            return f"changes since {target} ({target}...HEAD)", added_lines(git("diff", "-U0", f"{target}...HEAD")[1])
        return f"error: {target!r} is neither a path nor a git ref", {}

    code, diff = git("diff", "-U0", "HEAD")
    files = added_lines(diff) if code == 0 else {}
    code, untracked = git("ls-files", "--full-name", "--others", "--exclude-standard")
    if code == 0 and untracked.strip():
        files.update(whole_files([root / p for p in untracked.splitlines()], root))
    if files:
        return "uncommitted changes against HEAD, untracked files included", files
    code, diff = git("diff", "-U0", "HEAD~1", "HEAD")
    if code == 0 and diff.strip():
        return "the last commit (working tree is clean)", added_lines(diff)
    return "nothing to scan (clean tree, no previous commit)", {}


def mask(text: str) -> str:
    return text[:4] + "…(masked)" if len(text) > 4 else "…(masked)"


def scan(files: dict[str, list[tuple[int, str]]]) -> list[dict]:
    candidates = []
    for path in sorted(files):
        if Path(path).suffix.lower() in BINARY_SUFFIXES:
            continue
        in_tests = bool(TEST_PATH.search(path))
        for number, text in files[path]:
            if len(text) > 2000:  # minified bundles and data blobs
                continue
            for rule, category, pattern, is_secret in RULES:
                match = pattern.search(text)
                if not match:
                    continue
                if rule == "secret.assignment" and PLACEHOLDER.search(match.group("value")):
                    continue
                snippet = text.strip()
                if is_secret:
                    snippet = snippet.replace(match.group(0), mask(match.group(0)))
                candidates.append({
                    "rule": rule, "category": category, "path": path, "line": number,
                    "snippet": snippet[:160], "test_file": in_tests,
                })
    return candidates


def report(target: str) -> dict:
    code, out = git("rev-parse", "--show-toplevel")
    root = Path(out.strip()) if code == 0 and out.strip() else Path.cwd()
    scope, files = collect(target, root)
    # Production code first, so the cap drops test-file candidates before real ones.
    candidates = sorted(scan(files), key=lambda c: (c["test_file"], c["path"], c["line"]))
    return {
        "scope": scope,
        "files": len(files),
        "lines": sum(len(v) for v in files.values()),
        "candidates": candidates[:MAX_CANDIDATES],
        "omitted": max(0, len(candidates) - MAX_CANDIDATES),
        "manifests_changed": sorted(p for p in files if MANIFEST.search(p)),
        "not_covered": list(NOT_COVERED),
    }


def render(data: dict) -> str:
    out = [f"# security prescan - scope: {data['scope']} ({data['files']} files, {data['lines']} lines)"]
    if data["candidates"]:
        out.append(f"pattern candidates ({len(data['candidates'])}) - verify each; a match is not a finding:")
        width = max(len(c["rule"]) for c in data["candidates"])
        for c in data["candidates"]:
            note = "  (test file)" if c["test_file"] else ""
            out.append(f"  {c['rule']:<{width}}  {c['path']}:{c['line']}  {c['snippet']}{note}")
        if data["omitted"]:
            out.append(f"  ... {data['omitted']} more candidates; re-run the script on a narrower path")
    else:
        out.append("pattern candidates: none (patterns only - this is not a clean bill of health)")
    if data["manifests_changed"]:
        out.append("dependency manifests changed (check every new version floor): " + ", ".join(data["manifests_changed"]))
    out.append("not checkable by pattern - review by reading: " + "; ".join(data["not_covered"]))
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", nargs="?", default="")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    target = args.target.strip()
    if target in {"$ARGUMENTS", "${ARGUMENTS}"}:  # skill argument left unsubstituted
        target = ""
    data = report(target)
    print(json.dumps(data, indent=2) if args.format == "json" else render(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
