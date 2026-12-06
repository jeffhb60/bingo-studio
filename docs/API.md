# Bingo Studio browser API guide

Development contract for the upcoming v0.5.0 pre-release. The machine-readable
contract is `/openapi.json`; interactive Swagger is `/docs`. This is not a public
production API or the final game caller UI. No third-party scripts should receive
real credentials. See [security](SECURITY.md) and [Phase 4](PHASE_4.md).

## Start a disposable local instance

Use a disposable development database and accounts; verify the configured database
URL before running migrations or account commands. Do not paste passwords into
terminal arguments, logs or screenshots. PowerShell example:

```powershell
$env:BINGO_DATABASE_URL = "sqlite:///bingo-api-demo.db"
uv run --locked alembic upgrade head
uv run --locked python -m bingo_studio.cli.games seed-classic
uv run --locked python -m bingo_studio.cli.accounts create demo
$env:BINGO_AUTH_ORIGIN = "http://127.0.0.1:8000"
$env:BINGO_AUTH_ALLOW_INSECURE_LOOPBACK = "1"
uv run --locked uvicorn bingo_studio.main:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Use a fresh database or skip the create command if the disposable account already
exists. Open `http://127.0.0.1:8000/docs`, not another hostname. HTTPS is the default;
this insecure cookie exception is only for explicitly enabled local loopback testing.
The browser manages the session and nonce cookies; Swagger's Authorize dialog cannot
set an HttpOnly cookie. Do not enter session tokens there. Obtain a CSRF proof and
login using the documented endpoints. Unsafe calls require the same exact Origin,
`X-CSRF-Token`, cookies and uncompressed `application/json`. If a browser omits
Origin, use a same-origin client supplying it explicitly, not a disabled guard.

## Operations

Prefix every path below with `/api/v1`. All gameplay and preference routes require a
live login session. Every non-GET operation requires a valid CSRF proof, including
anonymous login and idempotent logout. Read-only requests also validate target
scheme and Host. The authentication cookie is separate from a saved game session.

| Method | Path | Success | Purpose |
| --- | --- | --- | --- |
| GET | `/auth/csrf` | 200 | Obtain proof; may issue nonce cookie |
| POST | `/auth/login` | 200 | Provisioned account login; new cookie |
| GET | `/auth/me` | 200 | Current identity |
| POST | `/auth/logout` | 200 | Revoke supplied login session; clear cookies |
| POST | `/auth/password` | 200 | Replace password; revoke all account sessions |
| GET | `/games` | 200 | Latest accessible versions |
| POST | `/games` | 201 | Create private game |
| GET | `/games/versions/{version_id}` | 200 | Get accessible immutable version |
| POST | `/games/{definition_id}/versions` | 201 | Append private version |
| GET | `/sessions` | 200 | List saved sessions |
| POST | `/sessions` | 201 | Create session pinned to version |
| GET | `/sessions/{session_id}` | 200 | Current committed round |
| POST | `/sessions/{session_id}/draw` | 200 | Draw or replay receipt |
| POST | `/sessions/{session_id}/reset` | 200 | Reset or replay receipt |
| DELETE | `/sessions/{session_id}` | 204 | Revision-checked deletion; no body in response |
| POST | `/sessions/clear-selected` | 200 | Atomic explicit bulk deletion |
| GET | `/preferences` | 200 | Read own preferences |
| PUT | `/preferences` | 200 | Replace all four preferences |

`/health` is an unauthenticated process liveness check outside the versioned API.

## Interactive smoke test

1. Execute GET `/auth/csrf`; copy `csrf_token` into the `X-CSRF-Token` field for
   POST `/auth/login`. Supply disposable username and password, then execute.
   Check GET `/auth/me`. Obtain a fresh CSRF proof after login.
2. Execute GET `/games`; copy the actual shared classic `version_id`. Execute POST
   `/sessions` with that ID and the fresh proof. Copy `summary.session_id` and
   `summary.revision`. Examples use fictitious UUIDs; they do not identify real rows.
