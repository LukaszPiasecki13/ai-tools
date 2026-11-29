#!/usr/bin/env python3
"""Measure where Claude Code sessions spend tokens, from the local transcripts (stdlib only).

Claude Code keeps every session as JSON lines under ~/.claude/projects/<project>/. This script
reads them and answers the questions that decide what to turn into a script:

  * which tools and which shell commands produce the most output;
  * how much that output costs over the rest of the session ("carried"): a tool result enters
    the context once and is re-read on every later turn until the next compaction, so a 5 000
    token test log read on turn 10 of 60 is paid for about 50 times;
  * which identical calls repeat inside one session (the same file read four times);
  * which sequences of commands recur across sessions: the same steps in many sessions are
    mechanical work a script can do in one call.

Token counts for usage come from the API usage the transcript records. Sizes of tool results
are estimated as characters / 4, and "carried" is an approximation; both are for ranking,
not billing.

Privacy: the report shows command families ("git diff", "pytest"), not full commands, and only
the last path components of files. Nothing is sent anywhere; the transcripts are read locally.

Usage:
    python transcript_audit.py [--root DIR] [--project TEXT] [--days N] [--top N]
                               [--min-sessions N] [--format text|json]

Exit code 0 whenever a report was printed, 2 for unusable arguments.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

CHARS_PER_TOKEN = 4

SUBCOMMAND_PROGRAMS = {
    "git", "npm", "pnpm", "yarn", "bun", "docker", "kubectl", "gh", "cargo", "go", "dotnet", "pio",
    "platformio", "uv", "poetry", "pipenv", "az", "gcloud", "terraform", "make", "npx", "bunx", "pip", "pip3",
    "brew", "apt", "apt-get", "systemctl", "helm", "ng", "nx", "turbo", "mvn", "gradle", "west", "idf.py",
    "ruff", "conda",
}
RUN_PROGRAMS = {("npm", "run"), ("pnpm", "run"), ("yarn", "run"), ("bun", "run"), ("uv", "run"),
                ("poetry", "run"), ("pipenv", "run"), ("npm", "exec"), ("pnpm", "exec"), ("pnpm", "dlx")}
PYTHONS = {"python", "python3", "py", "python.exe", "python3.exe"}
WRAPPERS = {"sudo", "time", "nice", "env", "command", "exec"}
VERBOSE_FAMILIES = re.compile(
    r"^(pytest|python -m (pytest|unittest|mypy|ruff)|tox|nox|mypy|ruff check|eslint|tsc|jest|vitest|"
    r"(npm|pnpm|yarn|bun) (test|run (test|lint|build|typecheck|check)\S*|lint|build)|npx (jest|vitest|tsc|eslint)|"
    r"pio (test|run)|cargo (test|build|check|clippy)|go (test|build|vet)|dotnet (test|build)|mvn|gradle|"
    r"make (test|check|lint|build))\b"
)
COVERED = [
    (re.compile(r"\bgit (status|diff|log)\b"), "git context: /ai-tools:commit and /ai-tools:pr-description "
                                               "collect this in one call (git_context.py)"),
    (VERBOSE_FAMILIES, "test/lint/build output: the quiet-run hook condenses it"),
]
VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--prefix", "--dir", "-w", "--workspace", "--filter",
                 "-p", "--project", "--manifest-path", "-f", "--file", "-n", "--namespace", "--context"}
SHELL_KEYWORDS = {"for", "while", "until", "if", "case", "do", "then", "{", "(", "function", "foreach", "ForEach-Object"}
READ_TOOLS = {"Read", "Grep", "Glob", "NotebookRead", "LS"}


# --- parsing -----------------------------------------------------------------------------------

def command_family(command: str) -> str:
    """'cd x && FOO=1 npm run test:unit -- -t a | tail' -> 'npm run test:unit'."""
    if not isinstance(command, str) or not command.strip():
        return "(empty)"
    segments = [s.strip() for s in re.split(r"&&|\|\||;|\n", command) if s.strip()]
    segment = next((s for s in segments if not re.match(r"^(cd|pushd|set|export)\b", s)), segments[0] if segments else "")
    segment = segment.split("|")[0].strip()
    try:
        # Windows paths: POSIX splitting would eat the backslashes in C:\Python312\python.exe.
        tokens = [t.strip("\"'") for t in shlex.split(segment, posix="\\" not in segment)]
    except ValueError:
        tokens = segment.split()
    while tokens and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]) or tokens[0] in WRAPPERS):
        tokens.pop(0)
    if not tokens:
        return "(shell builtin)"
    if tokens[0] in SHELL_KEYWORDS:
        return "(shell loop or conditional)"
    program = re.split(r"[\\/]", tokens[0])[-1]
    program = re.sub(r"\.(exe|cmd|bat)$", "", program, flags=re.I)
    rest = [t for t in tokens[1:]]
    if program in {p.replace(".exe", "") for p in PYTHONS}:
        args = [t for t in rest if not re.match(r"^-\d", t)]
        if len(args) >= 2 and args[0] == "-m":
            return f"python -m {args[1]}"
        script = next((t for t in args if t.endswith(".py")), "")
        return "python " + re.split(r"[\\/]", script)[-1] if script else "python"
    if program in SUBCOMMAND_PROGRAMS:
        words, skip = [], False
        for token in rest:
            if skip:
                skip = False
            elif token in VALUE_OPTIONS:
                skip = True  # `git -C repo status`: the option's value is not the subcommand
            elif not token.startswith("-"):
                words.append(token)
        if not words:
            return program
        if (program, words[0]) in RUN_PROGRAMS and len(words) > 1:
            return f"{program} {words[0]} {words[1]}"
        return f"{program} {words[0]}"
    return program


def path_tail(value: str, parts: int = 3) -> str:
    pieces = [p for p in re.split(r"[\\/]", str(value)) if p]
    tail = "/".join(pieces[-parts:])
    return ("…/" if len(pieces) > parts else "") + tail


def call_key(name: str, data: dict) -> tuple[str, str]:
    """(label, identity) for repeat detection; identity includes what changes the result."""
    if name == "Bash":
        command = str(data.get("command", ""))
        return f"Bash {command_family(command)}", command.strip()
    if name in {"Read", "NotebookRead"}:
        path = str(data.get("file_path") or data.get("notebook_path") or "")
        return f"{name} {path_tail(path)}", f"{path}|{data.get('offset')}|{data.get('limit')}"
    if name in {"Grep", "Glob"}:
        return f"{name} {str(data.get('pattern', ''))[:40]}", json.dumps(data, sort_keys=True)
    if name in {"Edit", "Write", "MultiEdit"}:
        return f"{name} {path_tail(str(data.get('file_path', '')))}", ""  # edits are not waste
    return name, ""


def result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(block.get("text", "")) for block in content if isinstance(block, dict))
    return ""


def step_label(name: str, data: dict) -> str:
    if name == "Bash":
        return command_family(str(data.get("command", "")))
    if name in READ_TOOLS:
        return name
    if name in {"Skill"}:
        return f"skill {data.get('skill', '')}"
    if name in {"Agent", "Task"}:
        return f"agent {data.get('subagent_type', 'general')}"
    return name


def parse_session(path: Path, since: float) -> dict | None:
    usage: dict[str, dict] = {}
    calls: dict[str, dict] = {}
    order: list[str] = []
    turn = 0
    boundaries: list[int] = []
    cost = 0.0
    first = last = None

    try:
        handle = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return None
    with handle:
        for raw in handle:
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue
            stamp = parse_time(entry.get("timestamp"))
            if stamp is not None:
                if stamp < since:
                    continue
                first = stamp if first is None else min(first, stamp)
                last = stamp if last is None else max(last, stamp)
            kind = entry.get("type")
            if kind == "cost-state":
                try:
                    cost = max(cost, float(entry.get("totalCostUSD") or 0))
                except (TypeError, ValueError):
                    pass
                continue
            if kind == "system" and entry.get("subtype") == "compact_boundary":
                boundaries.append(turn)
                continue
            message = entry.get("message")
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            if kind == "assistant":
                message_id = message.get("id") or entry.get("uuid")
                if message_id not in usage:
                    turn += 1
                if isinstance(message.get("usage"), dict):
                    usage[message_id] = message["usage"]
                for block in content if isinstance(content, list) else []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        data = block.get("input") if isinstance(block.get("input"), dict) else {}
                        calls[block.get("id")] = {"name": str(block.get("name", "?")), "input": data,
                                                  "turn": turn, "chars": 0, "error": False}
                        order.append(block.get("id"))
            elif kind == "user":
                for block in content if isinstance(content, list) else []:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        call = calls.get(block.get("tool_use_id"))
                        if call is not None:
                            text = result_text(block.get("content"))
                            call["chars"] = len(text)
                            call["error"] = bool(block.get("is_error"))
                            # The transcript may hold the command as typed or as rewritten by a hook,
                            # so condensation is read from the result itself.
                            call["condensed"] = text.lstrip().startswith("[quiet-run]")

    if not usage and not calls:
        return None
    for call in calls.values():
        end = next((b for b in boundaries if b > call["turn"]), turn)
        call["carried"] = call["chars"] // CHARS_PER_TOKEN * max(0, end - call["turn"])
    totals = Counter()
    for record in usage.values():
        for key in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            value = record.get(key)
            if isinstance(value, int):
                totals[key] += value
    return {
        "file": path,
        "subagent": "subagents" in path.parts,
        "turns": turn,
        "usage": totals,
        "cost": cost,
        "calls": [calls[i] for i in order if i in calls],
        "first": first,
        "last": last,
    }


def parse_time(value) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# --- analysis ----------------------------------------------------------------------------------

def ngrams(steps: list[str], sizes=(2, 3, 4)) -> list[tuple[str, ...]]:
    """Distinct step windows, in order of first appearance (a set would make ties random)."""
    found: dict[tuple[str, ...], None] = {}
    for i in range(len(steps)):
        for n in sizes:
            gram = tuple(steps[i:i + n])
            if len(gram) == n and len(set(gram)) > 1:  # "Read Read Read" is not a procedure
                found.setdefault(gram, None)
    return list(found)


def overlaps(gram: tuple[str, ...], kept: tuple[str, ...]) -> bool:
    """True when `gram` is part of `kept`, or the same window shifted by one step."""
    joined, other = " → ".join(gram), " → ".join(kept)
    return joined in other or gram[1:] == kept[:len(gram) - 1] or gram[:-1] == kept[len(kept) - len(gram) + 1:]


def coverage(label: str) -> str:
    return next((note for pattern, note in COVERED if pattern.search(label)), "")


def analyse(sessions: list[dict], top: int, min_sessions: int) -> dict:
    usage = Counter()
    cost = 0.0
    tools: dict[str, Counter] = defaultdict(Counter)
    families: dict[str, Counter] = defaultdict(Counter)
    family_sessions: dict[str, set] = defaultdict(set)
    repeats: Counter = Counter()
    repeat_sessions: dict[str, set] = defaultdict(set)
    sequences: Counter = Counter()
    first_seen: dict[tuple[str, ...], int] = {}
    largest = []
    skills, agents = Counter(), Counter()

    for index, session in enumerate(sessions):
        usage.update(session["usage"])
        cost += session["cost"]
        seen: Counter = Counter()
        steps = []
        for call in session["calls"]:
            name, data = call["name"], call["input"]
            tokens = call["chars"] // CHARS_PER_TOKEN
            bucket = tools[name]
            bucket["calls"] += 1
            bucket["tokens"] += tokens
            bucket["carried"] += call["carried"]
            bucket["errors"] += int(call["error"])
            if name == "Bash":
                family = command_family(str(data.get("command", "")))
                stats = families[family]
                stats["calls"] += 1
                stats["tokens"] += tokens
                stats["carried"] += call["carried"]
                if call.get("condensed"):
                    stats["condensed"] += 1
                else:
                    stats["raw_tokens"] += tokens
                family_sessions[family].add(index)
            if name == "Skill":
                skills[str(data.get("skill", "?"))] += 1
            if name in {"Agent", "Task"}:
                agents[str(data.get("subagent_type", "general-purpose"))] += 1
            label, identity = call_key(name, data)
            if identity:
                seen[(label, identity)] += 1
            steps.append(step_label(name, data))
            largest.append((tokens, label, session["file"].stem[:8]))
        for (label, _identity), count in seen.items():
            if count > 1:
                repeats[label] += count - 1
                repeat_sessions[label].add(index)
        for gram in ngrams(steps):
            sequences[gram] += 1
            first_seen.setdefault(gram, len(first_seen))

    def table(source: dict[str, Counter]) -> list[dict]:
        rows = [dict(name=name, **dict(stats)) for name, stats in source.items()]
        return sorted(rows, key=lambda r: (r.get("carried", 0), r.get("tokens", 0)), reverse=True)

    family_rows = table(families)
    for row in family_rows:
        row["sessions"] = len(family_sessions[row["name"]])
        row["note"] = coverage(row["name"])

    recurring: list[dict] = []
    ranked = sorted((g for g, n in sequences.items() if n >= min_sessions),
                    key=lambda g: (-sequences[g], -len(g), first_seen[g]))
    for gram in ranked:
        if any(overlaps(gram, tuple(kept["steps"])) for kept in recurring):
            continue
        notes = list(dict.fromkeys(coverage(step) for step in gram if coverage(step)))
        recurring.append({"steps": list(gram), "sessions": sequences[gram], "note": "; ".join(notes)})
        if len(recurring) >= top:
            break

    report = {
        "sessions": len(sessions),
        "subagent_sessions": sum(1 for s in sessions if s["subagent"]),
        "turns": sum(s["turns"] for s in sessions),
        "usage": dict(usage),
        "recorded_cost_usd": round(cost, 2),
        "tools": table(tools)[:top],
        "bash_families": family_rows[:top],
        "repeated_calls": [{"call": label, "extra_calls": n, "sessions": len(repeat_sessions[label])}
                           for label, n in repeats.most_common(top)],
        "recurring_sequences": recurring,
        "largest_results": [{"tokens": t, "call": label, "session": sid}
                            for t, label, sid in sorted(largest, reverse=True)[:top] if t],
        "skills": dict(skills.most_common(top)),
        "agents": dict(agents.most_common(top)),
    }
    report["suggestions"] = suggestions(report)
    return report


def suggestions(report: dict) -> list[str]:
    out = []
    # Short runs are printed unchanged by design; only large raw results mean the hook did not act.
    uncondensed = [r for r in report["bash_families"]
                   if VERBOSE_FAMILIES.search(r["name"]) and r.get("raw_tokens", 0) >= 2000]
    if uncondensed:
        names = ", ".join(r["name"] for r in uncondensed[:4])
        out.append(f"Test/lint/build output ({names}) reached the model in full, "
                   f"{sum(r['raw_tokens'] for r in uncondensed):,} tokens. The ai-tools quiet-run hook condenses it; "
                   f"check that the plugin is enabled and Python 3.7+ is on PATH, or whether the runner is "
                   f"one it does not recognise.")
    for row in report["recurring_sequences"][:3]:
        steps = " → ".join(row["steps"])
        if row["note"]:
            out.append(f"`{steps}` recurs in {row['sessions']} sessions - already covered: {row['note']}.")
        else:
            out.append(f"`{steps}` recurs in {row['sessions']} sessions: a script candidate. Write one that does "
                       f"these steps and prints only what the next decision needs.")
    reads = [r for r in report["repeated_calls"] if r["call"].startswith(("Read ", "Grep ", "Glob "))]
    if reads:
        out.append(f"The same reads repeat within sessions ({reads[0]['call']} and others): read once with a "
                   f"wider range, or delegate exploration to the explorer agent so only its summary is carried.")
    big = [r for r in report["largest_results"] if r["tokens"] >= 5000]
    if big:
        out.append(f"{len(big)} single tool results exceeded 5k tokens (largest: {big[0]['call']}, "
                   f"{big[0]['tokens']:,} tokens). Filter at the source: limit, grep, or a script that summarises.")
    return out


# --- output ------------------------------------------------------------------------------------

def human(n: float) -> str:
    n = float(n)
    for unit, size in (("M", 1e6), ("k", 1e3)):
        if abs(n) >= size:
            return f"{n / size:.1f}{unit}"
    return f"{int(n)}"


def render(report: dict, scope: str) -> str:
    out = [f"# token audit - {report['sessions']} transcripts ({report['subagent_sessions']} subagent), "
           f"{report['turns']} model turns - {scope}"]
    if not report["sessions"]:
        out.append("no transcripts matched; check --root, --project and --days")
        return "\n".join(out)
    u = report["usage"]
    line = (f"API usage: output {human(u.get('output_tokens', 0))}, input {human(u.get('input_tokens', 0))}, "
            f"cache write {human(u.get('cache_creation_input_tokens', 0))}, "
            f"cache read {human(u.get('cache_read_input_tokens', 0))}")
    if report["recorded_cost_usd"]:
        line += f"; cost recorded by Claude Code ${report['recorded_cost_usd']:.2f}"
    out.append(line)
    out.append("tool output is estimated at chars/4; `carried` = result tokens x later turns that re-read it.")

    def grid(title: str, headers: list[str], rows: list[list[str]]) -> None:
        if not rows:
            return
        out.append("")
        out.append(title)
        widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
        out.append("  " + "  ".join(h.ljust(w) for h, w in zip(headers, widths)).rstrip())
        for row in rows:
            out.append("  " + "  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip())

    grid("tool results by tool", ["tool", "calls", "errors", "result tok", "carried tok"],
         [[r["name"], str(r.get("calls", 0)), str(r.get("errors", 0)), human(r.get("tokens", 0)),
           human(r.get("carried", 0))] for r in report["tools"]])
    grid("shell command families", ["family", "calls", "sessions", "result tok", "carried tok", "note"],
         [[r["name"], str(r.get("calls", 0)), str(r["sessions"]), human(r.get("tokens", 0)),
           human(r.get("carried", 0)), (r["note"].split(":")[0] if r["note"] else "")]
          for r in report["bash_families"]])
    grid("identical calls repeated inside one session", ["call", "extra calls", "sessions"],
         [[r["call"], str(r["extra_calls"]), str(r["sessions"])] for r in report["repeated_calls"]])
    grid("recurring sequences across sessions", ["steps", "sessions", "already covered by"],
         [[" → ".join(r["steps"]), str(r["sessions"]), r["note"].split(":")[0] if r["note"] else "-"]
          for r in report["recurring_sequences"]])
    grid("largest single results", ["tokens", "call", "session"],
         [[human(r["tokens"]), r["call"], r["session"]] for r in report["largest_results"]])
    if report["skills"] or report["agents"]:
        out.append("")
        if report["skills"]:
            out.append("skills invoked: " + ", ".join(f"{k} x{v}" for k, v in report["skills"].items()))
        if report["agents"]:
            out.append("agents delegated: " + ", ".join(f"{k} x{v}" for k, v in report["agents"].items()))
    if report["suggestions"]:
        out.append("")
        out.append("suggestions (heuristic - confirm against the tables above):")
        out.extend(f"  {i}. {s}" for i, s in enumerate(report["suggestions"], start=1))
    return "\n".join(out)


def find_transcripts(root: Path, project: str) -> list[Path]:
    if not root.is_dir():
        return []
    files = []
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        if project and project.lower() not in directory.name.lower():
            continue
        files.extend(sorted(directory.rglob("*.jsonl")))
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path.home() / ".claude" / "projects",
                        help="transcript directory (default: ~/.claude/projects)")
    parser.add_argument("--project", default="", help="only project directories whose name contains this text")
    parser.add_argument("--here", action="store_true", help="only the project in the current directory")
    parser.add_argument("--days", type=float, default=30, help="only entries from the last N days (0 = all)")
    parser.add_argument("--top", type=int, default=12, help="rows per table")
    parser.add_argument("--min-sessions", type=int, default=3, help="a sequence must recur in this many transcripts")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    project = "" if args.project.strip() in {"$ARGUMENTS", "${ARGUMENTS}"} else args.project.strip()
    if args.here and not project:
        # Claude Code names a project's transcript directory after its path, with every
        # character that is not a letter or digit replaced by '-'.
        project = re.sub(r"[^A-Za-z0-9]", "-", str(Path.cwd()))
    since = time.time() - args.days * 86400 if args.days > 0 else 0.0
    sessions = [s for s in (parse_session(p, since) for p in find_transcripts(args.root.expanduser(), project)) if s]
    report = analyse(sessions, max(1, args.top), max(1, args.min_sessions))
    scope = f"{args.root}" + (f", project ~ {project!r}" if project else "") + \
        (f", last {args.days:g} days" if args.days > 0 else ", all time")
    if args.format == "json":
        print(json.dumps(dict(report, scope=scope), indent=2, default=str))
    else:
        print(render(report, scope))
    return 0


if __name__ == "__main__":
    sys.exit(main())
