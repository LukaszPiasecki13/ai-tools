#!/usr/bin/env python3
"""PreToolUse(Bash|PowerShell): the command guard, then the test-output condenser, in one process.

They used to be two handlers, so every Bash call started two interpreters (four, counting the
version probe each one ran first). Claude Code runs the handlers of one event in parallel, and
how it combines one handler's deny with another's `updatedInput` is not documented. Here the
order is explicit instead:

  1. `guard_bash.check` - a deny ends the hook; nothing is rewritten.
  2. `quiet_run_hook.hook_output` - Bash only. A PowerShell command is never rewritten: the
     rewrite is bash syntax (`set -o pipefail; ... | python quiet_run.py`). A payload with no
     `tool_name` is treated as Bash, which is what the condenser did when it had its own
     `Bash` matcher.

Both modules still run on their own (`python guard_bash.py`, `python quiet_run_hook.py`) and
keep their own tests. Fails open: unexpected input means no decision and no rewrite.

Stdlib only; must keep parsing under Python 3.7 (run_hook.py's minimum).
"""

from __future__ import annotations

import json
import sys

import guard_bash
import quiet_run_hook


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        sys.exit(0)  # fail open
    if not isinstance(payload, dict):
        sys.exit(0)

    command = guard_bash.command_of(payload)
    if command is None:
        sys.exit(0)

    blocked = guard_bash.check(command)
    if blocked:
        guard_bash.deny(*blocked)  # prints the decision and exits

    if payload.get("tool_name", "Bash") != "Bash":
        sys.exit(0)

    output = quiet_run_hook.hook_output(payload.get("tool_input"))
    if output is not None:
        print(json.dumps(output))
    sys.exit(0)


if __name__ == "__main__":
    main()
