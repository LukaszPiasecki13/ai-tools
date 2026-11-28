#!/usr/bin/env python3
"""Rule 13 sweep: find process artifacts in files the task added or changed (stdlib only).

Repo files must carry facts, not the story of the run. This reports, with file and line:
  * DEC-NN / AC-NN identifiers and review finding ids (F-6, RV-12, S-01)
  * the run's slug and run id (whole words), and paths into the task directory (.tmp/tasks/...)
  * phrases that narrate the process ("per plan", "user decision", "pending approval")
  * plan step ids (S0, S13) only next to the word step/krok
A hit is a candidate: the implementer rewrites it as a plain fact or removes it. Identifiers
the repo itself tracks (ADR-0007, BDR-0002, ticket keys) are not flagged.

Usage:
    python hygiene_check.py TASK_DIR FILE [FILE ...] [--format text|json]

Exit codes: 0 clean, 1 hits found, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PATTERNS = {
    "requirement-id": re.compile(r"\b(?:DEC|AC)-\d+\b"),
    "finding-id": re.compile(r"\b(?:RV|F|S)-\d{1,3}\b(?!\w)"),
    "task-dir": re.compile(r"\.tmp[\\/]tasks\b|\{task_dir\}"),
    "step-id": re.compile(r"(?i)\b(?:step|krok)\s+S\d{1,2}\b|\bS\d{1,2}\s+(?:of the plan|z planu)\b"),
    "process-phrase": re.compile(
        r"(?i)\b(?:per (?:the )?plan|as (?:the )?plan (?:says|requires)|user decision|"
        r"approved by|pending approval|zgodnie z planem|decyzja użytkownika|po akceptacji)\b"
    ),
    "session-date": re.compile(r"(?i)\b(?:verified|checked|zweryfikowano|sprawdzono)\s+(?:on\s+)?\d{4}-\d{2}-\d{2}\b"),
}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".woff", ".woff2", ".lock"}
_MANIFEST = re.compile(r"^\s*(?P<key>slug|run_id)\s*:\s*(?P<value>\S+)\s*$", re.MULTILINE)


class InputError(Exception):
    """The sweep cannot run."""


def run_identity(task_dir: Path) -> list[str]:
    path = task_dir / "_context.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise InputError(f"cannot read {path}: {error}") from error
    found = {m["key"]: m["value"] for m in _MANIFEST.finditer(text)}
    return [value for value in found.values() if len(value) >= 4]


def scan(
    files: list[Path], identity: list[str], skipped: list[str] | None = None
) -> list[dict[str, object]]:
    hits: list[dict[str, object]] = []
    slug_patterns = [re.compile(rf"(?<![\w-]){re.escape(value)}(?![\w-])") for value in identity]
    for path in files:
        if path.suffix.lower() in SKIP_SUFFIXES or not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            if skipped is not None:
                skipped.append(str(path))
            continue
        for number, line in enumerate(lines, 1):
            for kind, pattern in PATTERNS.items():
                match = pattern.search(line)
                if match:
                    hits.append({"file": str(path), "line": number, "kind": kind, "text": match.group(0)})
            for pattern in slug_patterns:
                match = pattern.search(line)
                if match:
                    hits.append({"file": str(path), "line": number, "kind": "run-identity", "text": match.group(0)})
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sweep files for process artifacts (rule 13).")
    parser.add_argument("task_dir", type=Path)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    skipped: list[str] = []
    try:
        unusable = [str(path) for path in args.files if not path.is_file()]
        if unusable:
            raise InputError("not a file (a typo or a directory; pass the files): " + ", ".join(unusable))
        hits = scan(args.files, run_identity(args.task_dir), skipped)
    except InputError as error:
        print(f"hygiene_check: {error}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps({"hits": hits}, ensure_ascii=False, indent=2))
    else:
        for hit in hits:
            print(f"{hit['file']}:{hit['line']}: {hit['kind']}: {hit['text']}")
        print(f"hygiene_check: {len(hits)} hit(s)")
    for path in skipped:
        print(f"hygiene_check: skipped (not UTF-8 text): {path}", file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
