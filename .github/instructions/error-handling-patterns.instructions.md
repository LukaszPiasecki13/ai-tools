---
name: error-handling-patterns
description: "Error handling patterns for Python backend and TypeScript frontend - exception hierarchy, a default {detail, code} HTTP error contract with an additive RFC 9457 path, logging strategy. A project's own contract wins. Auto-loaded for Python and TypeScript files."
applyTo: **/*.py,**/*.{ts,tsx,js,jsx}
---

<!-- GENERATED FILE - DO NOT EDIT.
     Source: rules/error-handling-patterns.md
     Regenerate: python scripts/sync_copilot.py -->

# Error Handling Patterns

Rules: validate at entry points, catch only known exceptions, log once, never expose internal details in responses.

**A project's own error contract wins.** If it has one (an ADR, an existing handler), follow it
and extend it additively; never introduce a second one. The invariants below hold for any
contract; the default contract after them is for a project that has none, and is shaped so that
a project already on `{detail, code}` matches it.

## Invariants (every project)

1. **One base exception** for domain errors, carrying a human-readable message, a stable
   machine-readable `code`, and the HTTP status it maps to (directly or via a lookup).
2. **`code` on every domain error.** `UPPER_SNAKE`, naming the entity and condition
   (`DEVICE_NOT_FOUND`). The `code` is the contract with clients; the message is not — clients
   translate `code` and use the message only as a fallback.
3. **The message language is fixed per API** (one language, not a mix). Localisation is the
   client's job.
4. **Services raise domain exceptions, never `HTTPException`.** The API layer maps them. FastAPI
   dependencies count as API layer, but should still raise the domain exceptions, so the response
   carries `code` like every other error.
5. **Log once**, in the layer that catches. `logger.exception()` for unexpected errors.
6. **Never expose internals** (stack traces, SQL, paths) in a response.
7. **Validation errors follow the same envelope** as domain errors, with per-field detail in a
   dedicated array (`errors[]`), not smuggled into the `detail` field.

## Default contract (a project that has none)

```json
{
  "detail": "Device 42 does not exist in this organization",
  "code": "DEVICE_NOT_FOUND"
}
```

- `detail`: human-readable message, always a string.
- `code`: machine-readable identifier, always present on domain errors.
- Validation errors: per-field detail in `errors[]` (invariant 7). A project whose clients already
  read the Pydantic error array from `detail` keeps that until they are migrated.

**Moving to RFC 9457 is additive, never a flag day.** Add `type`, `title` and `status` next to
`detail` and `code`; both formats coexist. `type` is `urn:<project>:error:` + the kebab-case of
`code`, `title` is a short label derived from `code`, `detail` stays the full context. Clients
read the new fields first and fall back to `detail`/`code`; the old fields go only in a later
major version. Check non-browser consumers (firmware, other services) before changing a field.

```json
{
  "type": "urn:<project>:error:device-not-found",
  "title": "Device not found",
  "status": 404,
  "detail": "Device 42 does not exist in this organization",
  "code": "DEVICE_NOT_FOUND",
  "errors": [{"field": "email", "message": "..."}]
}
```

## Reference: Generic codes (for projects that have none)

| Status | Code (generic fallback) | When |
|--------|-------------------------|------|
| 400 | BAD_REQUEST | Malformed request |
| 401 | UNAUTHORIZED | Missing/invalid token |
| 403 | FORBIDDEN | Insufficient permissions |
| 404 | NOT_FOUND | Resource does not exist |
| 409 | CONFLICT | Duplicate or version conflict |
| 422 | VALIDATION_ERROR | Semantically invalid input |
| 500 | INTERNAL_ERROR | Never expose internal details |

Prefer specific codes (`DEVICE_NOT_FOUND`, `ACTIVATION_CODE_EXPIRED`) over generic fallbacks.

## Python Backend

**Exception hierarchy.** One base `APIError(Exception)` carrying `message`, `code` and a status.
Subclasses fix the status where it never varies (`NotFoundError` 404, `ConflictError` 409,
`ForbiddenError` 403, `AuthenticationError` 401, `ValidationException` 422, `GoneError` 410); for other
domain logic raise
`BadRequestError` with a specific `code`. Services never raise `HTTPException`; the API layer
catches `APIError` and maps it.

**Exception handlers**, registered in one module (for example `app/core/errors.py`):

- `APIError` handler: logs at `info` (4xx) or `error` (5xx), returns `{detail, code}`.
- Validation handler: returns the validation array (`errors[]`, see invariant 7).
- Catch-all: logs the exception and returns a fixed `"Internal server error"`, no internals.

To add the RFC 9457 fields, change the one function that builds the response body.

## Logging

- Structured logging: `logger.info("...", extra={"key": value})`.
- 4xx errors at `info`, 5xx errors at `error`, unhandled exceptions at `exception`.
- Log the request path and method for every API error, not just unhandled ones.

## TypeScript Frontend

Framework-neutral rules; framework specifics live in the `react-patterns` / `angular-patterns`
skills.

- Handle errors in one place (HTTP client interceptor or query client), not in every component.
- 401 → end the session and route to login; 403 → permission message; network error →
  connection message; everything else → surface to the component.
- Map `code` to a user-facing message in one table. Fall back to the server `detail` only when
  `code` is missing or unknown, then to a generic message.
