# Proposed improvements to ai-tools (Claude Code plugin) — for independent review

Repository: /home/user/ai-tools (read CLAUDE.md first; it is the policy).
Goal of the owner: lower token cost and better performance, without weakening the guards.

## P1. One Python process per hook event (latency/CPU)

Today (hooks/hooks.json) every hook command is:
`for p in python3 python py; do "$p" -c "import sys; sys.exit(sys.version_info < (3, 7))" </dev/null >/dev/null 2>&1 || continue; "$p" script.py; rc=$?; [ "$rc" -eq 2 ] && rc=1; exit "$rc"; done; echo '{"systemMessage": "... inactive ..."}'`
so each hook = 2 Python start-ups (probe + script). A Bash tool call matches two handlers
(guard_bash for `Bash|PowerShell`, quiet_run_hook for `Bash`) = 4 Python processes; Read/Grep/Glob = 2;
Edit/Write = 2 pre + 2 post. Measured on Linux: probe ~16 ms, script ~29 ms, full hook command ~49 ms.
(Windows/Git Bash, the owner's platform, has slower process start-up; not measured.)

Proposal:
a) New launcher `hooks/scripts/run_hook.py`, syntax-compatible with Python 2.7/3.0+ (no f-strings,
   annotations). First statement: `if sys.version_info < (3, 7): sys.exit(97)`. Then imports the named
   hook module from its own directory and calls `main()`. Script exceptions/unexpected SystemExit codes
   -> traceback to stderr, exit 98.
b) Shell loop becomes: `for p in python3 python py; do "$p" ".../run_hook.py" <name>; rc=$?; [ "$rc" -eq 0 ] && exit 0; [ "$rc" -eq 98 ] && exit 1; done; echo '{"systemMessage": ...}'`
   i.e. 0 = done, 98 = hook crashed (non-blocking error, as today), anything else (97 too old, 127 not
   found, 49 = Microsoft Store alias as seen from Git Bash, 2 = launcher file missing) = try next
   interpreter. Never exits 2, so it can never block a tool call by accident (same as today).
   Relies on a failing candidate not consuming stdin (true for 97/127/126/2; the Store alias does not
   read stdin — believed, not verified on Windows).
c) Merge guard_bash + quiet_run_hook into one handler `pre_bash.py` (matcher `Bash|PowerShell`):
   guard check first (deny wins), then, for Bash only, the condenser's `updatedInput`. Both modules
   stay importable and runnable standalone (existing tests call them directly).
Net: Bash 4 -> 1 process, Read/Grep/Glob 2 -> 1, Edit/Write 4 -> 2.
Doc evidence: hooks run in parallel; the `if` field exists "avoiding the process spawn overhead" but holds
exactly one permission rule per handler and is best-effort for Bash — not suitable for the guards.

## P2. Format hook stops forcing a full-file re-read (tokens)

hooks/scripts/format_after_edit.py, after a formatter changed the file, returns additionalContext:
"<file> was reformatted on disk by <binary>. Re-read it before making further edits."
Verified live in a Claude Code session today: after a file Claude had read/written is changed on disk,
Claude Code itself injects "<file> changed on disk since you last read it ... Here are the relevant changes
(shown with line numbers)" on the next turn, and a subsequent Edit succeeds WITHOUT a Read.
So the instruction makes the model Read the whole file again after every reformat; that file content is
then carried (cache-read) on every later turn. Proposal: replace the message with one that names the
formatter, tells the model to keep its style, and says not to re-read the whole file because the changed
lines are shown by Claude Code. Keep the hook otherwise identical. Add a test with a stub formatter.

## P3. Move framework- and project-specific text out of always-loaded rules (tokens)

