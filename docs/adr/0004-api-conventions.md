# ADR-0004: API conventions

## Decision

All backend endpoints follow the rules below. The first module that uses them is WBS-5.1 (`backend/app/opportunities/`).

| Status | Date | Activity | Owner |
|---|---|---|---|
| Proposed | 2026-11-28 | WBS-5.1, WBS-14.7 (API conventions) | Yavuz (Backend & API Manager) |
| Accepted | 2026-12-05 | WBS-5.1 (review of PR #54) | The team (architecture review: Furkan) |

## 1. URLs and methods

- Resources are plural nouns: `/opportunities`, `/opportunities/{id}`.
- `POST` creates (201), `GET` reads (200), `PATCH` changes only the fields that are sent (200), `DELETE` removes (204).
- A state change that is more than a field update is an action under the resource: `POST /opportunities/{id}/publish`, `/close`, `/reopen`, `/archive`.
- The current user's own records: `/opportunities/mine`.
- No version prefix for now. The frontend calls the backend through `buildApiUrl()` in `frontend/src/lib/api.ts`.

## 2. JSON

- Field names are `snake_case`.
- IDs are UUIDs made by the backend.
- Times are ISO 8601 with a time zone, for example `2026-12-20T23:59:00+03:00`. The API rejects a time without a time zone.
- A list response is `{"items": [...]}`.

## 3. Errors

Every error has the same body (NFR-19, unified error format):

```json
{
  "error": {
    "code": "validation_failed",
    "message": "Some fields are not valid.",
    "fields": [
      {"field": "title", "code": "string_too_short", "message": "String should have at least 1 character"},
      {"field": "requirements.0.threshold", "code": "invalid_threshold", "message": "min: Input should be 'A1', 'A2', 'B1', 'B2', 'C1' or 'C2'"}
    ]
  }
}
```

- `code` is a stable English code. The frontend chooses the Turkish or English text from the code; `message` is a fallback for developers.
- `fields` appears only on validation errors. `field` is the path in the request body, with list positions as numbers, so the form shows each error next to its field (FR-25).
- Error logs never contain personal data.

| Status | When | Example `code` |
|---|---|---|
| 401 | No user, or the login is not valid | `not_authenticated` |
| 403 | The user is logged in but may not do this (FR-08), or the account is suspended (FR-05) | `forbidden`, `not_owner`, `not_verified`, `account_suspended` |
| 404 | The record does not exist, or the user may not know that it exists | `opportunity_not_found` |
| 409 | The record is in a state that does not allow the action | `invalid_status_change` |
| 422 | A field is not valid | `validation_failed` |
| 500 | Unexpected error; the details are only in the log | `internal_error` |
| 503 | A service the endpoint needs is not configured or not available; trying again later can work | `not_configured` |

A draft of another owner returns 404, not 403, so that the API does not show that it exists.

## 4. Code structure

Each module is a package in `backend/app/<module>/`:

| File | Contents |
|---|---|
| `schemas.py` | Pydantic request and response models (the API contract) |
| `models.py` | The module's records (plain Python, no FastAPI) |
| `service.py` | The rules. It raises `ApiError` and never imports FastAPI. |
| `repository.py` | The repository interface and the in-memory version (ADR-0003) |
| `api.py` | The FastAPI router: reads the request, calls the service, returns the response |

`create_app()` in `backend/app/main.py` includes every router and the shared error handlers from `backend/app/errors.py`.

## 5. The current user

Routes get the user from `get_current_user` (login required) or `get_optional_user` (login optional) in `backend/app/auth/current_user.py`. Both return a `CurrentUser` with `id`, `role` (`student`, `owner`, `admin`), `verified` and `suspended`.

The file has two layers:

| Function | What it does | Who changes it |
|---|---|---|
| `authenticate` | Finds out who sends the request, or returns no user | WBS-1.1 replaces its body. Until then nobody is logged in. Tests replace it with `app.dependency_overrides`. |
| `get_current_user` | No user: 401 `not_authenticated`. Suspended account: 403 `account_suspended` (FR-05). | Nobody: every route gets these rules, so no route can forget them (NFR-03). |
| `get_optional_user` | No user or a suspended account: no user, so the request is handled as a visitor's | Nobody |

Routes never check `suspended` themselves. Tests replace `authenticate`, not the two functions above, so that the rules also run in tests.

## Consequences

- The OpenAPI document generated from the code (`/openapi.json`) is the API specification of the Design Specification (WBS-16.3).
- A module that needs a new error `code` adds it to the table in its own design section, not here.
