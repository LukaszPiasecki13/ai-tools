# Cost model

Where tokens actually go, and the rules this toolkit follows to keep the bill proportional to
the work. Figures are character counts from the files in this repository, divided by four for
a rough token estimate — good enough to compare options, not a billing statement.

## The four tiers

| Tier | Loaded | Paid | Example |
|------|--------|------|---------|
| Project `CLAUDE.md` | Every session, always | Every session | build commands, project constraints |
| Rules (`paths`) | When a matching file is read | Once per session, per file type touched | `python-coding-standards` |
| Skills | When the description matches the task | Only when used | `react-patterns` |
| Agents | In their own context window | Once per delegation, isolated from the main thread | `code-reviewer` |

The tier decides the price. A paragraph in `CLAUDE.md` is charged on every single session
forever; the same paragraph in a skill is free until the day it is needed. This is why the
mechanism decision in [CLAUDE.md](../CLAUDE.md) matters more than the writing.

## Measured cost of this toolkit

Measured from the component files by `scripts/context_cost.py`; `sync_copilot.py` rewrites the
block below and CI fails when it is stale, so these figures cannot drift from the files.

<!-- BEGIN GENERATED: context-cost (python scripts/sync_copilot.py) -->

**Always on — about 1 730 tokens per session.** The only part of the plugin present before anything is used: the listing line of each of the 19 model-invoked skills and 4 agents, which is how the model decides to use them. The 9 commands cost nothing until typed: `disable-model-invocation` keeps them out of the listing.

**Rules** — paid once per session, per file type touched:

| Rule | ~tokens |
|---|---:|
| `architecture-decisions` | 605 |
| `knowledge-base` | 654 |
| `security-checklist` | 684 |
| `powershell-coding-standards` | 865 |
| `typescript-coding-standards` | 970 |
| `error-handling-patterns` | 1 260 |
| `python-coding-standards` | 1 584 |
| `cpp-embedded-coding-standards` | 2 024 |

A Python session touching `.py` files pays about 3 528 tokens (python-coding-standards + error-handling-patterns + security-checklist) and never the other 5 rules (about 5 118 tokens).

**Skills and commands** — the listing is always on for skills; the body is paid only when it loads. Largest bodies first:

| Component | Kind | Listing ~tokens | Body ~tokens |
|---|---|---:|---:|
| `sdlc-implement` | skill | 99 | 6 655 |
| `sdlc-plan` | skill | 116 | 3 428 |
| `sdlc-context` | skill | 113 | 2 460 |
| `ui-verify` | skill | 86 | 2 328 |
| `fastapi-patterns` | skill | 97 | 2 284 |
| `diagnosing-bugs` | skill | 43 | 2 189 |
| `knowledge-base` | skill | 127 | 2 044 |
| `jira-board-extractor` | skill | 54 | 2 017 |
| `react-patterns` | skill | 78 | 1 979 |
| `angular-patterns` | skill | 75 | 1 718 |
| `esp32-serial-monitor` | skill | 106 | 1 509 |
| `/ai-tools:security-scan` | command | 0 | 1 093 |
| `sdlc-run` | skill | 125 | 1 028 |
| `/ai-tools:onboard-project` | command | 0 | 922 |
| `/ai-tools:commit` | command | 0 | 848 |
| `api-design` | skill | 52 | 789 |
| `domain-modeling` | skill | 41 | 774 |
| `/ai-tools:token-audit` | command | 0 | 773 |
| `git-workflows` | skill | 56 | 668 |
| `/ai-tools:pr-description` | command | 0 | 642 |
| `/ai-tools:react-feature` | command | 0 | 618 |
| `/ai-tools:adr` | command | 0 | 574 |
| `database-design` | skill | 58 | 544 |
| `/ai-tools:setup-ai-tools` | command | 0 | 506 |
| `grilling` | skill | 40 | 416 |
| `/ai-tools:toolkit-validate` | command | 0 | 277 |
| `grill-with-docs` | skill | 30 | 16 |
| `grill-me` | skill | 15 | 6 |

**Agents** — the body is the agent's own system prompt, paid in its separate context:

| Agent | Model | Listing ~tokens | Prompt ~tokens |
|---|---|---:|---:|
| `code-reviewer` | sonnet | 58 | 1 418 |
| `esp32-firmware-engineer` | sonnet | 109 | 2 555 |
| `explorer` | haiku | 73 | 524 |
| `test-writer` | sonnet | 79 | 540 |

**Scripts — 0 tokens.** 19 scripts (about 61 376 tokens of source) run outside the context; only what they print is paid for. Moving a procedure from skill prose into a script moves its cost from every use to none.

<!-- END GENERATED: context-cost -->

This is exactly why `scripts/install.py` detects the stack and installs a subset: installing
every rule everywhere would put all of the rules table in front of every project, most of it
irrelevant.

Moving framework detail out of rules and into skills was the single largest saving in
version 2.0:

| | Before (2.0) | After | Change |
|---|---:|---:|---|
| Frontend standards, always-on when touching TS | 6 660 chars | 3 715 chars | **−44%** |
| Toolkit `CLAUDE.md` | 9 388 chars | 5 520 chars | **−41%** |

Nothing was deleted. The Angular and React material moved into `angular-patterns` and
`react-patterns`, where it loads only when the task is actually about that framework — and
where editing a React component no longer drags in RxJS operator tables.

