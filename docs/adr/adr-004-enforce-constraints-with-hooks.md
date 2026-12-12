# ADR-004: Enforce non-negotiable constraints with hooks, not prose

## Status
Accepted

## Date
2026-09-12. Revised 2026-12-12: the hook layout below is the current one (one process per tool event).

## Context

The toolkit's `CLAUDE.md` carried a block of constraints marked **CRITICAL** and "non-negotiable
and enforced without exception": no git operations without approval, no `pip install` outside
the virtual environment, no hand-written Alembic migrations, never discard tracked changes.

They were not enforced by anything. The Claude Code documentation is explicit about what
instruction files are:

> Claude treats them as context, not enforced configuration. To block an action regardless of
> what Claude decides, use a PreToolUse hook instead.

So the strongest wording available in an instruction file still produces a suggestion. Marking
a rule CRITICAL raises its priority in a judgment call; it does not remove the judgment call.

A related gap: `CLAUDE.md` referred to `permissions.deny` in `.claude/settings.json` as the
protection for secrets, but that file had been deleted from the repository in commit
`fa30a25`. The protection it described did not exist.

Options considered:

1. **Stronger wording.** Already at the ceiling.
2. **`permissions.deny` only.** Genuinely enforced by the client, but it lives in each
   project's settings and a plugin cannot ship it — every new repository starts unprotected.
3. **Hooks shipped with the plugin**, backed by `permissions.deny` where a project can add it.

## Decision

Express the constraints that must not be negotiable as `PreToolUse` hooks that ship with the
plugin, and keep the prose as a description of what the hook does.

- `guard_bash` (PreToolUse, Bash and PowerShell) — denies force pushes, `reset --hard`, `clean -f`, wholesale `checkout .` /
  `restore .`, `branch -D`, `--no-verify`, recursive deletes of root/home/wildcard paths,
  `chmod 777`, piping a downloaded script into a shell, `DROP TABLE`, reading `.env` through
  `cat`, and `pip install` outside a virtual environment.
- `guard_secrets` (PreToolUse, file tools) — denies reads of `.env`, private keys, service-account files and credential
  stores, while allowing `.env.example` and friends.
- `format_after_edit` (PostToolUse) — runs the project's own formatter, and only when that project
  already has it configured.

`hooks/hooks.json` has one handler per tool event, and each starts one Python process:
`hooks/scripts/run_hook.py <name>` checks the interpreter version in the same process instead of
starting a separate probe first. `guard_bash` and the test-output condenser (`quiet_run_hook`, see
[ADR-006](adr-006-deterministic-tools-before-model.md)) therefore run together in `pre_bash.py`:
the guard decides first, and a denied command is never rewritten. Hooks run before every tool
call, so a second handler on the same matcher costs a second interpreter start-up on every call.

Three design constraints, each learned from how guards fail in practice:

1. **Fail open.** Malformed input, a missing interpreter, a crash — the action proceeds. A
   guard that can halt all work will be removed, and then it guards nothing.
2. **Deny only the irreversible.** `rm -rf node_modules` stays allowed; `rm -rf ~` does not.
   Every extra pattern buys a false positive somewhere.
3. **Test both directions.** `tests/test_hooks.py` carries a deny case and an allow case for every
   pattern, including the secret paths. The allow cases are the half that keeps the guard usable.

`templates/project/settings.json` restores the `permissions.deny` layer for projects, and
`/ai-tools:onboard-project` installs it.

## Consequences

### Positive
- The constraints now hold regardless of what the model concludes.
- They apply in every project with the plugin enabled, including brand-new ones.
- Each denial names the reason and a safe alternative, so the work continues rather than stalling.
- Secrets are covered at three levels: instruction, hook, and client-enforced permission.

### Negative
- A false positive blocks a legitimate command. Mitigated by the allow-case tests and by
  denying only irreversible operations — and the denial message always states the alternative.
- The hooks need Python 3.7+ on `PATH`. The command tries `python3`, `python` and `py` in turn; a
  missing or too old interpreter fails open and shows a message that the guards are inactive.
- One known gap: an interpreter that reads the hook payload and then dies leaves the next
  candidate an empty payload, so that single call goes through unchecked. Missing, too old and
  Store-alias interpreters fail before reading it.
- Every new pattern is now a code change with tests, not a line of prose. That is the intended
  trade: slower to add, actually effective.

### Neutral
- Git commits are deliberately **not** blocked. Blocking them would break `/ai-tools:commit`,
  and the approval requirement is a workflow preference rather than an irreversible action.
  Force pushes and history rewrites, which are irreversible, are blocked.
