#!/usr/bin/env python3
"""PreToolUse(Bash) guard: block irreversible or policy-violating shell commands.

Reads the hook payload on stdin and prints a PreToolUse decision object on stdout.

Design rules for this file:
  * Fail open. Any unexpected input, and the command is allowed through - a guard that
    crashes must not be able to halt all work.
  * Deny only what is irreversible or explicitly forbidden by policy. Every additional
    pattern costs a false positive somewhere, and a guard that cries wolf gets disabled.
  * Never rewrite the command. Denying with a reason keeps the human in control.
"""

from __future__ import annotations

import json
import re
import sys
from bisect import bisect_right

# (compiled pattern, human-readable reason, suggested alternative)
RULES: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(r"\bgit\s+push\b(?=.*\s(--force|-f)(\s|$))(?!.*--force-with-lease)"),
        "force push overwrites remote history and can destroy a teammate's work",
        "use --force-with-lease, or push a new branch",
    ),
    (
        re.compile(r"\bgit\s+reset\s+(--hard|--merge)\b"),
        "hard reset discards committed and uncommitted work with no recovery path",
        "commit or stash first, then reset - or use 'git revert' to undo a commit safely",
    ),
    (
        re.compile(r"\bgit\s+clean\b.*\s-\w*f"),
        "git clean permanently deletes untracked files, including ones never committed",
        "review 'git clean -n' output and delete the specific paths yourself",
    ),
    (
        re.compile(r"\bgit\s+(checkout|restore)\s+(--\s+)?(\.|\*)(\s|$)"),
        "this discards every uncommitted change in the working tree",
        "stash first ('git stash push -m wip'), or restore the specific file",
    ),
    (
        re.compile(r"\bgit\s+branch\s+-D\b"),
        "force-deleting a branch drops commits that exist nowhere else",
        "use 'git branch -d' - it refuses only when commits would be lost",
    ),
    (
        re.compile(r"\bgit\s+(commit|rebase|merge|cherry-pick)\b.*--no-verify\b"),
        "--no-verify skips the project's own pre-commit checks",
        "fix what the hook reports, or run the check manually and explain why it is wrong",
    ),
    (
        re.compile(r"\bchmod\s+(-\w+\s+)*777\b"),
        "mode 777 makes the path world-writable",
        "grant the narrowest mode that works (644 for files, 755 for directories)",
    ),
    (
        re.compile(r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z|k|)sh\b"),
        "piping a downloaded script straight into a shell executes unreviewed remote code",
        "download to a file, read it, then run it",
    ),
    (
        re.compile(r"\bDROP\s+(TABLE|DATABASE|SCHEMA)\b", re.IGNORECASE),
        "dropping a table, database or schema destroys data irreversibly",
        "run it yourself against the intended environment, after a backup",
    ),
]

# `rm -rf` is only blocked when the target is dangerously broad; `rm -rf node_modules`
# is ordinary housekeeping and must stay allowed.
RM_RECURSIVE_FORCE = re.compile(r"\brm\s+(?:-\w+\s+)*-\w*r\w*")
# Targets that make a recursive delete catastrophic: filesystem root, home, a bare wildcard,
# the current or parent directory, or a Windows drive root.
_RM_PREFIX = r"\brm\s+(?:-\w+\s+)*"
_RM_TARGETS = "|".join(
    [
        r"/\s*$",
        r"/(?:bin|etc|usr|var|lib|home|opt|Users)\b",
        r"~(?:/\s*)?$",
        r"\$HOME(?:/\s*)?$",
        r"\*\s*$",
        r"\.\s*$",
        r"\.\.(?:/\s*)?$",
        r"[A-Za-z]:[\\/]?\s*$",
    ]
)
DANGEROUS_RM_TARGETS = re.compile(_RM_PREFIX + "(?:" + _RM_TARGETS + ")")

# PowerShell's recursive delete: `Remove-Item` and its aliases, with -Recurse and -Force (any
# accepted abbreviation), on a target as broad as the `rm -rf` ones above.
POWERSHELL_REMOVE = re.compile(
    r"(?:^|[\s\"'({])(?:Remove-Item|ri|rm|rd|rmdir|del|erase)\s", re.IGNORECASE
)
POWERSHELL_RECURSE = re.compile(r"(?:^|\s)-r(?:e(?:c(?:u(?:r(?:s(?:e)?)?)?)?)?)?(?=[\s:\"']|$)", re.IGNORECASE)
POWERSHELL_FORCE = re.compile(r"(?:^|\s)-fo(?:r(?:c(?:e)?)?)?(?=[\s:\"']|$)", re.IGNORECASE)
POWERSHELL_BROAD_TARGET = re.compile(
    r"^(?:[A-Za-z]:[\\/]?\*?|[\\/]\*?|~[\\/]?\*?|\$HOME[\\/]?\*?|\$env:USERPROFILE[\\/]?\*?"
    r"|\*|\.[\\/]?\*?|\.\.[\\/]?\*?)$",
    re.IGNORECASE,
)
_SEGMENT_SEPARATORS = re.compile(r"[|;&\n]")