Rules load whenever a matching file is read and then stay in context for the rest of the session.
- rules/python-coding-standards.md (~2 882 tokens, paths **/*.py): lines ~71-196 are "FastAPI Patterns"
  (router, Pydantic schemas, pydantic-settings, query params schema, get_db, wiring/dependencies/
  entrypoints composition) — framework-specific, which the repo's own CLAUDE.md says belongs in a skill.
  /ai-tools:fastapi-endpoint already repeats part of it ("do not pay twice").
- rules/error-handling-patterns.md (~1 402 tokens, paths **/*.py and **/*.{ts,tsx,js,jsx}): about half is
  one specific project ("This Project: Waterworks Monitoring Platform", its JSON contract, urn:waterworks
  types, app/core/errors.py, APIError subclasses) — wrong instructions in every other Python/TS project.
Proposal:
- New model-invoked skill `skills/fastapi-patterns/SKILL.md` (user-invocable: false) holding the FastAPI
  section verbatim; the Python rule keeps 4-5 one-line FastAPI invariants (thin routes, separate
  request/response models, query params via a model + Depends(), settings via pydantic-settings, use the
  skill for composition) and a pointer to the skill. fastapi-endpoint points at the skill.
- Remove the Waterworks-specific sections from the generic rule; keep the generic invariants, generic
  code table and TS section. Preserve the removed text, unchanged, as a template for a project-local
  rule: `templates/project/rules/error-contract.example.md` (not auto-installed), so the owner's project
  can keep it in its own `.claude/rules/`.
Expected: a Python session's rule cost drops from ~4 968 to ~3 000 tokens; TS sessions lose ~700 tokens
of irrelevant text. Risk: FastAPI detail now depends on the model loading the skill (same trade-off the
repo already made for React/Angular in 2.0); mitigated by keeping the hard invariants in the rule.

## Rejected / deferred
- `maxTurns` on agents: bounds tail cost, but a capped reviewer returns a partial review; needs owner input.
- `omitClaudeMd: true` on explorer (v2.1.271+): saves CLAUDE.md tokens per delegation but explorer uses
  project layout from CLAUDE.md; needs owner input.
- `async: true` on the format hook: the next Edit could race the formatter's write.
- Skill `paths` to hide listings: semantics for the listing are not documented.

---

## Status at the moment of stopping (2026-12-12, WIP)

All three proposals were reviewed independently (3 reviewer agents): verdict APPROVE WITH CHANGES for P1, P2, P3.

### Done (uncommitted work saved in this WIP commit)
- P1: `hooks/scripts/run_hook.py` (launcher, Python 2.7-parseable, exit 97 = too old, 98 = hook failed,
  `sys.dont_write_bytecode = True`), `hooks/scripts/pre_bash.py` (guard then condenser, condenser Bash-only,
  missing tool_name = Bash), `guard_bash.check()` / `command_of()`, `quiet_run_hook.hook_output()` and no
  pathlib import, new `hooks/hooks.json` loop (`command -v` skip, stdout captured so a Store-alias message
  cannot leak into the hook answer), `sync_copilot.hook_script_name()` understands `run_hook.py <name>`.
- Measured (Linux, 40 runs through bash, scratch bench): Bash call 2 handlers 61 ms wall / 108 ms CPU ->
  1 handler 46 ms wall / 45 ms CPU; Read 53 -> 43 ms; Edit PostToolUse ~60 -> ~50 ms. `python -S` gave no
  measurable gain here, so it was not kept.

### Not done yet
- Tests: `tests/test_hooks.py` still expects the old layout (SCRIPT_REFERENCE regex, matcher map, catalog
  script set) -> currently 1+ failures. New tests to add: launcher exit codes (97 stub falls through,
  unknown hook -> exit 1), launcher parse rules (ASCII, no f-strings/annotations/__future__), pre_bash deny
  beats rewrite (`pytest -k "DROP TABLE users"`), PowerShell `pytest` not rewritten, missing tool_name is
  rewritten, run_in_background not rewritten, hook file names do not shadow stdlib modules.
- `scripts/validate_toolkit.py check_hooks`: verify `run_hook.py <name>` targets exist.
- Docs: CLAUDE.md "Hooks" paragraph (probe description), README hooks section, ARCHITECTURE.md, then
  `python scripts/sync_copilot.py` (CATALOG, Copilot mirror, COST-MODEL block).
- P2 (format_after_edit message): not started. Reviewer wording: "{name} was reformatted on disk by
  {binary}. Keep that style. Claude Code shows the changed lines, so do not re-read the whole file;
  re-read only if an Edit reports the file changed or the shown lines look cut off." + stub-formatter test,
  fix the comment at format_after_edit.py:101-102.
- P3 (rules): not started. Reviewer notes: keep in the Python rule the route-handler exception (:48-55),
  "non-HTTP code never imports dependencies.py", "service never commits"; move :73-186 to a new
  `fastapi-patterns` skill; genericise `alarms_repo`/`measurement_points_repo` (:274); repoint
  fastapi-endpoint (lines 17, 46). Error rule: remove Waterworks sections :31-77 and :84-107 but keep the
  generic Logging bullets; keep removed text in a non-installable example (no `paths` frontmatter).
  Estimated saving ~1 900 tokens per Python session, ~700 per TS session.
- Version bump (plugin.json 2.8.0 -> 2.9.0), PR.

### Other candidates found by the third reviewer (not planned yet, need owner decision)
1. Split `skills/sdlc-implement/SKILL.md` (~6 700 tokens) into a core + on-demand reference files
   (est. 1 500-2 500 tokens per turn of an implement run); same for sdlc-plan / sdlc-context.
2. `maxTurns` on explorer (~25), code-reviewer (~30-40), test-writer (~40) as a runaway-cost cap.
3. `omitClaudeMd: true` for explorer (needs Claude Code v2.1.271+).
4. `templates/project/settings.json`: `local.*` deny globs also block `local.ts`/`local.py` sources.
