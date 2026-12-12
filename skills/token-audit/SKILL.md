---
name: token-audit
description: Measure where Claude Code sessions spend tokens from the local transcripts, and turn recurring mechanical work into scripts. Use when the user asks where tokens or session cost go, or to audit token usage.
user-invocable: true
argument-hint: "[--here] [--project TEXT] [--days N] [--min-sessions N]"
allowed-tools: Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/transcript_audit.py" *) Bash(python "${CLAUDE_SKILL_DIR}/scripts/transcript_audit.py" *) Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/transcript_audit.py" *)
---

# Token Audit

Find the work that should be a script, from evidence rather than guesses. The report below was
produced by `scripts/transcript_audit.py` from the transcripts under `~/.claude/projects`
(last 30 days unless `--days` says otherwise); it reads them locally and prints command
families and short paths, never file contents.

!`python3 "${CLAUDE_SKILL_DIR}/scripts/transcript_audit.py" $ARGUMENTS 2>/dev/null || python "${CLAUDE_SKILL_DIR}/scripts/transcript_audit.py" $ARGUMENTS 2>/dev/null || py -3 "${CLAUDE_SKILL_DIR}/scripts/transcript_audit.py" $ARGUMENTS 2>/dev/null || echo "(transcript_audit.py did not run: no Python 3 found, or the arguments were invalid. Run it with --help.)"`

## Reading the report

- **`carried tok` ranks cost, not `result tok`.** A tool result is re-read on every later
  turn until compaction, so a large output early in a long session costs many times its size.
  Sort your attention by carried cost.
- **`already covered by`** names the toolkit piece that handles a pattern (the quiet-run hook,
  `git_context.py`). A covered pattern that still shows large carried cost means that piece
  is not active — check the plugin is enabled and Python 3.7+ is on `PATH` — not that a new
  script is needed.
- **Repeated identical calls** inside one session are pure waste: the same file read again, the
  same command re-run without a change in between.
- **Recurring sequences** in several sessions are procedures: the same steps the model works out
  each time. These are the script candidates.

## From candidate to tool

Present the top three candidates with their numbers, and for each propose one tool. Write it
only after the user picks one. A tool that replaces model work must:

1. **Do the whole procedure in one call.** Consolidate the steps the sequence shows (Anthropic's
   tool-design guidance: one `get_customer_context`, not three list calls).
2. **Print only what the next decision needs**, with defaults that keep output small, and say
   what it left out and how to get it (a full log path, a `--max-lines` flag). Output that is
   cut without saying so makes the model probe for the rest, which costs more than it saved.
3. **Exit 0 when it printed a report**, non-zero only for a real failure, so a skill can inject
   it with `` !`...` `` without aborting.
4. **Run on the user's machine as is:** standard library only, `pathlib` paths, no bash-only
   constructs, UTF-8 output on Windows consoles (`sys.stdout.reconfigure`).
5. **Ship with a test** next to the project's other tests, and with a skill or a `CLAUDE.md`
   line that tells the model to call it instead of doing the steps by hand.

Where it lives: a procedure for one project goes in that project's `scripts/` and is named in its
`CLAUDE.md`; a procedure that recurs across projects belongs in this toolkit, as a script inside
the skill that uses it.

## Afterwards

Re-run `/ai-tools:token-audit --days 7` a week after a change: the candidate's carried cost should
fall. If it did not, the model is not calling the tool — tighten the instruction that points to it.
