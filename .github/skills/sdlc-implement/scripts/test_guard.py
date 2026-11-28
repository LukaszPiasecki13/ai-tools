#!/usr/bin/env python3
"""Guard for tests written first in sdlc-implement (stdlib only).

Two failure modes this catches without an LLM:
  * a test file edited, weakened or deleted after its red run without a recorded reason
    (the implementer makes the code "pass" by changing the test);
  * a pre-existing failing test reported as green work, or a new failure hidden among
    old ones, because no failing-test baseline was taken before the first edit.

Usage:
    python test_guard.py TASK_DIR snapshot PATH [PATH ...]    after the red run
    python test_guard.py TASK_DIR accept PATH --reason TEXT   a test itself was wrong
    python test_guard.py TASK_DIR check                       exit 1: unrecorded change
    python test_guard.py TASK_DIR baseline [--force]          failing test ids on stdin
    python test_guard.py TASK_DIR compare                     failing test ids on stdin

snapshot  records the git blob SHA of each test file (a directory is recorded per file); new
          paths are added, a tracked file whose content changed is refused (use accept)
accept    re-records one file and keeps PATH and the reason in the change log
check     lists test files that differ from their last accepted hash (changed or deleted)
baseline  stores the ids of tests failing BEFORE the first edit (one id per line)
compare   splits the current failing ids into new / pre-existing; exit 1 when any is new

State is {task_dir}/test-guard.json. Exit codes: 0 ok, 1 guard failed, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

STATE_FILE = "test-guard.json"
MISSING = "MISSING"
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".tmp", ".mypy_cache", ".pytest_cache"}


class InputError(Exception):
    """The guard cannot run (no state, unreadable path)."""


def blob_sha(path: Path) -> str:
    """Git blob SHA-1 of the raw bytes, the same value `git hash-object --no-filters` gives."""
    import hashlib

    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - not a security use


def _files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    if path.is_dir():
        return sorted(
            item for item in path.rglob("*") if item.is_file() and not SKIP_DIRS.intersection(item.parts)
        )
    return []


def _key(path: Path) -> str:
    return str(path.resolve())


def _load(task_dir: Path, must_exist: bool = True) -> dict[str, object]:
    path = task_dir / STATE_FILE
    if not path.is_file():
        if must_exist:
            raise InputError(f"{path} does not exist; run 'snapshot' first")
        return {"tests": {}, "changes": [], "baseline": None}
    try:
        return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
    except (OSError, ValueError) as error:
        raise InputError(f"cannot read {path}: {error}") from error


def _save(task_dir: Path, state: dict[str, object]) -> None:
    (task_dir / STATE_FILE).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def snapshot(task_dir: Path, paths: list[Path]) -> dict[str, object]:
    state = _load(task_dir, must_exist=False)
    tests: dict[str, str] = state["tests"]  # type: ignore[assignment]
    recorded = 0
    for path in paths:
        files = _files(path)
        if not files:
            raise InputError(f"{path} is not a file or a directory with files")
        for item in files:
            key, sha = _key(item), blob_sha(item)
            if key in tests and tests[key] != sha:
                raise InputError(
                    f"{item} is already frozen and differs from its recorded hash; "
                    "use 'accept --reason' to record why the test changed"
                )
            if key not in tests:
                tests[key] = sha
                recorded += 1
    _save(task_dir, state)
    return {"recorded": recorded, "tracked": len(tests)}


def check(task_dir: Path) -> dict[str, object]:
    state = _load(task_dir)
    tests: dict[str, str] = state["tests"]  # type: ignore[assignment]
    changed: list[str] = []
    deleted: list[str] = []
    for name, expected in tests.items():
        path = Path(name)
        if not path.is_file():
            if expected != MISSING:  # a deletion recorded through 'accept' is settled
                deleted.append(name)
        elif blob_sha(path) != expected:
            changed.append(name)
    return {
        "changed": sorted(changed),
        "deleted": sorted(deleted),
        "recorded_changes": state["changes"],
        "ok": not changed and not deleted,
    }


def accept(task_dir: Path, path: Path, reason: str) -> dict[str, object]:
    if not reason.strip():
        raise InputError("accept needs a non-empty --reason (why the test itself was wrong)")
    state = _load(task_dir)
    tests: dict[str, str] = state["tests"]  # type: ignore[assignment]
    key = _key(path)
    if key not in tests:
        raise InputError(f"{path} is not tracked; it was not part of the snapshot")
    previous = tests[key]
    tests[key] = blob_sha(path) if path.is_file() else MISSING
    state["changes"].append({"time": _now(), "path": key, "reason": reason.strip()})  # type: ignore[attr-defined]
    _save(task_dir, state)
    return {"accepted": key, "was": previous, "now": tests[key]}


def _ids(text: str) -> list[str]:
    return sorted({line.strip() for line in text.splitlines() if line.strip()})


def baseline(task_dir: Path, failing: list[str], force: bool = False) -> dict[str, object]:
    state = _load(task_dir, must_exist=False)
    if state["baseline"] is not None and not force:
        raise InputError(
            "a baseline is already recorded; it describes the repo before the change. "
            "Re-recording needs --force (one task directory holds one baseline: use another "
            "task directory per repository, or note the earlier list in the ledger first)"
        )
    state["baseline"] = failing
    _save(task_dir, state)
    return {"baseline_failing": len(failing)}


def compare(task_dir: Path, failing: list[str]) -> dict[str, object]:
    state = _load(task_dir)
    if state["baseline"] is None:
        raise InputError("no baseline recorded; run 'baseline' before the first edit")
    before = set(state["baseline"])  # type: ignore[call-overload]
    now = set(failing)
    return {
        "new_failures": sorted(now - before),
        "preexisting_failures": sorted(now & before),
        "fixed_since_baseline": sorted(before - now),
        "ok": not (now - before),
    }


def _render(result: dict[str, object], as_json: bool) -> str:
    if as_json:
        return json.dumps(result, ensure_ascii=False, indent=2)
    lines = []
    for key, value in result.items():
        if isinstance(value, list):
            lines.append(f"{key}: {len(value)}")
            lines += [f"  - {item}" for item in value]
        else:
            lines.append(f"{key}: {value}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Guard tests written first in sdlc-implement.")
    parser.add_argument("task_dir", type=Path)
    parser.add_argument("mode", choices=("snapshot", "accept", "check", "baseline", "compare"))
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--reason", default="")
    parser.add_argument("--force", action="store_true", help="baseline: replace a recorded baseline")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if not args.task_dir.is_dir():
            raise InputError(f"{args.task_dir} is not a directory")
        if args.mode == "snapshot":
            if not args.paths:
                raise InputError("snapshot needs at least one test path")
            result = snapshot(args.task_dir, args.paths)
        elif args.mode == "accept":
            if len(args.paths) != 1:
                raise InputError("accept takes exactly one path")
            result = accept(args.task_dir, args.paths[0], args.reason)
        elif args.mode == "check":
            result = check(args.task_dir)
        else:
            ids = [] if sys.stdin.isatty() else _ids(sys.stdin.read())  # no pipe = no failing tests
            result = (
                baseline(args.task_dir, ids, args.force)
                if args.mode == "baseline"
                else compare(args.task_dir, ids)
            )
    except InputError as error:
        print(f"test_guard: {error}", file=sys.stderr)
        return 2
    print(_render(result, args.format == "json"))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
