<!-- Example of a PROJECT-LOCAL rule: one project's concrete error contract. Nothing installs it.

     To use it, copy it to <project>/.claude/rules/error-contract.md, put this frontmatter at the
     very top, and edit it to match the project's own ADR:

     ---
     paths: ["**/*.py", "**/*.{ts,tsx,js,jsx}"]
     ---

     It was moved here in 2.9.0 from rules/error-handling-patterns.md, which every Python and
     TypeScript project installs: this text describes one project (Waterworks Monitoring
     Platform), so everywhere else it was wrong instructions paid for on every session.
     The generic invariants stayed in that rule. -->

# Error contract (project-specific)

## This Project: Waterworks Monitoring Platform

**Current contract** (shipped, read by frontend and firmware per ADR-0006):

```json
{
  "detail": "Device 42 does not exist in this organization",
  "code": "DEVICE_NOT_FOUND"
}
```

- `detail`: human-readable message (always a string)
- `code`: machine-readable error identifier (always present on domain errors)
- Validation errors: `detail` is an array of Pydantic `ValidationError.errors()`

**Direction: additive migration to RFC 9457**

No breaking changes. Plan: add RFC 9457 fields (`type`, `title`, `status`) alongside
existing `detail`/`code`, migrate client code to read from RFC 9457 fields first (with
fallback to `detail`/`code`), then remove old fields in a later major version. Example target:

```json
{
  "type": "urn:waterworks:error:device-not-found",
  "title": "Device not found",
  "status": 404,
  "detail": "Device 42 does not exist in this organization",
  "code": "DEVICE_NOT_FOUND",
  "errors": [{"field": "email", "message": "..."}]
}
```

**Implementation notes:**
- `type` is always `urn:waterworks:error:` + kebab-case of `code`
- `title` is a short label (from `code`); `detail` is the full context
- Validation `errors[]` replaces the current practice of putting `ValidationError.errors()` into `detail`
- Migration step 1: update handler to emit RFC fields; both formats coexist
- Firmware may need a bridge if it reads validation responses (unlikely in device auth flow)

## Python Backend (Waterworks Monitoring Platform)

### Exception hierarchy

The project uses `APIError(Exception)` as base with `message`, `code`, and status; subclasses
are `NotFoundError`, `AuthenticationError`, `ForbiddenError`, `ConflictError`, `ValidationException`,
and `GoneError`. All carry a `code` or accept one at construction.

- Use a specific subclass when the status code is always the same (e.g., `NotFoundError` →
  404; `ConflictError` → 409).
- For custom domain logic, raise `BadRequestError` with a specific `code`.
- Never raise `HTTPException` from services; let the API layer catch `APIError` and map it.

### FastAPI exception handler

Registered in `app/core/errors.py`:

- `APIError` handler logs to `info` (4xx) or `error` (5xx) and returns `{"detail", "code"}`.
- `ValidationError` (Pydantic) handler returns validation array in `detail` (to be migrated to
  `errors[]` per migration plan above).
- Catch-all handler logs unhandled exceptions and returns fixed `"Internal server error"` with
  no `code`.

**To add RFC 9457 fields:**
Update `_error_response()` to emit `type`, `title`, `status` alongside `detail` and `code`.
Both formats coexist until clients (frontend, firmware) are fully migrated.
