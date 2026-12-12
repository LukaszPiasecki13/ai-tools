<!-- GENERATED FILE - DO NOT EDIT.
     Source: CLAUDE.md
     Regenerate: python scripts/sync_copilot.py -->

# AI Toolkit — working on this repository

This repository **is** a Claude Code plugin. It is not a project that uses a toolkit; it is
the toolkit. Everything here is distributed to other repositories, so a mistake in this repo
shows up in every project that installs it.

## Source of truth

| Directory | Contains | Reaches a project via |
|-----------|----------|------------------------|
| `agents/` | Subagent definitions | the plugin |
| `skills/` | Skills and slash commands | the plugin |
| `hooks/` | Enforcement hooks + their scripts | the plugin |
| `rules/` | Path-scoped coding standards | `scripts/install.py` (plugins cannot carry rules) |
| `templates/` | Project `CLAUDE.md`, settings, MCP config | copied by `onboard-project` |
| `.github/instructions|agents|skills/` | **Generated** Copilot mirror | never edited by hand |

`.github/` under those three directories and `.github/copilot-instructions.md` are build
output. Edit the source, then run `python scripts/sync_copilot.py`. CI fails on drift.

## Before every commit

```bash
pytest                          # toolkit validation + hook behaviour
python scripts/sync_copilot.py  # regenerate the mirror + docs/CATALOG.md
```

Tests: `tests/test_validate.py` (runs `scripts/validate_toolkit.py` — schemas, manifests,
links, secrets) and `tests/test_hooks.py` (hook deny/allow cases). Both are plain
`unittest.TestCase` classes with zero dependencies, so CI runs the same suite via
`python -m unittest discover -s tests`; `pytest` is the local default.

## Which mechanism to use

Getting this wrong is the most expensive mistake in this repo: it either burns context on
every session or silently never loads.

| Use | When | Cost |
|-----|------|------|
| **Rule** (`rules/`) | An invariant for a file type that must hold every time that type is touched | Loads whenever a matching file is read — keep it short |
| **Skill** (`skills/`) | Know-how for a technology or a procedure, needed only sometimes | Loads on description match — free until used |
| **Command** (a skill with `disable-model-invocation: true`) | A repeatable action the user starts deliberately | Loads only when typed |
| **Agent** (`agents/`) | Work that deserves its own context window and tool restrictions | A separate context; isolates cost |
| **Hook** (`hooks/`) | A rule that must hold regardless of what the model decides | Runs every matching event — keep it fast and fail-open |

Two corollaries:

- A "never" that actually matters belongs in a **hook**, not in prose. Instructions are
  context, not enforcement.
- Framework-specific guidance belongs in a **skill**, not a rule. Angular detail loaded while
  editing a React file is pure waste.
- A step with one right answer that a parser can find belongs in a **script**, not in the
  model's turns. See "Scripts before the model" below.

## Model policy

Assign the cheapest model that does the job correctly, and say why in the agent file. Set
`effort` explicitly next to `model`: the default differs per model and the levels are not
comparable across generations, so an agent without it changes behaviour when an alias moves.

| Model | Effort | For | Agents |
|-------|--------|-----|--------|
| `haiku` | `low` | Search, retrieval, summarizing | `explorer` |
| `sonnet` | `medium` | Test design and other multistep coding | `test-writer` |
| `sonnet` | `high` | Review judgment, hardware risk | `code-reviewer`, `esp32-firmware-engineer` |
| `opus` | — | Reserve for genuinely hard architecture work; not set as a default anywhere | — |

Never put a reasoning-heavy agent on `haiku` to save tokens. A missed defect costs more than
the model did. Lower effort before switching to a smaller model, and never run an agent that
writes code at `low`: it then skips verification more often.

## Authoring standards

**Agents.** `name` matches the filename. `description` states when to delegate — it is the
only thing the router sees. Grant the narrowest `tools` set that works; a reviewer that can
write is not a reviewer.

**Skills.** `description` decides whether the skill is ever used: name the trigger words a
real prompt would contain. `description` + `when_to_use` must stay under 1536 characters.
Use `${CLAUDE_SKILL_DIR}` for paths inside the skill, never a repo-relative path.

**Scripts before the model.** If a skill has the model run the same commands, collect the same
facts or read the same files every time, write a script (stdlib-only Python, in the skill's
`scripts/`) that does it in one call and prints only what the next decision needs; inject it with
`` !`python3 "${CLAUDE_SKILL_DIR}/scripts/x.py" ...` `` (probe `python3`, `python`, `py -3`, and
fall back to a plain `echo`, never a non-zero exit, which aborts the skill). Rules: a script reports,
the model decides; say what was left out and where to get it; exit 0 whenever a report was printed;
UTF-8 output and `pathlib` for Windows; a test in `tests/`. The validator rejects a missing
`${CLAUDE_SKILL_DIR}` target and a non-standard-library import. `/ai-tools:token-audit` finds the next
candidate from real transcripts; the reasoning is in `docs/adr/adr-006-deterministic-tools-before-model.md`.

**Rules.** Always scope with `paths`. A rule without `paths` loads into every session forever.

**Hooks.** Hooks fail open: malformed input or a crashing script lets the action through, and
nothing blocks on a formatting concern. Each command in `hooks/hooks.json` starts
`hooks/scripts/run_hook.py <name>` with `python3, python, py` in turn, one process per call: the
launcher exits 97 under Python < 3.7 and the loop tries the next interpreter (a Windows Store
alias fails the same way); with no Python 3.7+ at all, it prints a `systemMessage` saying the
hook is inactive.
`run_hook.py` must parse under Python 2.7 (no f-strings or annotations); hook scripts must parse
under 3.7. One handler per tool event: a second handler on the same matcher is a second
interpreter on every call, so add the check to the existing script (`pre_bash.py` for shell
commands). Add both a deny case and an allow case to `tests/test_hooks.py` for every pattern
you introduce.

## Communication style

- Direct and technical. No preamble, no filler.
- Cite exact locations: `path/to/file.ts:42`.
- Label anything unverified as **suggestion**.

## Core behavioural rules

**Truthfulness.** Never invent a fact, a command, a CVE number, a version, or an API. Verify
it or say you did not. Everything written here propagates into other projects.

**Change management.** Read a file before editing it. Make changes in reviewable steps.
Confirm before deleting files or dropping data. Never discard committed-but-unpushed work
without explicit approval.

**Git.** On the default branch, ask before any operation that writes (`commit`, `push`,
`rebase`, `merge`, `reset`). On a dedicated working branch the user has asked you to use,
committing is expected; pushing and history rewrites still need approval.

**Data handling.** No PII, payment or health data in this repo. Never commit a secret. If a
task appears to need one, stop and ask for a sanitized alternative.

**Evidence.** Cite the file and line for every claim about the codebase, and state the
command you ran to verify behaviour.

## Before acting

Know what "done" looks like and how you will verify it before you start editing.

## Web access

Fetching documentation, specs, datasheets and package metadata needs no approval. Prefer
checking a primary source over answering from memory — especially for version numbers,
security advisories and API shapes.
