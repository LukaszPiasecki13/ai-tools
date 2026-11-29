#!/usr/bin/env python3
"""Condense the output of a test, lint, typecheck or build run before it reaches the model.

The PreToolUse hook `quiet_run_hook.py` appends `2>&1 | python quiet_run.py --label ...` to a
recognised command, so the original command still runs first, natively, in the user's shell.
This filter reads the merged output from stdin and prints one of two things:

  * the output unchanged, when it is short (at most AI_TOOLS_QUIET_LINES lines, default 40);
  * a condensed view: a header naming the inferred status and the full log file, the runner's
    summary lines, the failure lines (test ids, assertions, file:line diagnostics), and the
    last lines of the run.

Nothing is lost: the complete output, ANSI colours stripped, is written to a log file under
the system temp directory, and the header names it so the agent can Read or grep it.

The hook prefixes the command with `set -o pipefail`, so the pipeline's exit status is the
runner's own and this filter always exits 0 on its own account: it must never replace the
runner's result with a guess. The status it prints in the header is inferred from the output
and exists only to decide how much to show; the exit code the shell reports is the truth.

Fail open: if anything here breaks, whatever was read is printed unchanged and the rest of
stdin is copied through, so a bug in this file can never hide a test result.

Stdlib only; must keep parsing under Python 3.7 (the hook probe's minimum).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import time
from pathlib import Path

PASSTHROUGH_LINES = 40
MAX_FAILURE_LINES = 120
TAIL_LINES = 15
SUCCESS_TAIL_LINES = 5
KEEP_LOGS = 30
MAX_LINES_IN_MEMORY = 500_000

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")

# Lines that summarise a run. Always shown when the output is condensed.
SUMMARY = re.compile(
    r"|".join([
        r"^=+ .*\b(passed|failed|errors?|skipped|no tests ran)\b.* =+$",   # pytest
        r"^\d+ (passed|failed|errors?)\b.* in [\d.]+s",                       # pytest -q
        r"^(Ran \d+ tests? in |OK( \(|$)|FAILED \((failures|errors)=)",     # unittest
        r"^\s*(Tests?|Test Suites|Test Files|Snapshots):\s+\d",              # jest / vitest
        r"^\s*Tests\s+\d+ (passed|failed)",                                  # vitest
        r"^test result: ",                                                   # cargo
        r"^(ok|FAIL)\s+\S+\s+[\d.]+s",                                       # go test
        r"^\s*[✖×x] \d+ problems?",                                          # eslint
        r"\bFound \d+ errors?\b",                                            # tsc / mypy / ruff
        r"^Success: no issues found",                                        # mypy
        r"^All checks passed!?$",                                            # ruff
        r"^\s*\d+ (passing|failing|pending)\b",                              # mocha
        r"^(Build succeeded|Build FAILED)\.?$",                              # dotnet
        r"^\s*(Passed|Failed)!\s+-\s+Failed:",                               # dotnet test
        r"^BUILD (SUCCESS|FAILURE)\b",                                       # maven
        r"^BUILD (SUCCESSFUL|FAILED) in ",                                   # gradle
        r"^=+ \[(SUCCESS|FAILED|PASSED)\] Took ",                            # platformio
        r"^\s*\d+ (Test Cases|Tests)\b.*\d+ (Failed|Succeeded)",             # platformio test
    ]),
)

# Lines that carry a failure: where it is and what was expected.
FAILURE = re.compile(
    r"|".join([
        r"^(FAILED|ERROR) \S",                          # pytest short summary
        r"^E\s{2,}\S",                                  # pytest assertion detail
        r"^_{3,} .+ _{3,}$",                            # pytest test header
        r"^(FAIL|ERROR): \S",                           # unittest
        r"^Traceback \(most recent call last\)",
        r"^\s*File \"[^\"]+\", line \d+",               # python traceback frame
        r"^\w*(Error|Exception)(: |$)",                 # python exception line
        r"^\s*AssertionError\b",
        r"^\S+\.py:\d+: \w*(Error|Exception)?",         # pytest location line
        r"●\s",                                         # jest failure header
        r"^\s*(✕|×|✗)\s",                               # jest / vitest / mocha failed test
        r"^\s*(FAIL|×)\s+\S+\.(t|j)sx?\b",              # jest / vitest failed file
        r"^\s*(Expected|Received)( value)?:",           # jest diff
        r"^\s*❯ \S+:\d+:\d+",                           # vitest location
        r"^\s*>\s*\d+\s*\|",                             # jest / vitest code frame
        r"^\s+at (?!.*node_modules).*\S+\.[cm]?[jt]sx?:\d+:\d+\)?$",  # first-party stack frame
        r"\berror TS\d+:",                              # tsc
        r"^\s+\d+:\d+\s+(error|warning)\s",             # eslint stylish
        r"^[^\s:][^:]*:\d+(:\d+)?: (error|warning|note|[A-Z]+\d+)\b",  # mypy / ruff / flake8 / gcc
        r"^[^\s:][^:]*:\d+:\d+: [A-Z]\d{3,4} ",         # ruff concise / pylint
        r"\bundefined reference to\b",                  # linker
        r"^error(\[E\d+\])?: ",                         # cargo / rustc
        r"^\s+--> \S+:\d+:\d+",                         # rustc location
        r"^test \S+ \.\.\. FAILED$",                    # cargo test
        r"\bpanicked at\b",
        r"^--- FAIL: ",                                 # go test
        r"^\s+\S+_test\.go:\d+:",                       # go test location
        r"^npm (ERR!|error) ",
        r"\berror (CS|MSB|NU)\d+:",                     # dotnet
        r"^\s*Failed \S+ \[",                           # dotnet test
        r"^\[ERROR\] ",                                 # maven
        r"^\s*\S+:\d+:\S*FAIL",                         # unity (platformio test)
    ]),
)

# Runner summaries that say the run failed. These outrank everything else: a passing run can
# print `ERROR connecting to cache` mid-way, but it does not print `1 failed` in its summary.
SUMMARY_FAILED = re.compile(
    r"|".join([
        r"^=+ .*\b\d+ (failed|errors?)\b.* =+$",
        r"^(\d+ passed, )?\d+ (failed|errors?)\b.* in [\d.]+s",
        r"^FAILED \((failures|errors)=",
        r"^\s*Tests?:\s+.*\b\d+ failed\b",
        r"^\s*Test (Suites|Files):\s+.*\b\d+ failed\b",
        r"^\s*Tests\s+\d+ failed\b",
        r"^test result: FAILED",
        r"^--- FAIL: ",
        r"^\s*[✖×x] \d+ problems? \(\d+ errors?",
        r"\bFound [1-9]\d* errors?\b",
        r"^Build FAILED",
        r"^BUILD (FAILURE|FAILED)\b",
        r"^\s*Failed!\s+-\s+Failed:\s+[1-9]",
        r"^=+ \[FAILED\] ",
        r"^\s*\d+ failing\b",
    ]),
)

# Weaker evidence, used only when no runner summary says pass or fail: tools that print bare
# diagnostics and no summary (flake8, older tsc, a crash before the runner started).
WEAK_FAILED = re.compile(
    r"|".join([
        r"^FAIL\s+\S+",
        r"\berror TS\d+:",
        r"^[^\s:][^:]*:\d+(:\d+)?: (error\b|[A-Z]\d{3,4}\b)",
        r"^error(\[E\d+\])?: ",
        r"^npm (ERR!|error) ",
        r"\berror (CS|MSB)\d+:",
        r"^(ERROR|FAILED) \S",
        r"^Traceback \(most recent call last\)",
        r"^\w*(Error|Exception): ",
        r"^panic: ",
        r"(command not found|is not recognized as an internal or external command)",
        r"^(bash|sh|zsh): .*: (No such file or directory|Permission denied)",
    ]),
)

ESLINT_DIAGNOSTIC = re.compile(r"^\s+\d+:\d+\s+(error|warning)\s")

PASSED_RUN = re.compile(
    r"^=+ .*\b\d+ passed\b.* =+$|^\d+ passed\b.* in [\d.]+s|^OK( \(|$)|^\s*Tests:\s+\d+ passed|^test result: ok|^ok\s+\S+"
    r"|^Success: no issues found|^All checks passed|^Build succeeded|^BUILD SUCCESS"
    r"|^=+ \[(SUCCESS|PASSED)\] "
)


def clean(raw: str) -> str:
    """Strip ANSI escapes and keep only what a terminal would show after carriage returns."""
    line = ANSI.sub("", raw.rstrip("\n"))
    if "\r" in line:
        parts = [p for p in line.split("\r") if p.strip()]
        line = parts[-1] if parts else ""
    return line.rstrip()


def infer_status(lines: list[str]) -> str:
    """FAILED, PASSED or UNKNOWN, by evidence strength: runner summary, then weak signals."""
    if any(SUMMARY_FAILED.search(line) for line in lines):
        return "FAILED"
    if any(PASSED_RUN.search(line) for line in lines):
        return "PASSED"
    if any(WEAK_FAILED.search(line) for line in lines):
        return "FAILED"
    return "UNKNOWN"


def condense(lines: list[str], status: str) -> list[str]:
    """Pick the summary, failure and tail lines worth showing, in original order."""
    keep: set[int] = set()
    summary = [i for i, line in enumerate(lines) if SUMMARY.search(line)]
    keep.update(summary)

    failures: list[int] = []
    if status != "PASSED":
        for i, line in enumerate(lines):
            if FAILURE.search(line):
                failures.append(i)
                # pytest shows the failing source line with '>' just before the 'E' lines.
                if line.startswith("E ") and i > 0 and lines[i - 1].startswith(">"):
                    failures.append(i - 1)
                # eslint (stylish) prints the file once, above its indented diagnostics.
                if ESLINT_DIAGNOSTIC.match(line):
                    header = next((j for j in range(i - 1, -1, -1) if lines[j] and not lines[j][0].isspace()), None)
                    if header is not None:
                        failures.append(header)
    failures = sorted(set(failures))
    omitted = max(0, len(failures) - MAX_FAILURE_LINES)
    keep.update(failures[:MAX_FAILURE_LINES])

    tail_size = TAIL_LINES if status != "PASSED" else SUCCESS_TAIL_LINES
    tail_start = max(0, len(lines) - tail_size)

    shown: list[str] = []
    previous = None
    for i in sorted(k for k in keep if k < tail_start):
        if lines[i] != previous:
            shown.append(lines[i])
        previous = lines[i]
    if omitted:
        shown.append(f"[quiet-run] ... {omitted} more failure lines in the full log")
    if tail_start < len(lines):
        shown.append(f"[quiet-run] --- last {len(lines) - tail_start} lines ---")
        shown.extend(lines[tail_start:])
    return shown


def log_directory() -> Path:
    directory = Path(tempfile.gettempdir()) / "ai-tools-quiet-run"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def prune(directory: Path) -> None:
    try:
        logs = sorted(directory.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in logs[KEEP_LOGS:]:
            old.unlink()
    except OSError:
        pass


def slug(label: str) -> str:
    words = re.sub(r"[^A-Za-z0-9]+", "-", label).strip("-").lower()
    return words[:40] or "run"


def threshold() -> int:
    try:
        return max(5, int(os.environ.get("AI_TOOLS_QUIET_LINES", PASSTHROUGH_LINES)))
    except ValueError:
        return PASSTHROUGH_LINES


def write(text: str) -> None:
    sys.stdout.write(text + "\n")


def run(label: str, stream, lines: list[str]) -> int:
    """Filter `stream`; `lines` is the caller's buffer, so a crash can still print it."""
    limit = threshold()
    total = 0
    log_path = None
    log = None
    started = time.time()

    try:
        for raw in stream:
            line = clean(raw)
            total += 1
            if len(lines) < MAX_LINES_IN_MEMORY:
                lines.append(line)
            if log is None and total > limit:
                directory = log_directory()
                prune(directory)
                log_path = directory / f"{time.strftime('%Y%m%d-%H%M%S')}-{slug(label)}.log"
                log = open(log_path, "w", encoding="utf-8", errors="replace")
                log.write("\n".join(lines) + "\n")
                # Printed before the run ends, so a timeout still leaves the log path behind.
                write(f"[quiet-run] {label}: output is long; condensing. Full log: {log_path}")
                sys.stdout.flush()
            elif log is not None:
                log.write(line + "\n")
    finally:
        if log is not None:
            log.close()

    status = infer_status(lines)

    if log is None:
        for line in lines:
            write(line)
        return 0

    shown = condense(lines, status)
    elapsed = time.time() - started
    write(
        f"[quiet-run] status {status} (read from the output; the exit code is the runner's own) - "
        f"{total} lines in {elapsed:.0f}s, {len(shown)} shown."
    )
    write(
        "[quiet-run] Read or grep the full log above for detail; prefix the command with "
        "AI_TOOLS_RAW=1 to get raw output."
    )
    for line in shown:
        write(line)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label", default="command", help="the command being filtered, for the header")
    args = parser.parse_args()

    for channel in (sys.stdout, sys.stdin):
        try:
            channel.reconfigure(encoding="utf-8", errors="replace")  # cp1252 consoles on Windows
        except (AttributeError, ValueError):
            pass

    lines: list[str] = []
    try:
        return run(args.label, sys.stdin, lines)
    except Exception as exc:  # fail open: never swallow test output
        write(f"[quiet-run] filter error ({exc.__class__.__name__}); unfiltered output follows")
        for line in lines:
            write(line)
        for raw in sys.stdin:
            sys.stdout.write(raw)
        return 0


if __name__ == "__main__":
    sys.exit(main())
