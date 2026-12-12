# AI Toolkit

> This repository is public for reference only. No license is granted to use, copy, or
> install it — see [LICENSE](LICENSE).

A personal engineering toolkit for [Claude Code](https://code.claude.com/docs), packaged as a
plugin: subagents, skills, slash commands, path-scoped coding standards, and hooks that
enforce the rules rather than just describing them.

Covers Python/FastAPI, TypeScript (React and Angular), PowerShell, and ESP32/PlatformIO
firmware.

## Install

**1. The plugin** — agents, skills, commands and hooks, in every project:

```
/plugin marketplace add lukaszpiasecki13/ai-tools
/plugin install ai-tools@ai-tools
```

**2. The rules** — coding standards that load when a matching file is touched. Plugins cannot
carry path-scoped rules, so they install separately:

```bash
git clone https://github.com/lukaszpiasecki13/ai-tools
cd ai-tools

python scripts/install.py --user                    # every project on this machine
python scripts/install.py --target ../my-project    # one project, rules matched to its stack
python scripts/install.py --list                    # what is available
python scripts/install.py --target ../my-project --commit-instructions   # VS Code Source Control ✨ button
```

The ✨ button in VS Code's Source Control view is a GitHub Copilot feature, so the `/commit` skill
does not drive it. `--commit-instructions` adds `.github/commit-instructions.md` and points the
`github.copilot.chat.commitMessageGeneration.instructions` setting at it, so the button produces
the same `<area>/ <type>(<scope>): <subject>` messages as `/commit`.

The installer detects the stack from `pyproject.toml`, `package.json`, `platformio.ini` and
friends, and installs only the matching rules — an irrelevant rule costs context in every
session.

**3. A new project** — run `/ai-tools:onboard-project` in it. It detects the stack, installs
the right rules, writes a `CLAUDE.md` from the template, and sets up `permissions.deny` so
credential files cannot be read.

### Developing the toolkit itself

```bash
claude --plugin-dir /path/to/ai-tools
```

Loads the working copy directly, so edits take effect on `/reload-plugins` with no install
step. This is also the answer to "I want the toolkit available while working in another
repository": load it as a plugin rather than opening both repositories side by side —
`--add-dir` does **not** load `CLAUDE.md`, rules or agents from the added directory unless
`CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD=1` is set.

## What is inside

| | Count | |
|---|---|---|
| **Agents** | 4 | `explorer`, `code-reviewer`, `test-writer`, `esp32-firmware-engineer` |
| **Commands** | 9 | `/ai-tools:commit`, `pr-description`, `adr`, `security-scan`, `onboard-project`, `setup-ai-tools`, `react-feature`, `toolkit-validate`, `token-audit` |
| **Skills** | 19 | API and database design, FastAPI (also `/ai-tools:fastapi-patterns <METHOD /path>` to scaffold an endpoint), React and Angular patterns, git workflows, debugging, domain modelling, knowledge base, grilling (`grill-me`, `grill-with-docs`), UI verification, the `sdlc-run` pipeline (`sdlc-context`, `sdlc-plan`, `sdlc-implement`), Jira extraction, ESP32 serial monitoring |
| **Rules** | 8 | Python, TypeScript, PowerShell, embedded C++, security, error handling, ADRs, knowledge base |
| **Hooks** | 4 | destructive-command guard, credential-read guard, test-output condenser, format-on-edit |

Full inventory with descriptions and trigger conditions: [docs/CATALOG.md](docs/CATALOG.md).

## Scripts instead of model turns

The cheapest token is the one the model never reads. Mechanical work runs as stdlib-only Python
and the model gets a short report ([ADR-006](docs/adr/adr-006-deterministic-tools-before-model.md),
[cost model](docs/COST-MODEL.md)):

| Script | Used by | Replaces |
|---|---|---|
| `git_context.py` | `/commit`, `/pr-description` | status/diff/log calls, area and do-not-stage detection, PR template and risk flags |
| `project_profile.py` | `/onboard-project` | reading manifests, lockfiles, Makefile and CI to find the stack and exact commands |
| `security_prescan.py` | `/security-scan` | grepping for secrets, string-built SQL, shell/eval sinks, raw HTML, disabled TLS verification |
| `quiet_run.py` + hook | every test, lint, typecheck, build command | thousands of log lines: the model gets the failures, their locations and the summary; the full log stays on disk |
| `transcript_audit.py` | `/token-audit` | guessing: ranks tool output by the tokens it costs over the rest of the session and lists recurring command sequences worth scripting |

Run `/ai-tools:token-audit --here` in a project after a week of work to see where its tokens go.
The test-output condenser can be bypassed per command with `AI_TOOLS_RAW=1 pytest` or turned off
with `AI_TOOLS_QUIET_RUN=0`.

## The hooks

These are the part that does not depend on the model cooperating:

- **`guard_bash`** (Bash and PowerShell) blocks force pushes, `reset --hard`, `clean -f`,
  wholesale `checkout .`, recursive deletes of root/home/wildcard paths (`rm -rf`,
  `Remove-Item -Recurse -Force`), piping a downloaded script into a shell, `DROP TABLE`,
  reading `.env` through `cat`, `Get-Content`/`gc`, `Select-String` or `Copy-Item`, and
  `pip install` outside a virtual environment.
- **`guard_secrets`** blocks reads of `.env`, private keys, service-account files and
  credential stores — `.gitignore` stops a commit, nothing else stops a read. It covers
  `Read`, `Edit`, `Write`, `NotebookEdit`, and `Grep`/`Glob` when their path or glob names
  such a file; wildcards that still spell the name out are caught (`**/.env*`, `*.pem`).
- **`quiet_run_hook`** (Bash only) is not a guard but a condenser: it appends a filter to recognised
  test, lint, typecheck and build commands so only the failures and the summary reach the model.
  It changes nothing about what runs, never decides permissions, and leaves piped, redirected,
  background and watch-mode commands alone.
  **Not yet verified in a live session:** how Claude Code applies permission rules to the rewritten
  pipeline. If a project allows only named commands and you are prompted for the appended
  `python .../quiet_run.py` step, add an allow rule for it (`Bash(python3 *quiet_run.py *)`, and the
  `python` / `py` variants) or set `AI_TOOLS_QUIET_RUN=0`.
- **`format_after_edit`** runs the project's own formatter after each edit, and **only** if
  that project already has the formatter configured.

Every pattern has a deny case and an allow case in [tests/test_hooks.py](tests/test_hooks.py);
a guard with false positives gets switched off, and then it protects nothing.

Hooks run before every tool call, so each one costs a Python start-up. Every tool event starts
exactly one interpreter: `guard_bash` and `quiet_run_hook` run together in `pre_bash.py` (the
guard decides first, a denied command is never rewritten), and `run_hook.py` checks the Python
version in the same process instead of starting a separate probe. Measured on Linux, a Bash call
went from two handlers taking 61 ms wall / 108 ms CPU to one taking 46 ms / 45 ms.

The hooks need Python 3.7+ on `PATH` as `python3`, `python` or `py`; on Windows they run in
Git Bash. Without a working interpreter they let every action through and show a warning that
the guards are inactive. Known limits, all best-effort: a `Grep` over a whole directory can still return the
contents of a `.env` inside it; a glob that hides the name (`.e*`) is not resolved; a shell
command that names the secret file more than 300 characters after the read command, on a
continuation line (`cat \` then a newline), or builds the name in a variable, is not caught. An
interpreter that reads the hook payload and then dies (killed by a signal) leaves the next one an
empty payload, so that single call goes through unchecked; interpreters that are missing, too old
or a Store alias fail before reading it.

## Layout

```
agents/           subagent definitions            -> plugin
skills/           skills and slash commands       -> plugin
hooks/            hooks.json + Python scripts     -> plugin
rules/            path-scoped standards           -> scripts/install.py
templates/        project CLAUDE.md, settings, MCP config
scripts/          validator, Copilot sync, installer
tests/            hook regression tests
docs/             architecture, catalog, cost model, ADRs
.github/          GENERATED Copilot mirror + CI
```

`.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` make the repository
installable as a single-plugin marketplace.

## GitHub Copilot

The same sources are mirrored into the layout Copilot reads —
`.github/instructions/*.instructions.md` (with `paths` translated to `applyTo`),
`.github/agents/`, `.github/skills/`, `.github/copilot-instructions.md`.

The mirror is **generated**. Edit the source, then:

```bash
python scripts/sync_copilot.py
```

CI fails if the mirror has drifted, so the two assistants cannot disagree.

## Development

```bash
pytest                                  # toolkit validation + hook behaviour
python scripts/sync_copilot.py --check  # mirror + catalog drift
claude plugin validate .                # the official manifest check
```

Every script and test is standard-library only — no install step, and they behave the same in
CI as in a fresh clone (CI runs `python -m unittest discover -s tests`, which the same test
files support with zero dependencies). `pytest` is the recommended way to run them locally;
it auto-discovers the same tests and adds `-k` filtering and `--lf`. Python 3.9+ is the only
hard requirement.

Conventions for adding a component, and the rule/skill/command/agent/hook decision table, are
in [CLAUDE.md](CLAUDE.md).

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — how the pieces fit and how distribution works
- [docs/CATALOG.md](docs/CATALOG.md) — every component, what it does, when it triggers
- [docs/COST-MODEL.md](docs/COST-MODEL.md) — where tokens go and the model policy
- [docs/adr/](docs/adr/) — the decisions behind the structure

## License

All rights reserved — see [LICENSE](LICENSE). This repository is published so the toolkit is
visible and reachable from any of the author's own machines; it is not an open-source release.
No permission is granted to use, copy, modify, or install this code, including via the plugin
marketplace, without prior written permission from the copyright holder.
