# ADR-006: Do mechanical work in scripts, and condense what the model has to read

## Status
Accepted

## Date
2026-11-29

## Context

The toolkit's cost levers so far decided what the model *reads* (ADR-005 picks the model, the
tier model in [COST-MODEL.md](../COST-MODEL.md) decides when instructions load). None of them
removed work from the model. Three kinds of work were still done by the model, turn by turn,
with a slightly different result each time:

- `/commit` and `/pr-description` ran four to six `git` commands, then worked out the project
  area, spotted files that must not be staged, looked for a PR template and noticed a migration
  or new dependency by reading the diff.
- `onboard-project` opened a dozen manifests to learn the package manager, scripts and
  environments, all of which a parser reads exactly.
- Test, lint and build output reached the model whole. A tool result is read from the prompt
  cache on every later turn until compaction, so a 5 000-token log read early in a session is
  paid for dozens of times.

Primary sources consulted:

- Anthropic, [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents):
  combine steps into one tool (`get_customer_context` over three list calls), return high-signal
  output, and give long output sensible default limits and a concise mode.
- Anthropic, [Code execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp):
  filter and aggregate in code so the model sees a few rows instead of thousands; the post
  quotes 150 000 tokens falling to 2 000 for one workflow (the author's own figure, for a
  workflow with many tool definitions, not a general expectation).
- Claude Code documentation, [Skills](https://code.claude.com/docs/en/skills) and
  [Hooks](https://code.claude.com/docs/en/hooks): `` !`command` `` output replaces the line
  before the model sees the skill; scripts bundled with a skill are executed, not loaded;
  a `PreToolUse` hook can return `updatedInput` to rewrite a Bash command, which is how the
  [Costs page](https://code.claude.com/docs/en/costs) shows test output being reduced.
- Counter-evidence worth designing against: a public report on an output-compression hook
  ([rtk-ai/rtk#582](https://github.com/rtk-ai/rtk/issues/582)) measured total cost rising 18%,
  because the model spent more output tokens interpreting output it did not expect.

Options considered:

1. **Third-party compressor** (RTK, squeez). Broad, but a binary to install on every machine,
   a rewrite engine nobody here controls, and no tests in this repository. Rejected for the
   default; nothing here prevents using one in a project.
2. **MCP server.** Tools appear natively, but a server process and per-project configuration,
   and tool definitions cost context in every session.
3. **Scripts in skills and hooks**, stdlib-only Python like the existing SDLC scripts.

## Decision

Take mechanical work away from the model with scripts that ship inside the skills and hooks
they serve, and measure from real transcripts where to do it next.

| Piece | Replaces |
|-------|----------|
| `skills/commit/scripts/git_context.py`, injected by `/commit` and `/pr-description` | status/diff/log calls and the model's own area, do-not-stage, template and risk detection |
| `skills/onboard-project/scripts/project_profile.py` | reading manifests, lockfiles, `platformio.ini`, Makefile and CI by hand |
| `skills/security-scan/scripts/security_prescan.py` | the reviewer agent grepping for known-bad patterns |
| `hooks/scripts/quiet_run_hook.py` (run by `pre_bash.py`, after the command guard) + `quiet_run.py` | raw test, lint, typecheck and build output |
| `skills/token-audit/scripts/transcript_audit.py` | guessing which work to script |
| `scripts/context_cost.py` via `sync_copilot.py` | hand-counted figures in `COST-MODEL.md` |

Rules the tools follow, so that saving tokens does not cost correctness:

1. **A script reports; the model decides.** The prescan lists candidates, `git_context` lists
   files not to stage, the profile labels each command `declared` or `derived`. None of them
   commits, installs or concludes.
2. **Say what was left out and where it is.** The condenser prints the path of the full log and
   how to get raw output. Silent cuts make the model probe, which is the failure in the
   counter-evidence above.
3. **The condenser never decides permissions and never hides a status.** The hook returns only
   `updatedInput` and no permission decision, so the normal permission flow still applies; the
   original command still runs first in the user's shell. The filter infers pass/fail from the output (a pipe hides the
   runner's exit code) and labels it as inferred.
4. **Fail open.** A crash in the hook means no rewrite; a crash in the filter prints what it read.
5. **Opt out per call or globally.** `AI_TOOLS_RAW=1` before a command, `AI_TOOLS_QUIET_RUN=0` in
   the environment.
6. **Windows first.** Standard library, `pathlib`, UTF-8 output, `python3`/`python`/`py -3`
   fallbacks; hooks parse at Python 3.7. Skills inject through a command that falls back to a
   plain message, never to a non-zero exit, which would abort the skill.

## Consequences

### Positive
- `/commit` and `/pr-description` start with everything gathered, in one injected report.
- Failing test runs reach the model as the failure, its location and the summary line.
- The next candidate is found from `/ai-tools:token-audit`, not from intuition.
- Cost figures in `COST-MODEL.md` are generated and checked in CI.

### Negative
- Every script is code to maintain, with tests; a wrong pattern now produces a confidently
  wrong report instead of a model's occasional miss.
- The condenser recognises a fixed set of runners. An unrecognised runner prints a tail and an
  `UNKNOWN` status, not a summary.
- A command pipe changes what some tools print (colour, progress bars); the filter strips ANSI
  and keeps the last frame of carriage-return progress.
- Not verified in a live session: how permission rules apply to the rewritten command, and
  whether the appended filter segment of the pipeline triggers its own prompt where only named
  commands are allowed. The tests run the rewritten command in bash; they cannot exercise Claude
  Code's permission engine.
- Savings are not yet measured on real sessions. The figures quoted in sources above are other
  people's; `/ai-tools:token-audit --days 7`, run before and after enabling the plugin, is how
  to measure it here.

### Neutral
- Skills that still read files by hand (`sdlc-*`, `diagnosing-bugs`) are unchanged; the audit
  decides whether any of them is worth the same treatment.
