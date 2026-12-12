#!/usr/bin/env python3
"""Measure what each toolkit component costs in context, and keep docs/COST-MODEL.md current.

The numbers in the cost model used to be counted by hand, so they drifted with every edit.
This script measures them from the component files (characters / 4, the same rough estimate
the document has always used) and renders the block between the GENERATED markers in
docs/COST-MODEL.md. `scripts/sync_copilot.py` calls it, so `sync_copilot.py --check` in CI
fails when the block is stale, exactly like the Copilot mirror.

Usage:
    python scripts/context_cost.py           # print the measured block
    python scripts/sync_copilot.py           # write it into docs/COST-MODEL.md
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _frontmatter import load  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
COST_MODEL = ROOT / "docs" / "COST-MODEL.md"
BEGIN = "<!-- BEGIN GENERATED: context-cost (python scripts/sync_copilot.py) -->"
END = "<!-- END GENERATED: context-cost -->"
CHARS_PER_TOKEN = 4
SCRIPT_SUFFIXES = {".py", ".ps1", ".sh"}


def tokens(chars: int) -> int:
    return round(chars / CHARS_PER_TOKEN)


def truthy(value: object) -> bool:
    return str(value).strip().lower() in {"true", "yes", "1", "on"}


def measure() -> dict:
    skills, commands, agents, rules, scripts = [], [], [], [], []

    for skill_dir in sorted(p for p in (ROOT / "skills").iterdir() if p.is_dir()):
        source = skill_dir / "SKILL.md"
        if not source.exists():
            continue
        meta, body = load(source)
        listing = len(skill_dir.name) + len(str(meta.get("description", ""))) + len(str(meta.get("when_to_use", "")))
        row = {"name": skill_dir.name, "listing": tokens(listing), "body": tokens(len(body))}
        (commands if truthy(meta.get("disable-model-invocation")) else skills).append(row)
        for script in sorted(skill_dir.rglob("*")):
            if script.suffix in SCRIPT_SUFFIXES and "__pycache__" not in script.parts and not script.name.startswith("test_"):
                scripts.append({"path": script.relative_to(ROOT).as_posix(), "size": tokens(len(script.read_bytes()))})

    for path in sorted((ROOT / "agents").glob("*.md")):
        meta, body = load(path)
        listing = len(str(meta.get("name", path.stem))) + len(str(meta.get("description", "")))
        agents.append({"name": path.stem, "listing": tokens(listing), "body": tokens(len(body)),
                       "model": str(meta.get("model", "inherit"))})

    for path in sorted((ROOT / "rules").glob("*.md")):
        _meta, body = load(path)
        rules.append({"name": path.stem, "body": tokens(len(body))})

    for script in sorted((ROOT / "hooks" / "scripts").glob("*.py")):
        scripts.append({"path": script.relative_to(ROOT).as_posix(), "size": tokens(len(script.read_bytes()))})

    return {"skills": skills, "commands": commands, "agents": agents, "rules": rules, "scripts": scripts}


def table(headers: list[str], rows: list[list[str]], right: set[int]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join("---:" if i in right else "---" for i in range(len(headers))) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return lines


def number(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def render(data: dict) -> str:
    always = sum(s["listing"] for s in data["skills"]) + sum(a["listing"] for a in data["agents"])
    out = [BEGIN, ""]
    out.append(f"**Always on — about {number(always)} tokens per session.** The only part of the plugin "
               f"present before anything is used: the listing line of each of the {len(data['skills'])} "
               f"model-invoked skills and {len(data['agents'])} agents, which is how the model decides to "
               "use them." + (f" The {len(data['commands'])} commands cost nothing until typed: "
                              "`disable-model-invocation` keeps them out of the listing."
                              if data["commands"] else ""))
    out.append("")
    out.append("**Rules** — paid once per session, per file type touched:")
    out.append("")
    out += table(["Rule", "~tokens"], [[f"`{r['name']}`", number(r["body"])]
                                       for r in sorted(data["rules"], key=lambda r: r["body"])], {1})
    out.append("")
    by_name = {r["name"]: r["body"] for r in data["rules"]}
    python_session = [n for n in ("python-coding-standards", "error-handling-patterns", "security-checklist")
                      if n in by_name]
    if python_session:
        out.append(f"A Python session touching `.py` files pays about "
                   f"{number(sum(by_name[n] for n in python_session))} tokens "
                   f"({' + '.join(python_session)}) and never the other "
                   f"{len(data['rules']) - len(python_session)} rules "
                   f"(about {number(sum(by_name.values()) - sum(by_name[n] for n in python_session))} tokens).")
        out.append("")
    out.append("**Skills and commands** — the listing is always on for skills; the body is paid only "
               "when it loads. Largest bodies first:")
    out.append("")
    rows = [[f"`{s['name']}`", "skill", number(s["listing"]), number(s["body"])] for s in data["skills"]]
    rows += [[f"`/ai-tools:{c['name']}`", "command", "0", number(c["body"])] for c in data["commands"]]
    rows.sort(key=lambda r: -int(r[3].replace(" ", "")))
    out += table(["Component", "Kind", "Listing ~tokens", "Body ~tokens"], rows, {2, 3})
    out.append("")
    out.append("**Agents** — the body is the agent's own system prompt, paid in its separate context:")
    out.append("")
    out += table(["Agent", "Model", "Listing ~tokens", "Prompt ~tokens"],
                 [[f"`{a['name']}`", a["model"], number(a["listing"]), number(a["body"])] for a in data["agents"]],
                 {2, 3})
    out.append("")
    total = sum(s["size"] for s in data["scripts"])
    out.append(f"**Scripts — 0 tokens.** {len(data['scripts'])} scripts (about {number(total)} tokens of "
               "source) run outside the context; only what they print is paid for. Moving a procedure from "
               "skill prose into a script moves its cost from every use to none.")
    out.append("")
    out.append(END)
    return "\n".join(out)


def updated_cost_model() -> str | None:
    """docs/COST-MODEL.md with the generated block refreshed, or None if it has no markers."""
    if not COST_MODEL.exists():
        return None
    text = COST_MODEL.read_text(encoding="utf-8")
    if BEGIN not in text or END not in text:
        return None
    head, rest = text.split(BEGIN, 1)
    _old, tail = rest.split(END, 1)
    return head + render(measure()) + tail


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    print(render(measure()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
