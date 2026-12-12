---
name: fastapi-patterns
description: FastAPI conventions and the workflow for adding an endpoint end to end - REST conventions (URLs, status codes, errors, pagination, versioning), routers, Pydantic request/response schemas, Depends() query models, pydantic-settings, get_db, AsyncClient tests, the wiring/dependencies/entrypoints split, and the order schema, service, route, tests, migration. Use when designing or reviewing an HTTP API, writing or editing FastAPI code, or when asked to add or scaffold an endpoint.
---

<!-- GENERATED FILE - DO NOT EDIT.
     Source: skills/fastapi-patterns/SKILL.md
     Regenerate: python scripts/sync_copilot.py -->

# FastAPI Patterns

The invariants are in the `python-coding-standards` rule, already in context for `.py` files.
This skill holds the detail behind them, so a Python project that is not a FastAPI service never
pays for it.

Endpoint requested: **$ARGUMENTS** (empty when the skill loaded on its own: then use it as
reference, and follow "Adding an endpoint" only if one was asked for).

## Adding an endpoint

**1. Copy the project, not the template.** Read one existing endpoint in the same app and match
it: router location, dependency names, service boundaries, error mapping, test fixtures. If the
project has no endpoint yet, say so and propose the layering before generating it.

**2. Write the pieces in this order**, using the sections below for the shape of each:

1. Schemas (`schemas/<resource>.py`): request and response are separate types, never an ORM model.
   Every field carries its constraint (`min_length`, `ge`, `Literal`), because that is the
   validation. Query parameters get their own model used with `Depends()`.
2. Service (`services/<resource>_service.py`): the business logic and the database work. The route
   must stay thin enough that it has nothing to unit-test on its own.
3. Composition: if the project has the `wiring.py` / `dependencies.py` / `entrypoints.py` split,
   add `build_<resource>_service(session)` to the module's `wiring.py` and
   `get_<resource>_service = provide(build_<resource>_service)` to `dependencies.py`, so a CLI
   command or background task can reuse it. Without the split, compose it in `dependencies.py`.
4. Route (`api/<resource>.py`): wiring only.
5. **Authorization is not optional.** Every route states who may call it. A genuinely public route
   gets a comment saying why: an unauthenticated route with no explanation reads as an oversight.
6. Errors: the service raises the project's domain exceptions; one place per app maps them to
   HTTP. Never leak an internal message into the response body.

**3. Tests, in the same task**, at minimum: the success path with the status code asserted; each
validation boundary (`422`), parametrized; `401` and `403` where authorization applies; the
not-found path. Examples are in "API tests".

**4. Migrations.** If the endpoint needs a schema change, generate the migration with the
project's tooling (`alembic revision --autogenerate -m "..."`) and review it before running.
Never hand-write one.

**5. Finish.** Run the new tests and the linter and report the commands with their output. State
the contract in two lines (method, path, auth requirement, status codes) so it can go straight
into the API docs or the PR body.

## REST conventions

Decisions that belong to the API as a whole, not to one endpoint. When the project already
settled one of them, follow the project; the defaults below are for the case where it has not.

```
GET    /api/v1/reports            list          POST   /api/v1/reports       create (201)
GET    /api/v1/reports/{id}       get one       PATCH  /api/v1/reports/{id}  partial update
PUT    /api/v1/reports/{id}       full replace  DELETE /api/v1/reports/{id}  delete (204)
```

- Plural nouns for collections, kebab-case for multi-word paths (`/data-points`), nesting only
  for a real ownership relation (`/users/{id}/reports`), filters as query parameters.
- Status codes: `200` read/update, `201` create, `204` delete, `401` missing or invalid
  credentials, `403` valid credentials but not allowed, `404` no such resource, `409` duplicate or
  version conflict. `422` is what FastAPI returns for a request that fails schema validation;
  use `400` only for input that is well-formed but rejected by a business rule.
- **One error shape for the whole API**, produced in the single place that maps domain
  exceptions to HTTP. Without a project convention use
  `{"error": {"code": "VALIDATION_ERROR", "message": "...", "details": [{"field": "email", "issue": "..."}]}}`.
  `code` is machine-readable and stable; `message` is for humans and never carries internals.
- **One pagination shape.** Query model with `page`/`page_size` or `skip`/`limit` (not both),
  an upper bound on the page size, and a response that carries the total. Sorting is an
  allow-listed `sort_by` + `order`, never a raw column name from the client.
- Versioning in the URL path (`/api/v1`). Bump the major version only for a breaking change;
  keep the previous one for a stated deprecation period and record the break in the changelog.
- Service-to-service calls use a dedicated credential (`X-API-Key` or a client-credentials
  token), not a user's bearer token. If the API is rate limited, expose the limit through
  `X-RateLimit-Limit` / `-Remaining` / `-Reset` and `429` with `Retry-After`.
- OpenAPI is generated from the code: give each route a `summary`, `response_model`, and the
  error responses it can return (`responses={404: ...}`), and keep required vs optional fields
  explicit in the schema.

## Router structure

Examples below use `async`; a project on a synchronous SQLAlchemy session uses plain `def`
handlers and services throughout. Follow what the project already does - do not mix.