3. Generate a new request UUID using PowerShell `[guid]::NewGuid().ToString()`.
   POST `/sessions/{session_id}/draw` with `expected_revision` from the response
   and `request_id` from PowerShell. Use the same ID and revision to replay and
   confirm the result is identical. GET the session; history must contain one call.
4. Submit a different request UUID with the old revision. Verify 409
   `revision_conflict`. GET current session state; do not silently update the
   pending command to the new revision. For a deliberate new draw, use a new UUID
   and the current revision. Reset works similarly; require confirmation.
5. Stop and restart the server if desired. Obtain fresh CSRF proof; the saved game
   and unexpired login survive restart. Verify the session history and revision.
6. Optionally test PUT `/preferences` using a complete replacement, or DELETE
   a disposable session using the current expected revision. DELETE returns 204
   with no content. Logout using current proof and `{}`. GET `/auth/me` now returns
   401. Stop the server and remove the temporary variables:

```powershell
Remove-Item Env:BINGO_AUTH_ORIGIN
Remove-Item Env:BINGO_AUTH_ALLOW_INSECURE_LOOPBACK
Remove-Item Env:BINGO_DATABASE_URL
```

Do not run destructive steps against important saved sessions. Restore any
preexisting environment configuration as appropriate.

## Contracts and recovery

Use canonical lowercase hyphenated UUIDs, exact integer revisions, and strict JSON.
Auth bodies are capped at 4 KiB, gameplay bodies at 256 KiB. Definitions contain five
matching ASCII headings, 1–200 items per column, name and text call values at most
128 code points. Numeric call inputs are signed 64-bit integers; response call values
are normalized strings. Bulk deletion accepts at most 100 unique explicit targets.
Preferences use title (1–60), tagline (1–140), accent (lime, sky, rose, violet, amber),
and integer history limit 0–50. Input limits are not retroactive output limits.
JavaScript clients must handle integers losslessly or reject unsafe precision, not
silently round. The API never exposes future draw order, password hashes or raw
login tokens in JSON; matrix ordering comes from the definition, not the deck.

Every versioned API error handled before response start uses this shape:

```json
{"error":{"code":"revision_conflict","message":"Session revision conflict."}}
```

| Code | Status | Client handling |
| --- | --- | --- |
| `invalid_request` | 400 | Correct input; no Pydantic input echo |
| `authentication_required` | 401 | Login or reauthenticate |
| `origin_denied`, `csrf_failed`, `forbidden` | 403 | Verify origin, refresh proof or stop |
| `resource_not_found` | 404 | Refresh list; foreign and absent are identical |
| `method_not_allowed` | 405 | Check method and Allow header |
| `revision_conflict` | 409 | Read latest state; require new deliberate command |
| `request_conflict` | 409 | Do not reuse ID for different payload |
| `request_too_large` | 413 | Reduce payload |
| `unsupported_media_type` | 415 | Send uncompressed JSON |
| `rate_limited` | 429 | Respect Retry-After |
| `internal_error` | 500 | Reconcile if outcome uncertain |
| `database_contention` | 503 | Known rollback; Retry-After: 1 |
| `service_unavailable` | 503 | Ambiguous failure; no blanket retry |
| `http_error` | other | Generic unclassified framework error |

A draw/reset replay must reuse the identical session ID, action, request UUID and
expected revision, even after later actions. A historical receipt is not a current
session snapshot; GET the current session when needed. No automatic retry or
revision refresh is performed by the server. For non-idempotent writes (create,
revise, create session, delete), reconcile before repeating after an ambiguous
failure. Network errors and failures after response start may not use the envelope.

Production TLS/proxy configuration, docs access policy, distributed throttling,
pagination, resource limits, operational logs and performance acceptance remain
later work. This guide is a local smoke procedure, not proof that a real browser
was tested.
