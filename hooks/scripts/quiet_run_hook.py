#!/usr/bin/env python3
"""PreToolUse(Bash): route verbose test, lint, typecheck and build output through quiet_run.py.

A test run that prints 2 000 lines costs the same tokens whether it passed or not, and the
model needs perhaps 20 of them. This hook turns a recognised command into
`set -o pipefail; <command> 2>&1 | <python> quiet_run.py --label ...`, the same `updatedInput` pattern the Claude Code cost documentation
shows for test output. The original command stays first and runs unchanged in the user's
shell, so globs, `cd` and env prefixes behave as before; only what the model reads is
condensed, and the full log is kept on disk.

Unverified: whether Claude Code evaluates permission rules against the original command or the
rewritten one, and whether it asks separately about the appended `python quiet_run.py` segment
of a pipeline. Where a project allows only specific commands, a prompt for that segment would
defeat the purpose; the fix is an allow rule for it (see README, "The hooks").

It rewrites only when all of these hold, and otherwise prints nothing:
  * the last `&&` segment is a known test/lint/typecheck/build command, and any earlier
    segments are plain `cd <dir>`;
  * the command has no pipe, redirection, `;`, background `&`, subshell or newline - a
    command the model already shaped is left alone;
  * it does not look interactive or long-running (watch modes, dev servers, --help);
  * the call is not `run_in_background`, and neither AI_TOOLS_RAW=1 (prefixed to the command)
    nor AI_TOOLS_QUIET_RUN=0 (in the environment) asks for raw output.

It never decides permissions: no permissionDecision is returned, so the normal permission
flow still applies. Fails open: any unexpected input means no rewrite.

Runs inside pre_bash.py, after the command guard. Stdlib only; must keep parsing under Python 3.7
(run_hook.py's minimum).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys

# os.path rather than pathlib: this module is imported on every Bash call (see pre_bash.py) and
# pathlib is the slowest import it would need. Forward slashes, because the command runs in bash.
FILTER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "quiet_run.py").replace("\\", "/")

# Shell features that mean the model already shaped the output, or that a pipe would change
# the command's meaning. `&&` is the one operator allowed (after `cd` segments only).
SHAPED = re.compile(r"[|<>;`\n]|\$\(|(?<!&)&(?!&)")

ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
CD_SEGMENT = re.compile(r"^\s*cd\s+(\"[^\"]*\"|'[^']*'|[^\s\"']+)\s*$")

PY = r"(python3?|py(\s+-3(\.\d+)?)?|\.venv/(bin|Scripts)/python(\.exe)?|venv/(bin|Scripts)/python(\.exe)?)"
PY_TOOLS = r"(pytest|unittest|mypy|ruff|pylint|flake8|tox|nox|pyright)"
JS_SCRIPTS = r"(test|lint|typecheck|type-check|tsc|check|build|e2e|ci)([:\-][\w:\-]*)?"
# Bare `vitest` may start watch mode, so only `vitest run` qualifies.
JS_TOOLS = r"(jest|vitest\s+run|tsc|eslint|playwright\s+test|ng\s+(lint|build))"

RECOGNISED = re.compile(
    r"^(" + r"|".join([
        r"pytest", r"py\.test",
        PY + r"\s+-m\s+" + PY_TOOLS,
        r"(uv|poetry|pipenv|hatch|pdm)\s+run\s+(" + PY_TOOLS + r"|" + PY + r"\s+-m\s+" + PY_TOOLS + r")",
        r"tox", r"nox", r"mypy", r"pyright", r"pylint", r"flake8",
        r"ruff\s+check", r"ruff\s+format\s+--check", r"black\s+--check",
        r"(npm|pnpm|yarn|bun)\s+(test|t)",
        r"(npm|pnpm|yarn|bun)\s+run\s+" + JS_SCRIPTS,
        r"(pnpm|yarn)\s+" + JS_SCRIPTS,
        r"(npx|pnpm\s+exec|pnpm\s+dlx|yarn\s+exec|bunx)\s+" + JS_TOOLS,
        JS_TOOLS,
        r"(pio|platformio)\s+(test|run|check)",
        r"cargo\s+(test|build|check|clippy)",
        r"go\s+(test|build|vet)",
        r"dotnet\s+(test|build)",
        # Build and test goals only: `mvn spring-boot:run` or `gradlew bootRun` never end.
        r"(\./)?mvnw?(\.cmd)?\s+(-\S+\s+)*(clean\s+)?(test|verify|package|compile|install)",
        r"(\./)?gradlew?(\.bat)?\s+(-\S+\s+)*(clean\s+)?(test|check|build|assemble|lint\w*)",
        r"make\s+(test|check|lint|build|ci)\b",
    ]) + r")(\s|$)"
)

# Arguments that make a run interactive, endless or deliberately verbose.
UNSUITABLE_ARG = re.compile(
    r"watch|^-w$|^--ui$|^--serve$|^serve$|^dev$|^start$|^monitor$|^bootRun$|:run$|^--help$|^-h$"
    r"|^--version$|^-V$|^--pdb$|^--collect-only$|^--co$|^--list(-tests)?$|^-i$|^--interactive$"
)

OFF_VALUES = {"0", "false", "off", "no"}


def wrapped(command: str) -> str | None:
    """The rewritten command, or None when this command should run untouched."""
    if os.environ.get("AI_TOOLS_QUIET_RUN", "1").strip().lower() in OFF_VALUES:
        return None
    if not command.strip() or SHAPED.search(command):
        return None

    segments = command.split("&&")
    if any(not CD_SEGMENT.match(segment) for segment in segments[:-1]):
        return None

    try:
        tokens = shlex.split(segments[-1])
    except ValueError:
        return None

    while tokens and ENV_ASSIGNMENT.match(tokens[0]):
        name, _, value = tokens.pop(0).partition("=")
        if name == "AI_TOOLS_RAW" and value.strip().lower() not in OFF_VALUES:
            return None
        if name == "AI_TOOLS_QUIET_RUN" and value.strip().lower() in OFF_VALUES:
            return None

    if not tokens or any(UNSUITABLE_ARG.search(token) for token in tokens[1:]):
        return None
    if not RECOGNISED.match(" ".join(tokens)):
        return None

    if not sys.executable or not os.path.isfile(FILTER):
        return None

    label = " ".join(tokens)
    if len(label) > 80:
        label = label[:77] + "..."
    python = shlex.quote(sys.executable.replace("\\", "/"))
    script = shlex.quote(FILTER)
    # pipefail: the pipeline then exits with the runner's status instead of the filter's.
    return f"set -o pipefail; {command.rstrip()} 2>&1 | {python} {script} --label {shlex.quote(label)}"


def hook_output(tool_input: object) -> dict | None:
    """The PreToolUse answer that routes this Bash call through the filter, or None to leave it alone."""
    if not isinstance(tool_input, dict) or tool_input.get("run_in_background"):
        return None
    command = tool_input.get("command", "")
    if not isinstance(command, str):
        return None
    try:
        replacement = wrapped(command)
    except Exception:
        return None  # fail open
    if replacement is None:
        return None

    updated = dict(tool_input)
    updated["command"] = replacement
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "updatedInput": updated,
        }
    }


def main() -> None:
    try:
        payload = json.load(sys.stdin)
        output = hook_output(payload.get("tool_input", {}))
    except Exception:
        sys.exit(0)  # fail open

    if output is not None:
        print(json.dumps(output))
    sys.exit(0)


if __name__ == "__main__":
    main()