```python
from fastapi import APIRouter, Depends, status
from app.schemas.report import ReportCreate, ReportResponse
from app.services.report_service import ReportService
from app.dependencies import get_current_user, get_report_service

router = APIRouter(prefix="/reports", tags=["reports"])

@router.post("/", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
async def create_report(
    data: ReportCreate,
    service: ReportService = Depends(get_report_service),
    current_user: User = Depends(get_current_user),
) -> ReportResponse:
    return await service.create(data, current_user.id)
```

## Pydantic schemas
```python
from pydantic import BaseModel, Field, ConfigDict

class ReportBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    year: int = Field(ge=2020, le=2030)

class ReportCreate(ReportBase):
    """What the client sends."""

class ReportResponse(ReportBase):
    """What the server returns."""
    id: str
    status: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)
```

## Configuration (pydantic-settings)
```python
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str
    secret_key: str
    debug: bool = False
    allowed_origins: list[str] = []
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

settings = Settings()
```

## Query Parameters — Always Use Schema
Query parameters must **always** use a Pydantic schema with `Depends()`, even for a single parameter. Never scatter individual parameters in function arguments.

```python
# schemas/report.py
class ListReportsQuery(BaseModel):
    skip: int = Field(0, ge=0)
    limit: int = Field(100, ge=1, le=1000)
    status: str | None = None

# api/reports.py
@router.get("/", response_model=PaginatedResponse[ReportResponse])
def list_reports(
    query: ListReportsQuery = Depends(),
    service: ReportService = Depends(get_report_service),
) -> PaginatedResponse[ReportResponse]:
    reports, total = service.list_reports(query.skip, query.limit, query.status)
    return PaginatedResponse(items=reports, total=total, skip=query.skip, limit=query.limit)
```

**Why:** Centralizes validation, defaults, and documentation. Reusable across endpoints. Consistent signatures.

## Dependencies
```python
from collections.abc import AsyncGenerator

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        yield session
```

## Composing Services Outside HTTP Requests

Startup code, a CLI command, or a background task needs a session too, and it must not
hand-roll its own open → commit → rollback → close. Give the project one context manager that
opens a session, rolls back on **any** exception (including `SystemExit`), always closes, and
**never commits** — the transaction boundary stays with the service, exactly like in a request.
Expose it next to the request-scoped session dependency (`get_db`).

Split *composing* an object graph from the two ways of *calling* it, one file each per module:

| File | Role | Must not know about |
|------|------|----------------------|
| `wiring.py` | The only place that assembles services: `build_<x>(session) -> X`, pure functions, no I/O, no commit | FastAPI, `dependencies.py` |
| `dependencies.py` | Adapts builders to FastAPI: `get_<x> = provide(build_<x>)`, plus dependencies that exist only in HTTP (current user, permissions) | Composing object graphs itself |
| `entrypoints.py` | The non-HTTP counterpart to a router: `with scope() as session: service = build_<x>(session); service.method(...)`, applies domain error policy. Exists only in a module that has such an operation | Committing, returning ORM entities, `dependencies.py` |

Rules:
- A builder takes the session and only what genuinely varies between calls; it reads
  configuration itself (`get_settings()`). The calling actor (for an audit trail, etc.) is a
  method argument on the service, not a builder argument — it depends on the call, not on
  composition.
- Call another module's builder through a module import (`from app.x import wiring as
  x_wiring`, then `x_wiring.build_y(session)` inside a function body) rather than importing the
  function by name. A module-level `from x import wiring as x_wiring` doesn't execute anything,
  so it tolerates a cycle between two modules' `wiring.py` files that each need a service from
  the other — importing a specific function by name does not.
- `dependencies.py` never composes; it only wraps a builder as a FastAPI dependency via a
  `provide(builder)` helper that supplies `session=Depends(get_db)`. Assign the result to a
  module-level `get_<x>` name — that name is the key tests use for `dependency_overrides`.
- Code that isn't part of an HTTP request (`wiring.py`, `entrypoints.py`, services) never
  imports any module's `dependencies.py` — that would tie non-HTTP code to FastAPI.
- Only `entrypoints.py` opens a session outside a request. It never commits or touches
  repositories directly, and returns plain data (dataclass, enum, `None`), not ORM entities.
- Error policy has an owner: *domain* policy ("this failure is non-fatal because...") belongs
  in the entrypoint; *process* policy (exit code, "the app doesn't start") belongs in the thin
  driver (CLI command, `lifespan`, background-task registration) that calls the entrypoint and
  nothing else — no service, repository, or session import in the driver itself.

## API tests

With `asyncio_mode = "auto"` (see the rule), async tests need no marker.

```python
@pytest.fixture
def mock_service() -> AsyncMock:
    service = AsyncMock(spec=ReportService)
    service.get.return_value = ReportResponse(id="1", title="Test", ...)
    return service

async def test_create_report_success(client: AsyncClient, mock_service: AsyncMock):
    response = await client.post("/api/v1/reports", json={"title": "New", "year": 2024})
    assert response.status_code == 201

@pytest.mark.parametrize("invalid_year", [-1, 2019, 2031])
async def test_create_report_invalid_year(client: AsyncClient, invalid_year: int):
    response = await client.post("/api/v1/reports", json={"title": "X", "year": invalid_year})
    assert response.status_code == 422
```
