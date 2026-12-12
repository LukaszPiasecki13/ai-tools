---
name: python-coding-standards
description: Python 3.12+ coding standards - Ruff, mypy strict, pytest, FastAPI invariants (detail in the fastapi-patterns skill). Auto-loaded for Python files.
applyTo: **/*.py
---

<!-- GENERATED FILE - DO NOT EDIT.
     Source: rules/python-coding-standards.md
     Regenerate: python scripts/sync_copilot.py -->

# Python Coding Standards

Python 3.12+ with FastAPI or Django REST. Toolchain: Ruff, mypy strict, pytest.

## Comment and Identifier Language

Code, identifiers, and code comments/docstrings are always written in English, regardless of
what language the project's documentation (README, `docs/`, ADRs) uses. This keeps source
readable for tooling, linters, and any contributor who doesn't share the docs' language.
User-facing strings (API messages shown to end users, UI labels) follow the product's target
language instead — that's a product decision, not a code-comment one.

## Package Management

Follow the package manager the project already uses — never introduce a second one.

| Project state | Use | Lockfile |
|---------------|-----|----------|
| New project, free choice | `uv` | commit `uv.lock` |
| Existing `uv.lock` | `uv` | commit `uv.lock` |
| Existing `requirements.txt` / `pyproject.toml` with pip | `pip` inside the project `.venv` | commit pinned `requirements*.txt` |
| Existing `poetry.lock` | `poetry` | commit `poetry.lock` |

Invariants regardless of tool:

- Never install into the system interpreter. Always the project's virtual environment
  (`uv run` / `.venv/bin/python` / `.venv\Scripts\python.exe`).
- Never commit `.venv/`.
- Adding or upgrading a dependency is a decision, not a side effect: propose it and get
  approval before installing.

## Formatting Rules (Ruff)

- Line length: 88 characters
- Indent: 4 spaces
- Quotes: double (`"`)
- Imports: stdlib, then third-party, then local (isort-compatible)

## Type Safety (mypy strict)

All functions must have full type annotations.

Exception - FastAPI route handlers: the response contract is `response_model=` on the
decorator, so a missing return annotation on a handler that declares it is not a review finding.
`mypy --strict` still reports `no-untyped-def` for it, so silence it with a per-module override
for the `api` packages rather than line-by-line ignores. Everything below the router (services,
repositories, helpers) is annotated with no exceptions.
A project that cannot enable `strict` yet records the gap and a plan in an ADR instead of
silently setting `strict = false`.

```python
# Use | for unions (Python 3.10+)
def get_user(user_id: str) -> User | None: ...

# Type aliases
from typing import TypeAlias
ReportMap: TypeAlias = dict[str, list[ReportResponse]]

# Protocol for structural typing
from typing import Protocol
class Repository(Protocol):
    async def get(self, id: str) -> dict | None: ...
    async def save(self, data: dict) -> str: ...
```

## FastAPI (when the project uses it)

Invariants. The examples, the session dependency and the composition pattern are in the
`fastapi-patterns` skill: load it before adding or changing a router, schema, dependency,
settings class or service wiring.

- Routes are wiring only; business logic and database work live in services. Follow the
  project's `async def` or plain `def` style throughout - do not mix.
- Request and response are separate Pydantic schemas; never return an ORM model.
- Query parameters always go in a Pydantic schema used with `Depends()`, even a single one.
- Configuration comes from one `pydantic-settings` `BaseSettings` class.
- The service owns the transaction. Code outside a request opens its session through the
  project's scope helper, which rolls back on any exception, always closes, and never commits.
- Non-HTTP code (services, `wiring.py`, `entrypoints.py`, CLI commands, background tasks) never
  imports a `dependencies.py`.

## Code Quality Rules

| Rule | Limit |
|------|-------|
| Cyclomatic complexity | max 10 |
| Function length | ~50 lines |
| File length | ~300 lines |

### Prefer
- f-strings over `.format()`
- `pathlib.Path` over `os.path`
- Structural pattern matching (`match`/`case`) for multi-branch logic
- Dependency injection over global mutable state

### Avoid
```python
# Mutable default arguments - BUG
def bad(items: list = []):  ...
def good(items: list | None = None):
    items = items or []

# Bare except - NEVER
try: ...
except:  ...
# Instead:
except (ValueError, KeyError) as e:
    logger.error(f"Processing failed: {e}")
```

## Testing (pytest)

Async projects set this in `pyproject.toml`, so no test needs `@pytest.mark.asyncio`:
```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
```

- Parametrize cases that differ only in data instead of copying a test.
- Mock with `spec=` (`AsyncMock(spec=ReportService)`), so a renamed method fails the test.
- API test examples (`AsyncClient`, status codes, `422` boundaries) are in the `fastapi-patterns`
  skill.

## Docstrings

Add only to: public API functions, complex business logic, non-obvious algorithms.
Skip for: private helpers, simple CRUD, test functions.
Format: Google style with `Args`/`Returns`/`Raises` sections.

---

## Naming Conventions

| Element | Convention | Example |
|---------|-----------|----------|
| Module/file | snake_case | `report_service.py` |
| Class | PascalCase | `ReportService` |
| Function/method | snake_case | `get_by_company()` |
| Variable | snake_case | `report_count` |
| Constant (module-level) | UPPER_SNAKE | `MAX_RETRY_COUNT` |
| Private | leading underscore | `_validate_input()` |
| Type alias | PascalCase | `ReportMap` |
| Pydantic schema | PascalCase + suffix | `ReportCreate`, `ReportResponse` |
| FastAPI router | snake_case | `report_router` |
| Test function | `test_` + descriptive | `test_create_report_with_invalid_year()` |
| Fixture | snake_case, noun | `mock_service`, `db_session` |
| Repository instance (var/attr/param) | `<domain>_repo` | `reports_repo`, `data_points_repo` |

- Boolean variables/params: `is_`, `has_`, `can_` prefix (`is_active`, `has_permission`)
- Async functions: no special naming (`async` keyword is sufficient)
- Abbreviations allowed: `db`, `id`, `url`, `api` - avoid all others

## API and Database Naming

| Element | Convention | Example |
|---------|-----------|----------|
| URL path | kebab-case, plural | `/api/v1/data-points` |
| Query param | snake_case | `?company_id=abc&page_size=20` |
| JSON field | snake_case | `created_at`, `company_id` |
| DB table | snake_case, plural | `reports`, `data_points` |
| DB column | snake_case | `created_at`, `company_id` |
| DB index | `idx_` + table + columns | `idx_reports_company_status` |
