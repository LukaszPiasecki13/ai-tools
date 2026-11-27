#!/usr/bin/env python3
"""PreToolUse(Read|Edit|Write|NotebookEdit|Grep|Glob) guard: keep credential files out of the
context window.

A secret that reaches the transcript is a secret that must be rotated. `.gitignore` prevents
a commit; it does nothing about a read. This guard is the read-side half.

It ships with the plugin, so the protection follows the toolkit into every project instead of
depending on each repository remembering to configure `permissions.deny`.

Grep and Glob are blocked only when their target names a credential file (`path`, `glob`, or
the Glob `pattern`). Grep's `pattern` is the text being searched for, never a path, so searching
code for `.env` stays allowed. A Grep over a whole directory is not blocked: the guard catches
explicit targets, it does not inspect search results.

Fails open on unexpected input: a guard that crashes must not halt all work.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import PurePosixPath

# Files that are safe by construction: they carry variable names, never values.
SAFE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".schema", ".md")

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(^|/)\.env(\.[\w.-]+)?$", re.IGNORECASE), "environment file with secret values"),
    (re.compile(r"\.(pem|key|p12|pfx|jks|keystore)$", re.IGNORECASE), "private key or certificate store"),
    (re.compile(r"(^|/)id_(rsa|dsa|ecdsa|ed25519)$", re.IGNORECASE), "SSH private key"),
    (re.compile(r"(^|/)\.npmrc$|(^|/)\.pypirc$|(^|/)\.netrc$", re.IGNORECASE), "package registry credentials"),
    (re.compile(r"service[-_]account[\w-]*\.json$", re.IGNORECASE), "service account key"),
    (re.compile(r"(^|/)credentials(\.json|\.yaml|\.yml)?$", re.IGNORECASE), "credentials file"),
    (re.compile(r"(^|/)secrets?\.(json|ya?ml|toml|ini)$", re.IGNORECASE), "secrets file"),
    (
        re.compile(r"(^|/)\.aws/credentials$|(^|/)\.docker/config\.json$", re.IGNORECASE),
        "cloud provider credentials",
    ),
    (re.compile(r"(^|/)settings\.local\.json$", re.IGNORECASE), "machine-local settings, may hold tokens"),
]

# Which tool_input fields name a file, per tool. Grep's `pattern` is deliberately absent.
PATH_FIELDS: dict[str, tuple[str, ...]] = {
    "NotebookEdit": ("notebook_path",),
    "Grep": ("path", "glob"),
    "Glob": ("pattern", "path"),
}
DEFAULT_PATH_FIELDS = ("file_path",)

MAX_BRACE_VARIANTS = 256
TOO_COMPLEX = "pattern too complex to inspect for credential files"

_BRACES = re.compile(r"\{([^{}]*)\}")
_WILDCARDS = re.compile(r"[*?\[\]]")
# Windows ignores a trailing dot or space and lets `name::$DATA` address the file's main stream.
# Stripped with str methods, not a regex: a quadratic pattern on a long run of spaces would
# outlast the hook timeout, and a timed-out hook lets the call through.
_DATA_STREAM = "::$DATA"


def candidate_paths(tool_name: str, tool_input: dict) -> list[str]:
    """String values of the fields that name a file for this tool."""
    fields = PATH_FIELDS.get(tool_name, DEFAULT_PATH_FIELDS)
    return [value for value in (tool_input.get(field) for field in fields) if isinstance(value, str) and value]


def expand_braces(raw: str) -> list[str] | None:
    """Expand glob alternatives: `*.{pem,key}` -> `*.pem`, `*.key`.

    Each group multiplies the variants, so the expansion is capped: None means the pattern is
    too complex to inspect, and the caller treats that as a block rather than a timeout that
    would let the call through."""
    variants = [raw]
    while any(_BRACES.search(variant) for variant in variants):
        expanded: list[str] = []
        for variant in variants:
            match = _BRACES.search(variant)
            if not match:
                expanded.append(variant)
                continue
            head, tail = variant[: match.start()], variant[match.end() :]
            expanded += [head + option + tail for option in match.group(1).split(",")]
            if len(expanded) > MAX_BRACE_VARIANTS:
                return None
        variants = expanded
    return variants


def normalize_path(raw: str) -> str:
    """Comparable form of a path or glob: forward slashes, wildcards dropped, Windows aliases removed."""
    text = _WILDCARDS.sub("", raw.replace("\\", "/")).rstrip(". ")
    if text.upper().endswith(_DATA_STREAM):
        text = text[: -len(_DATA_STREAM)].rstrip(". ")
    return str(PurePosixPath(text)) if text else ""


def secret_description(path: str) -> str | None:
    if not path or path.lower().endswith(SAFE_SUFFIXES):
        return None
    for pattern, description in SECRET_PATTERNS:
        if pattern.search(path):
            return description
    return None


def find_secret(tool_name: str, tool_input: dict) -> tuple[str, str] | None:
    for raw in candidate_paths(tool_name, tool_input):
        variants = expand_braces(raw)
        if variants is None:
            return normalize_path(raw)[:80], TOO_COMPLEX
        for variant in variants:
            normalized = normalize_path(variant)
            description = secret_description(normalized)
            if description:
                return normalized, description
    return None


def main() -> None:
    try:
        payload = json.load(sys.stdin)
        tool_input = payload.get("tool_input") or {}
        tool_name = payload.get("tool_name") or ""
        found = find_secret(tool_name, tool_input) if isinstance(tool_input, dict) else None
    except Exception:
        sys.exit(0)

    if not found:
        sys.exit(0)

    path, description = found
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": (
                    f"Blocked by ai-tools guard: {path} is a {description}. "
                    "Reading it would put credentials in the transcript. "
                    "Use the matching .example file for the variable names, and read "
                    "values from the environment at runtime. If this file genuinely "
                    "holds no secrets, say so and the user can allow it explicitly."
                ),
            }
        },
        sys.stdout,
    )
    sys.exit(0)


if __name__ == "__main__":
    main()
