---
name: commit
description: Stage the right files and write a Conventional Commits message from the actual diff. Use when the user asks to commit their changes; never commit on your own initiative.
user-invocable: true
argument-hint: "[optional scope or note]"
allowed-tools: Bash(git status:*) Bash(git diff:*) Bash(git log:*) Bash(git add:*) Bash(git commit:*) Bash(git restore --staged:*) Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/git_context.py" *) Bash(python "${CLAUDE_SKILL_DIR}/scripts/git_context.py" *) Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/git_context.py" *)
---

# Commit

Everything mechanical is already collected below by `scripts/git_context.py`: the changes,
the project areas they fall into, files that must never be staged, a type hint, the recent
message style and the diff itself. Do not re-run `git status`, `git diff` or `git log` to
get what this report already shows; read a file or run `git diff -- <path>` only for what it
marks as truncated or untracked.

!`python3 "${CLAUDE_SKILL_DIR}/scripts/git_context.py" commit 2>/dev/null || python "${CLAUDE_SKILL_DIR}/scripts/git_context.py" commit 2>/dev/null || py -3 "${CLAUDE_SKILL_DIR}/scripts/git_context.py" commit 2>/dev/null || echo "(git_context.py did not run: no Python 3 found. Gather the same facts yourself: git status --short, git diff --cached, git diff, git log --oneline -10)"`

## Process

1. **Stop on `DO NOT STAGE`.** If the report lists one, tell the user which file and why before
   anything else. A file marked `ALREADY STAGED` must be unstaged (`git restore --staged <path>`)
   before committing; never commit it "for now".

2. **Area.** `layout:` says whether the repository is split into areas. If it is, the area of
   the change opens the subject line. When `areas touched` names more than one area, propose
   separate commits rather than bundling them.

3. **Read the diff in the report**, not just the file list. Write the message from what the
   code does. When the report says the diff is truncated or lists untracked files, read those
   paths before writing.

4. **Decide what belongs in this commit.** If the changes are two unrelated pieces of work,
   say so and propose a split. Never stage a file the user did not change in this session
   without pointing it out.

5. **Write the message** in Conventional Commits form, preceded by the detected area:

   ```
   <area>/ <type>(<scope>): <subject in imperative mood, <=72 chars>

   <body: why the change was needed, what it changes, what it deliberately does not>

   <footer: BREAKING CHANGE: ... / refs #123>
   ```

   **Area:** first, followed by `/` and a space, as the report's `layout:` line detected it
   (`backend/`, `frontend/`, `firmware/`, `docs/`, or the project's own top-level directories).
   Omit it when the report says `single package`.
   **Scope:** optional, in parentheses after the type, from `$ARGUMENTS` or inferred
   (e.g., `security`, `auth`, `ui`).
   **Types:** `feat`, `fix`, `refactor`, `perf`, `docs`, `test`, `build`, `ci`, `chore`. A
   `type hint` in the report is derived from the paths alone; confirm it against the diff.
   Omit the body only when the subject genuinely says everything.

   **Examples:**
   `backend/ feat: add device command retry policy`
   `firmware/ fix(modem): release reset pin on power-on`
   `docs/ docs: describe remote commands flow`

6. **Show the message and the file list, then ask for approval.** Commit only after the user
   confirms. `$ARGUMENTS`, if given, is an additional scope note or type override (e.g., `auth`
   to narrow the scope).

7. **Do not push.** Pushing is a separate, explicit decision.

## Message quality bar

- Subject says what changed, not that something changed: `backend/ fix(auth): reject tokens signed with none` beats `backend/ fix: bug fix`.
- The body answers "why now", not "what the diff shows" — the diff already shows that.
- No model names, tool names, or session identifiers in the message.
