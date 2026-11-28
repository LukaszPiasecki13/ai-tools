#!/usr/bin/env python3
"""State machine for the manifest of an sdlc task directory (_context.md).

Stdlib only. Stages change statuses through this script instead of editing _context.md by
hand, so an illegal transition or a gate without its evidence is refused by code, not by
the model that wants to pass the gate.

Usage:
    python sdlc_state.py TASK_DIR show [--format text|json]
    python sdlc_state.py TASK_DIR set KEY=VALUE [KEY=VALUE ...] [--reason TEXT] [--format ...]

show  prints the statuses, the next stage (the routing table of sdlc-run) and the log size.
set   applies the changes in order; each must be a legal transition (contract.md, section 4)
      and meet its preconditions, and the final state must satisfy the invariants. Nothing
      is written unless every change passes. Each applied change is appended to
      "## State log" with a UTC timestamp (an audit trail of who moved what and why).

Preconditions checked on set:
    context_status=accepted   tier and ui confirmed, Drift snapshot has head: and file:,
                              02-requirements.md has a DEC- or AC- line, every AC says how it
                              is checked, no [NEEDS CLARIFICATION] left
    plan_status=draft         context accepted, 03-plan.md exists
    plan_status=accepted      plan_lint reports no errors (--in-progress while blocked),
                              04-review-plan.md says "werdykt: PASS", and in 04-review-plan.md
                              and 03-plan.md no BLOCKER is other than RESOLVED and no MAJOR is OPEN
    implementation_status=blocked   requires --reason

Exit codes: 0 ok, 1 change refused, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType

KEYS = ("tier", "ui", "context_status", "plan_status", "implementation_status")
TRANSITIONS: dict[str, dict[str, set[str]]] = {
    "tier": {
        "unconfirmed": {"standard", "full", "trivial"},
        "standard": {"full", "trivial"},
        "full": {"standard", "trivial"},
        "trivial": {"standard", "full"},
    },
    "ui": {"unknown": {"true", "false"}, "true": {"false"}, "false": {"true"}},
    "context_status": {"draft": {"accepted"}, "accepted": {"draft"}},
    "plan_status": {"not-started": {"draft"}, "draft": {"accepted"}, "accepted": {"draft"}},
    "implementation_status": {
        "not-started": {"deferred"},
        # deferred -> not-started reopens an accepted, not yet started plan:
        # set plan_status=draft implementation_status=not-started
        "deferred": {"in-progress", "blocked", "not-started"},
        "in-progress": {"blocked", "completed"},
        "blocked": {"in-progress"},
    },
}
LOG_SECTION = "## State log"

_LINE = r"^(?P<prefix>\s*(?:[-*]\s+)?`?{key}`?\s*:\s*)(?P<value>.+?)\s*$"
_SNAPSHOT_KIND = re.compile(r"^\s*(?P<kind>head|file)\s*:\s*.+=\s*\S+\s*$", re.MULTILINE)
_REQUIREMENT = re.compile(r"^\s*(?:[-*]\s+|#+\s*)?(?:DEC|AC)-\d+", re.MULTILINE)
_CLARIFICATION = re.compile(r"(?i)\[NEEDS CLARIFICATION")
_VERDICT = re.compile(r"^\s*werdykt\s*:\s*(?P<value>.+?)\s*$", re.MULTILINE | re.IGNORECASE)
_OPEN_POINT = re.compile(
    r"\[(?P<status>OPEN|RESOLVED|ACCEPTED-BY-USER)\]\s*\[(?P<severity>BLOCKER|MAJOR|MINOR|INFO)\]",
    re.IGNORECASE,
)
_LOG_TIME = re.compile(r"^- (?P<time>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z) \|", re.MULTILINE)


class InputError(Exception):
    """The task directory cannot be processed."""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise InputError(f"cannot read {path}: {error}") from error


def _pattern(key: str) -> re.Pattern[str]:
    return re.compile(_LINE.format(key=re.escape(key)), re.MULTILINE)


def read_state(text: str) -> dict[str, str]:
    state: dict[str, str] = {}
    for key in KEYS:
        match = _pattern(key).search(text)
        if not match:
            raise InputError(f"_context.md has no '{key}:' line")
        state[key] = match["value"].strip("`'\" ").lower()
    return state


def next_stage(state: dict[str, str]) -> str:
    """The routing table of sdlc-run: first matching row wins."""
    impl, plan = state["implementation_status"], state["plan_status"]
    if impl == "completed":
        return "report"
    if impl == "in-progress" or (impl == "blocked" and plan != "draft"):
        return "sdlc-implement"
    if impl == "blocked" and plan == "draft":
        return "sdlc-plan"
    if state["tier"] == "trivial":
        # Before the context row: a tier lowered to trivial in the dialog leaves
        # context_status draft, and routing back to sdlc-context would loop.
        return "implement-directly"
    if state["context_status"] == "draft" or state["tier"] == "unconfirmed":
        return "sdlc-context"
    if plan in {"not-started", "draft"}:
        return "sdlc-plan"
    if plan == "accepted" and impl == "deferred":
        return "sdlc-implement"
    return "procedure-error"


def _review_violations(text: str, source: str) -> list[str]:
    """BLOCKER not RESOLVED or MAJOR OPEN, from open-point lines and the findings table."""
    found: list[tuple[str, str]] = [
        (m["status"].upper(), m["severity"].upper()) for m in _OPEN_POINT.finditer(text)
    ]
    lines = text.splitlines()
    for index, line in enumerate(lines[:-1]):
        cells = [cell.strip().lower() for cell in line.strip().strip("|").split("|")]
        if not line.lstrip().startswith("|") or "status" not in cells:
            continue
        severity_col = next((i for i, c in enumerate(cells) if c in {"waga", "severity"}), None)
        if severity_col is None:
            continue
        status_col = cells.index("status")
        for row in lines[index + 2 :]:
            if not row.lstrip().startswith("|"):
                break
            values = [(cell.strip(" `*").upper().split() or [""])[0] for cell in row.strip().strip("|").split("|")]
            if len(values) > max(severity_col, status_col):
                found.append((values[status_col], values[severity_col]))
    problems = []
    for status, severity in found:
        if severity == "BLOCKER" and status != "RESOLVED":
            problems.append(f"{source}: BLOCKER with status {status} (a BLOCKER can only be RESOLVED)")
        if severity == "MAJOR" and status == "OPEN":
            problems.append(f"{source}: MAJOR with status OPEN")
    return problems


def _load_plan_lint() -> ModuleType | None:
    scripts = Path(__file__).resolve().parents[2] / "sdlc-plan" / "scripts"
    sys.path.insert(0, str(scripts))
    try:
        import plan_lint  # type: ignore[import-not-found,unused-ignore]  # noqa: PLC0415 - sibling skill, resolved at call time
    except ImportError:
        return None
    module: ModuleType = plan_lint
    return module


def _requirement_problems(text: str) -> list[str]:
    plan_lint = _load_plan_lint()
    if plan_lint is None:
        return ["plan_lint.py not found next to sdlc-plan; cannot check the requirements"]
    return list(plan_lint.requirement_problems(text))


def _plan_lint_errors(task_dir: Path, in_progress: bool) -> list[str]:
    plan_lint = _load_plan_lint()
    if plan_lint is None:
        return ["plan_lint.py not found next to sdlc-plan"]
    try:
        report = plan_lint.lint(task_dir, in_progress=in_progress)
    except Exception as error:  # noqa: BLE001 - any lint crash means the gate has no evidence
        return [f"plan_lint failed: {error}"]
    return [f"plan_lint: {f.area}: {f.message}" for f in report.findings if f.severity == "error"]


def preconditions(task_dir: Path, text: str, state: dict[str, str], key: str, value: str) -> list[str]:
    problems: list[str] = []
    if key == "context_status" and value == "accepted":
        if state["tier"] == "unconfirmed":
            problems.append("tier is unconfirmed; the user confirms it in the dialog first")
        if state["ui"] == "unknown":
            problems.append("ui is unknown; set ui=true|false at Gate C")
        kinds = {m["kind"] for m in _SNAPSHOT_KIND.finditer(text)}
        problems += [f"Drift snapshot has no '{k}:' line; run drift_check snapshot" for k in ("head", "file") if k not in kinds]
        requirements = task_dir / "02-requirements.md"
        if not requirements.is_file() or not _REQUIREMENT.search(_read(requirements)):
            problems.append("02-requirements.md is missing or has no DEC-/AC- line")
        else:
            problems += _requirement_problems(_read(requirements))
        context = task_dir / "01-context.md"
        if context.is_file() and _CLARIFICATION.search(_read(context)):
            problems.append("01-context.md still has a [NEEDS CLARIFICATION] marker; ask the user")
    if key == "plan_status" and value == "draft" and state["context_status"] != "accepted":
        problems.append("context_status is not accepted; finish Gate C first")
    if key == "plan_status" and value in {"draft", "accepted"} and not (task_dir / "03-plan.md").is_file():
        problems.append("03-plan.md does not exist")
    if key == "plan_status" and value == "accepted" and not problems:
        problems += _plan_lint_errors(task_dir, in_progress=state["implementation_status"] == "blocked")
        review = task_dir / "04-review-plan.md"
        if not review.is_file():
            problems.append("04-review-plan.md does not exist; the plan was never reviewed")
        else:
            review_text = _read(review)
            verdict = _VERDICT.search(review_text)
            if not verdict or verdict["value"].strip("`*_ ").upper() != "PASS":
                problems.append("04-review-plan.md does not say 'werdykt: PASS'")
            problems += _review_violations(review_text, "04-review-plan.md")
        problems += _review_violations(_read(task_dir / "03-plan.md"), "03-plan.md")
    return problems


def invariants(state: dict[str, str]) -> list[str]:
    plan, impl = state["plan_status"], state["implementation_status"]
    problems = []
    if plan == "accepted" and state["context_status"] != "accepted":
        problems.append("plan_status accepted requires context_status accepted")
    if impl in {"deferred", "in-progress", "completed"} and plan != "accepted":
        problems.append(f"implementation_status {impl} requires plan_status accepted")
    if impl == "blocked" and plan == "not-started":
        problems.append("implementation_status blocked requires a plan")
    if state["tier"] == "trivial" and plan != "not-started":
        problems.append("tier trivial has no plan; lower the tier only before sdlc-plan")
    return problems


def _append_log(text: str, entries: list[str]) -> str:
    """Add entries at the end of the State log section, wherever that section sits."""
    if LOG_SECTION not in text:
        return text.rstrip("\n") + f"\n\n{LOG_SECTION}\n" + "\n".join(entries) + "\n"
    start = text.index(LOG_SECTION) + len(LOG_SECTION)
    following = re.search(r"^## ", text[start:], re.MULTILINE)
    end = start + following.start() if following else len(text)
    head = text[:end].rstrip("\n") + "\n" + "\n".join(entries) + "\n"
    rest = text[end:]
    return head + ("\n" + rest if rest else "")


def apply(task_dir: Path, changes: list[tuple[str, str]], reason: str | None) -> list[str]:
    """Validate every change against the evolving state; write only when all pass."""
    path = task_dir / "_context.md"
    text = _read(path)
    state = read_state(text)
    problems: list[str] = []
    log: list[str] = []
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    reason = " ".join(reason.split()) if reason else reason  # one line: a log line cannot be forged
    for key, value in changes:
        current = state[key]
        if value == current:
            continue
        if value not in TRANSITIONS[key].get(current, set()):
            allowed = sorted(TRANSITIONS[key].get(current, set())) or ["none"]
            problems.append(f"{key}: {current} -> {value} is not a legal transition (allowed: {', '.join(allowed)})")
            continue
        if key == "implementation_status" and value == "blocked" and not reason:
            problems.append("implementation_status=blocked requires --reason (the question for the user)")
        if key == "tier" and state["implementation_status"] not in {"not-started", "deferred"}:
            problems.append("tier cannot change once implementation started")
        problems += preconditions(task_dir, text, state, key, value)
        state[key] = value
        log.append(f"- {stamp} | {key} | {current} -> {value} | {reason or '-'}")
    problems += invariants(state)
    if problems:
        return problems
    for key in KEYS:
        value = state[key]

        def replace(match: re.Match[str], value: str = value) -> str:
            return match["prefix"] + value

        text = _pattern(key).sub(replace, text, count=1)
    if log:
        text = _append_log(text, log)
    path.write_text(text, encoding="utf-8")
    return []


def describe(task_dir: Path) -> dict[str, object]:
    text = _read(task_dir / "_context.md")
    state = read_state(text)
    entries = len(_LOG_TIME.findall(text))
    return {**state, "next_stage": next_stage(state), "log_entries": entries}


def _parse_changes(pairs: list[str]) -> list[tuple[str, str]]:
    changes = []
    for pair in pairs:
        key, sep, value = pair.partition("=")
        key, value = key.strip(), value.strip().lower()
        if not sep or key not in KEYS or not value:
            raise InputError(f"bad change {pair!r}; use KEY=VALUE with KEY in {', '.join(KEYS)}")
        changes.append((key, value))
    return changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read or change the sdlc manifest state.")
    parser.add_argument("task_dir", type=Path)
    parser.add_argument("mode", choices=("show", "set"))
    parser.add_argument("changes", nargs="*", help="KEY=VALUE pairs for set")
    parser.add_argument("--reason", help="why; required for implementation_status=blocked")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.mode == "set":
            if not args.changes:
                raise InputError("set needs at least one KEY=VALUE")
            problems = apply(args.task_dir, _parse_changes(args.changes), args.reason)
            if problems:
                payload = {"refused": problems}
                print(json.dumps(payload, ensure_ascii=False, indent=2) if args.format == "json"
                      else "\n".join(f"REFUSED {p}" for p in problems))
                return 1
        info = describe(args.task_dir)
    except InputError as error:
        print(f"sdlc_state: {error}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print("\n".join(f"{key}: {value}" for key, value in info.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