# Reading secrets through the shell would bypass the file-path guard. Each read command is
# paired with a secret name in a bounded window after it, inside one pipeline segment, so the
# check stays linear in the command length. A secret named more than SECRET_READ_WINDOW
# characters after the command is not detected.
SECRET_READ_WINDOW = 300
SECRET_TARGET = re.compile(
    # `.env` must not be the tail of a longer name such as `process.env`.
    r"(?<![\w.])\.env(?!\.(example|sample|template|dist)\b)\b"
    r"|\.pem\b|\.p12\b|\.pfx\b|id_rsa\b|id_ed25519\b"
    r"|credentials\.json\b|service-account[^\s]{0,100}\.json\b",
    re.IGNORECASE,
)
# The command may be a path (`/bin/cat`), quoted, or run through `bash -c "..."`; a leading
# hyphen, dot or word character means it is part of another name (`git cat-file`).
SECRET_READ = re.compile(
    r"(?<![\w.-])(?:cat|bat|less|more|head|tail|nl|strings|xxd|type|Get-Content|gc|Select-String|sls)"
    r"(?:\.exe)?(?=[\s<\"'])",
    re.IGNORECASE,
)
# A copy reads only its source, so `Copy-Item .env.example .env` stays allowed.
COPY_COMMAND = re.compile(r"(?<![\w.-])(?:Copy-Item|cpi)(?=\s)", re.IGNORECASE)
COPY_PATH_PARAMETERS = {"-path", "-literalpath"}
COPY_VALUE_PARAMETERS = {"-destination", "-filter", "-include", "-exclude", "-credential", "-stream"}

# The project's virtual environment is mandatory; a bare `pip install` targets whatever
# interpreter happens to be first on PATH.
BARE_PIP_INSTALL = re.compile(r"(?<!\w)(?<!uv )pip3?\s+install\b")
VENV_PIP_MARKERS = re.compile(
    r"(\.venv|venv|env)[\\/](bin|Scripts)[\\/]|^\s*uv\s|\buv\s+pip\b|\buv\s+add\b"
    r"|VIRTUAL_ENV|--user\b|\bpipx\b|\bdocker\b|\bpoetry\s+(add|install)\b"
)


def deny(reason: str, alternative: str) -> None:
    """Emit a deny decision and exit successfully - exit code 0 with JSON is the
    documented way to return a PreToolUse decision."""
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"Blocked by ai-tools guard: {reason}. Instead: {alternative}.",
            }
        },
        sys.stdout,
    )
    sys.exit(0)


def segments(command: str) -> list[str]:
    return [part for part in _SEGMENT_SEPARATORS.split(command) if part.strip()]


def is_broad_powershell_delete(segment: str) -> bool:
    if not (
        POWERSHELL_REMOVE.search(segment) and POWERSHELL_RECURSE.search(segment) and POWERSHELL_FORCE.search(segment)
    ):
        return False
    command = POWERSHELL_REMOVE.search(segment)
    arguments = segment[command.end() :].split() if command else []
    return any(POWERSHELL_BROAD_TARGET.match(arg.strip("'\"")) for arg in arguments if not arg.startswith("-"))


def copy_item_source(segment: str) -> str | None:
    """The file `Copy-Item` reads: the -Path/-LiteralPath value, else the first positional argument."""
    match = COPY_COMMAND.search(segment)
    if not match:
        return None
    tokens = segment[match.end() :].split()
    positional = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        lowered = token.lower()
        if lowered in COPY_PATH_PARAMETERS:
            return tokens[index + 1].strip("'\"") if index + 1 < len(tokens) else None
        if token.startswith("-"):
            index += 2 if lowered in COPY_VALUE_PARAMETERS else 1
            continue
        if positional is None:
            positional = token.strip("'\"")
        index += 1
    return positional


def reads_secret(command: str) -> bool:
    for segment in segments(command):
        # Two linear scans, then the nearest read command before each secret name.
        read_ends = [read.end() for read in SECRET_READ.finditer(segment)]
        if read_ends:
            for target in SECRET_TARGET.finditer(segment):
                nearest = bisect_right(read_ends, target.start()) - 1
                if nearest >= 0 and target.start() - read_ends[nearest] <= SECRET_READ_WINDOW:
                    return True
        source = copy_item_source(segment)
        if source and SECRET_TARGET.search(source):
            return True
    return False


def check(command: str) -> tuple[str, str] | None:
    """The (reason, alternative) of the first rule this command breaks, or None when it is allowed."""
    for pattern, reason, alternative in RULES:
        if pattern.search(command):
            return reason, alternative

    if RM_RECURSIVE_FORCE.search(command) and DANGEROUS_RM_TARGETS.search(command):
        return (
            "recursive delete of a root, home or wildcard path",
            "delete the specific directory by its full relative path",
        )

    if any(is_broad_powershell_delete(segment) for segment in segments(command)):
        return (
            "recursive delete of a root, home or wildcard path",
            "delete the specific directory by its full relative path",
        )

    if reads_secret(command):
        return (
            "this reads a file that holds credentials",
            "read the variable names from the .env.example file, and keep the values in the environment",
        )

    if BARE_PIP_INSTALL.search(command) and not VENV_PIP_MARKERS.search(command):
        return (
            "pip install outside the project virtual environment pollutes the system interpreter",
            "activate the project venv first, or call it explicitly "
            "(.venv/bin/python -m pip install ... / .venv\\Scripts\\python -m pip install ...)",
        )

    return None


def command_of(payload: object) -> str | None:
    """The command string of a Bash/PowerShell payload, or None when there is nothing to check."""
    if not isinstance(payload, dict):
        return None
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return command if isinstance(command, str) and command.strip() else None


def main() -> None:
    try:
        command = command_of(json.load(sys.stdin))
    except Exception:
        sys.exit(0)  # fail open

    if command is None:
        sys.exit(0)

    blocked = check(command)
    if blocked:
        deny(*blocked)

    sys.exit(0)


if __name__ == "__main__":
    main()
