<!-- GENERATED FILE - DO NOT EDIT.
     Source: agents/, skills/, rules/, hooks/hooks.json
     Regenerate: python scripts/sync_copilot.py -->

# Component catalog

Every component in the toolkit, derived from the component files themselves.

## Agents

Delegated automatically when a task matches the description, or invoked by name.

| Agent | Model | Purpose |
|---|---|---|
| `code-reviewer` | sonnet | Performs systematic code reviews against configurable standards |
| `esp32-firmware-engineer` | sonnet | Autonomous ESP32/PlatformIO C++ firmware engineer that writes embedded code, runs static checks, builds, uploads to physical hardware under a risk-based confir… |
| `explorer` | haiku | Fast read-only codebase exploration and research agent |
| `test-writer` | sonnet | Writes tests for existing code in an isolated context - coverage gaps, regression tests for a fixed bug, missing edge cases |


## Commands

Typed deliberately. Hidden from automatic model invocation, so they never fire on their own.

| Command | Arguments | Context | Purpose |
|---|---|---|---|
| `/ai-tools:adr` | `[decision title]` | — | Record an architecture or business decision as a numbered ADR/BDR in the repo's decision directory (default docs/technical/adr/ or docs/business/bdr/). |
| `/ai-tools:commit` | `[optional scope or note]` | — | Stage the right files and write a Conventional Commits message from the actual diff. |
| `/ai-tools:fastapi-endpoint` | `[METHOD /path - what it does]` | — | Scaffold a FastAPI endpoint end to end |
| `/ai-tools:onboard-project` | `[path to project, default: current directory]` | — | Set up a repository for this toolkit |
| `/ai-tools:pr-description` | `[base branch, default: main]` | — | Write a pull request title and body from the branch's actual diff against its base. |
| `/ai-tools:react-feature` | `[feature name - what it does]` | — | Scaffold a React feature slice |
| `/ai-tools:security-scan` | `[optional path or base branch]` | fork | Audit the current changes against the OWASP security checklist in an isolated subagent. |
| `/ai-tools:setup-ai-tools` | — | — | Automated setup for new repository |
| `/ai-tools:token-audit` | `[--here] [--project TEXT] [--days N] [--min-sessions N]` | — | Measure where Claude Code sessions spend tokens from the local transcripts, and turn recurring mechanical work into scripts. |
| `/ai-tools:toolkit-validate` | — | — | Validate this toolkit |


## Skills

Loaded on demand when the description matches the task — free until used.

