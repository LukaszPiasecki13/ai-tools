---
name: onboard-project
description: Set up a repository for this toolkit - detect the stack, write CLAUDE.md, install path-scoped rules and permission settings. Use when the user asks to onboard or configure a repository for this toolkit.
user-invocable: true
argument-hint: "[path to project, default: current directory]"
allowed-tools: Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/project_profile.py" *) Bash(python "${CLAUDE_SKILL_DIR}/scripts/project_profile.py" *) Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/project_profile.py" *)
---

# Onboard a Project

Bring a repository under this toolkit: detect what it is, install the matching rules, and
write a `CLAUDE.md` that says only what Claude cannot derive from the code itself.

Target: `$ARGUMENTS` (default: the current working directory).

## 1. Detect the stack — evidence only

`scripts/project_profile.py` has already read the manifests, lockfiles, `platformio.ini`,
Makefile, CI workflows and quality-gate configs. Its report:

!`python3 "${CLAUDE_SKILL_DIR}/scripts/project_profile.py" "$ARGUMENTS" 2>/dev/null || python "${CLAUDE_SKILL_DIR}/scripts/project_profile.py" "$ARGUMENTS" 2>/dev/null || py -3 "${CLAUDE_SKILL_DIR}/scripts/project_profile.py" "$ARGUMENTS" 2>/dev/null || echo "(project_profile.py did not run: no Python 3 found. Read pyproject.toml, package.json, lockfiles, platformio.ini, Makefile and CI workflows yourself.)"`

Work from the report instead of re-opening those files. Every fact names the file it came
from; read a file yourself only for what the report cannot know (a framework imported but not
declared, a convention in the README).

- **Commands.** Prefer `declared` commands (the project defines them) and CI steps (the project
  runs them). A `derived` command is an inference from the tooling present: run it before it
  goes into `CLAUDE.md` — a wrong command there costs more than no command at all.
- **Nothing recognised?** Ask the user what the project is; do not guess a stack.

## 2. Install the rules the stack actually needs

The report's `recommended rules` line uses the same detection as the toolkit's installer.
Run the installer rather than copying by hand; it writes into the project's `.claude/rules/`:

```bash
python "${CLAUDE_SKILL_DIR}/../../scripts/install.py" --target <project-path> --dry-run
python "${CLAUDE_SKILL_DIR}/../../scripts/install.py" --target <project-path>
```

`--only rule-a,rule-b` overrides detection when the user wants a different set. Installing a
rule for a stack the project does not have wastes context on every session — that is the
whole reason this step is selective.

## 3. Write `CLAUDE.md`

Start from the toolkit's `templates/project/CLAUDE.md.template`
(`${CLAUDE_SKILL_DIR}/../../templates/project/CLAUDE.md.template`). Keep it **under 200 lines** —
past that, adherence drops and every session pays the tokens.

It should contain only:

- Build, test, lint, typecheck commands (exact, copy-pasteable)
- Project layout in two or three lines: where the entry points and the boundaries are
- Constraints Claude would otherwise get wrong: the virtualenv rule, the migration rule,
  the git-approval rule, anything with a "never" in it
- Domain vocabulary that does not appear in the code

It should **not** contain: generic coding standards (those are rules), dependency lists,
directory trees, or anything derivable by reading the repo.

## 4. Install permission settings

Copy `templates/project/settings.json` to the project's `.claude/settings.json` (or add
`--settings` to the installer command above), then adjust
`permissions.deny` to the project's real secret paths. `.gitignore` prevents commits;
`permissions.deny` is what prevents reads.

Commit `.claude/settings.json`. Keep `.claude/settings.local.json` gitignored for anything
machine-specific.

## 5. Verify, then report

- Run each command written into `CLAUDE.md` and confirm it works. An unverified command is
  a bug with a long half-life.
- Start a session in the project and run `/context`; confirm `CLAUDE.md` appears under
  **Memory files**.

Report: stack detected (with the evidence file for each), rules installed, commands verified,
and anything you could not determine and need the user to answer.
