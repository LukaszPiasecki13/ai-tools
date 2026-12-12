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

_None._


## Skills

Loaded on demand when the description matches the task — free until used.

| Skill | Invocation | Purpose |
|---|---|---|
| `adr` | model or user | Record an architecture or business decision as a numbered ADR/BDR in the repo's decision directory (default docs/technical/adr/ or docs/business/bdr/). |
| `angular-patterns` | model-invoked | Angular architecture - standalone components, signals, RxJS subscription management, state management, folder structure, and component testing |
| `commit` | model or user | Stage the right files and write a Conventional Commits message from the actual diff |
| `database-design` | model-invoked | Database modeling patterns for SQL, NoSQL (Firestore), BigQuery |
| `diagnosing-bugs` | model or user | Diagnosis loop for hard bugs and performance regressions |
| `domain-modeling` | model-invoked | Build and sharpen a project's domain model |
| `esp32-serial-monitor` | model or user | Connect to an ESP32 device over USB serial, send commands, and capture/parse its tagged log output for interactive debugging and manual protocol testing |
| `fastapi-patterns` | model or user | FastAPI conventions and the workflow for adding an endpoint end to end - REST conventions (URLs, status codes, errors, pagination, versioning), routers, Pydant… |
| `grill-me` | model or user | A relentless interview to sharpen a plan or design. |
| `grill-with-docs` | model or user | A relentless interview to sharpen a plan or design, which also creates docs (ADR's and glossary) as we go. |
| `grilling` | model-invoked | Grill the user relentlessly about a plan, decision, or idea |
| `jira-board-extractor` | model or user | Read-only Jira Cloud board data collection skill for backlog, epics, sprints, board configuration, and issue details |
| `knowledge-base` | model or user | Projektowanie, porządkowanie i utrzymanie bazy wiedzy czytanej przez agentów AI - warstwy L0-L4, metadane, szablony dokumentów, walidacja i automatyzacja |
| `onboard-project` | model or user | Set up a repository for this toolkit - detect the stack, write CLAUDE.md, install path-scoped rules and permission settings |
| `react-patterns` | model-invoked | React 19 architecture - component and hook design, TanStack Query server state, react-hook-form + zod forms, Radix UI primitives, Tailwind styling, and Testing… |
| `sdlc-context` | model or user | Etap 1 z 3 pipeline SDLC (orkiestrator: sdlc-run): zbiera kontekst repo (mapa plików, ADR, konwencje, ryzyka), proponuje tier trivial/standard/full i prowadzi… |
| `sdlc-implement` | model or user | Stage 3 of 3 of the SDLC pipeline (orchestrator: sdlc-run): implements an accepted sdlc-plan plan |
| `sdlc-plan` | model or user | Etap 2 z 3 pipeline SDLC (orkiestrator: sdlc-run): z zatwierdzonego kontekstu (sdlc-context) pisze plan implementacji - mapa plików, interfejsy, kroki, macierz… |
| `sdlc-run` | model or user | Orkiestrator pipeline SDLC: prowadzi zmianę od opisu pomysłu przez kontekst (sdlc-context), plan (sdlc-plan), implementację, review kodu i testy (sdlc-implemen… |
| `security-scan` | model or user | Audit the current changes against the OWASP security checklist in an isolated subagent |
| `setup-ai-tools` | model or user | Automated setup for new repository - run this once in new repo to install templates and all coding rules at once |
| `token-audit` | model or user | Measure where Claude Code sessions spend tokens from the local transcripts, and turn recurring mechanical work into scripts |
| `toolkit-validate` | model or user | Validate this toolkit - frontmatter, manifests, cross-references and the generated Copilot mirror |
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