| Skill | Invocation | Purpose |
|---|---|---|
| `angular-patterns` | model-invoked | Angular architecture - standalone components, signals, RxJS subscription management, state management, folder structure, and component testing |
| `api-design` | model-invoked | REST API design patterns, schema validation, versioning, error handling, and documentation |
| `database-design` | model-invoked | Database modeling patterns for SQL, NoSQL (Firestore), BigQuery |
| `diagnosing-bugs` | model or user | Diagnosis loop for hard bugs and performance regressions |
| `domain-modeling` | model-invoked | Build and sharpen a project's domain model |
| `esp32-serial-monitor` | model or user | Connect to an ESP32 device over USB serial, send commands, and capture/parse its tagged log output for interactive debugging and manual protocol testing |
| `fastapi-patterns` | model-invoked | FastAPI conventions - routers, Pydantic schemas, Depends() query models, pydantic-settings, get_db, AsyncClient tests, wiring/dependencies/entrypoints split |
| `git-workflows` | model-invoked | Git branching strategies, PR conventions, merge workflows, commit message standards, and conflict resolution patterns |
| `grill-me` | model or user | A relentless interview to sharpen a plan or design. |
| `grill-with-docs` | model or user | A relentless interview to sharpen a plan or design, which also creates docs (ADR's and glossary) as we go. |
| `grilling` | model-invoked | Grill the user relentlessly about a plan, decision, or idea |
| `jira-board-extractor` | model or user | Read-only Jira Cloud board data collection skill for backlog, epics, sprints, board configuration, and issue details |
| `knowledge-base` | model or user | Projektowanie, porządkowanie i utrzymanie bazy wiedzy czytanej przez agentów AI - warstwy L0-L4, metadane, szablony dokumentów, walidacja i automatyzacja |
| `react-patterns` | model-invoked | React 19 architecture - component and hook design, TanStack Query server state, react-hook-form + zod forms, Radix UI primitives, Tailwind styling, and Testing… |
| `sdlc-context` | model or user | Etap 1 z 3 pipeline SDLC (orkiestrator: sdlc-run): zbiera kontekst repo (mapa plików, ADR, konwencje, ryzyka), proponuje tier trivial/standard/full i prowadzi… |
| `sdlc-implement` | model or user | Stage 3 of 3 of the SDLC pipeline (orchestrator: sdlc-run): implements an accepted sdlc-plan plan |
| `sdlc-plan` | model or user | Etap 2 z 3 pipeline SDLC (orkiestrator: sdlc-run): z zatwierdzonego kontekstu (sdlc-context) pisze plan implementacji - mapa plików, interfejsy, kroki, macierz… |
| `sdlc-run` | model or user | Orkiestrator pipeline SDLC: prowadzi zmianę od opisu pomysłu przez kontekst (sdlc-context), plan (sdlc-plan), implementację, review kodu i testy (sdlc-implemen… |
| `ui-verify` | model or user | Physically click through the running frontend in a real Chrome browser (via the chrome-devtools MCP server) and check each screen/flow against a plan or checkl… |


## Rules

Path-scoped standards. Installed with `scripts/install.py`; they load when a matching file is read.

| Rule | Applies to | Purpose |
|---|---|---|
| `architecture-decisions` | `docs/**/adr/**/*.md`, `docs/**/bdr/**/*.md`, `**/adr-*.md` | ADR (Architecture Decision Record) template and process |
| `cpp-embedded-coding-standards` | `**/*.cpp`, `**/*.h`, `**/*.hpp`, `**/*.ino` | Embedded C++/Arduino/ESP32 conventions - non-blocking loops, heap/String caution, PROGMEM, structured log tagging, pin safety, watchdog-safe loops |
| `error-handling-patterns` | `**/*.py`, `**/*.{ts,tsx,js,jsx}` | Error handling patterns for Python backend and TypeScript frontend - exception hierarchy, a default {detail, code} HTTP error contract with an additive RFC 945… |
| `knowledge-base` | `docs/**/*.md`, `CONTEXT.md`, `PRODUCT.md`, `**/CONTEXT.md` | Konwencje bazy wiedzy dla agentów - reguły edycji dokumentów w docs/ |
| `powershell-coding-standards` | `**/*.ps1`, `**/*.psm1` | PowerShell 7+ coding standards - script structure, naming, error handling, Pester tests |
| `python-coding-standards` | `**/*.py` | Python 3.12+ coding standards - Ruff, mypy strict, pytest, FastAPI invariants (detail in the fastapi-patterns skill) |
| `security-checklist` | `**/*.py`, `**/*.{ts,tsx,js,jsx}`, `**/*.{ps1,psm1}` | OWASP Top 10 security checklist - JWT auth, input validation, SQL injection, XSS, CSRF, rate limiting, secrets management |
| `typescript-coding-standards` | `**/*.{ts,tsx,mts,cts}`, `**/*.{js,jsx,mjs,cjs}`, `**/*.{html,scss,css}` | Framework-agnostic TypeScript/JavaScript standards - strict mode, formatting, complexity limits, naming |


## Hooks

Deterministic enforcement — these run regardless of what the model decides.

| Event | Matcher | Script | Action |
|---|---|---|---|
| `PreToolUse` | `Bash\|PowerShell` | `pre_bash.py` | Checking command safety |
| `PreToolUse` | `Read\|Edit\|Write\|NotebookEdit\|Grep\|Glob` | `guard_secrets.py` | Checking for credential files |
| `PostToolUse` | `Edit\|Write` | `format_after_edit.py` | Formatting |