Version 2.9.0 applied the same rule to Python. The FastAPI examples and the composition pattern
moved from `python-coding-standards` into the `fastapi-patterns` skill (the rule keeps six
one-line invariants). `error-handling-patterns` lost the text that named one specific project
(its ADR, its URN, its file paths) and kept what any project needs: the invariants, a default
`{detail, code}` contract with an additive RFC 9457 path, the exception hierarchy and the
handlers. A project that already uses that shape matches the rule as installed, and a project
with its own contract follows its own.

| | Before (2.8) | After (2.9) | Change |
|---|---:|---:|---|
| Rules a Python session loads | ~4 968 tokens | ~3 528 tokens | **−29%** |
| `python-coding-standards` | ~2 882 tokens | ~1 584 tokens | **−45%** |
| `error-handling-patterns` (Python and TypeScript) | ~1 402 tokens | ~1 260 tokens | −10% |
| Always-on skill listing | ~1 633 tokens | ~1 730 tokens | +1 listing line (`fastapi-patterns`, which now also replaces the `fastapi-endpoint` command) |

## Deterministic tools: the fifth tier

The four tiers above decide what the model *reads*. The cheaper move is to take work away from
the model altogether. A procedure the model re-derives in every session — list the changes,
map them to areas, look for a PR template, read a 2 000-line test log for the one failing
assertion — costs its output on every turn that follows, and gives a slightly different answer
each time. A script does it once, deterministically, and the model reads a short report.

| Mechanism | What the model pays | Example |
|-----------|--------------------|---------|
| `` !`script` `` in a skill | The script's output, once, injected before the model starts | `git_context.py` in `/commit`, `/pr-description` |
| Script the skill tells the model to run | One tool call plus the output | `plan_lint.py`, `drift_check.py`, `test_guard.py` |
| PreToolUse hook that condenses output | The condensed output instead of the raw one | `quiet_run_hook.py` on test/lint/build commands |
| Script that measures | Nothing during work; read when you audit | `transcript_audit.py` (`/ai-tools:token-audit`) |

Why the output size matters more than it looks: a tool result enters the context once and is
then re-read from the prompt cache on **every later turn** until compaction. A 5 000-token test
log read on turn 10 of a 60-turn session is paid for roughly 50 times. `/ai-tools:token-audit`
reports this as `carried` tokens, measured from your own transcripts, which is how to find the
next candidate instead of guessing.

Rules every tool in this toolkit follows (and the audit's checklist for new ones):

1. **One call does the whole procedure** and prints only what the next decision needs.
2. **Say what was left out and where to get it.** Output cut silently makes the model probe for
   the rest. A public report against one output-compression hook
   ([rtk-ai/rtk#582](https://github.com/rtk-ai/rtk/issues/582)) measured total cost going *up*
   18%: input shrank, but the model wrote more to make sense of output it did not expect.
3. **Exit 0 when a report was printed**, so `` !`...` `` injection never aborts a command.
4. **Standard library, `pathlib`, UTF-8 output**, Python 3.7+ for hooks — it has to run on the
   user's Windows machine as is.
5. **A test for every script**, and a skill or `CLAUDE.md` line that makes the model call it.

See [ADR-006](adr/adr-006-deterministic-tools-before-model.md) for the decision and its limits.

## Model policy

The cheap model is not the cheap option when it is wrong. A missed defect costs a review
cycle, a debugging session, and sometimes a production incident — all of which are paid in
tokens too, plus your time.

| Model | Effort | Assigned to | Why |
|-------|--------|-------------|-----|
| `haiku` | `low` | `explorer` | Retrieval and search: high volume, low judgment. The work is finding the right file, not deciding what it means. |
| `sonnet` | `medium` | `test-writer` | Multistep coding with a built-in check: the tests either fail for the right reason or they do not. |
| `sonnet` | `high` | `code-reviewer`, `esp32-firmware-engineer` | Review judgment and hardware risk. Each produces a decision someone will trust without re-checking. |
| `opus` | — | nothing by default | Reserved for genuinely hard architecture work, chosen deliberately per task. |

Effort is the second cost lever, and the cheaper one to move: it trades thinking depth within one
model, so it keeps the prompt cache and the model's strengths. The default effort differs per
model (`medium` on Opus 5.5 and Haiku 5.5, `high` on Sonnet 5.5) and a level means a different
amount of thinking on each generation, which is why every agent sets it explicitly. Lower effort
before reaching for a smaller model; do not put a code-writing agent on `low`, where it skips
verification more often.

Before 2.0 every agent ran on `haiku`, including the reviewer and the debugger. That is not
cost optimization — it is moving the cost to the place where it is hardest to see.

## Context isolation

`/ai-tools:security-scan` declares `context: fork` with `agent: code-reviewer`. The audit runs
in its own window: it reads the whole diff and every boundary it touches, then returns only
the findings. The main conversation pays for the answer, not for the investigation.

Use the same pattern for any task that needs to read a lot and report a little.

## Practical rules

1. **Scope every rule with `paths`.** A rule without them is a permanent tax on every session.
2. **Framework detail belongs in a skill.** Only language- and file-level invariants are
   cheap enough to be always-on.
3. **Keep `CLAUDE.md` under 200 lines.** Past that, cost rises and adherence falls — the
   documentation is explicit that longer files are followed less reliably.
4. **Delegate wide reading to an agent.** Ten file reads in a subagent cost one summary in the
   main thread.
5. **Install selectively.** `install.py` exists so a firmware project never carries React
   standards.
6. **Do not pay twice.** If a rule already states something, a skill should reference it, not
   restate it.
7. **Script the mechanical part.** If a step has one right answer that a parser can find, a
   script finds it; the model's tokens go to the part that needs judgment.
