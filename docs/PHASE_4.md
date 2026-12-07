# Phase 4 — Application services and API

Target v0.5.0. Branch `feature/phase-4-application-api`.

References: FR-01–FR-06, FR-08–FR-10, FR-12; NFR-01–NFR-03, NFR-07; `ARCHITECTURE.md`, ADR-0002 and ADR-0004. Phase 4 builds on the existing authenticated transaction boundary. Do not expose trusted host repositories or raw game snapshots through HTTP.

## Verified v0.4.0 baseline

- Main commit `58ccf7b27a087a935a62996bce124425278421ddb6ae175ab18d2bf5b1cae5ae`.
- [Phase 3 PR CI](https://github.com/jeffhb60/bingo-studio/actions/runs/47621536922): all three jobs passed.
- [Merged main CI](https://github.com/jeffhb60/bingo-studio/actions/runs/47621787543): Ubuntu SQLite 444 passed in 67.83 s; Windows SQLite 444 passed in 70.60 s; PostgreSQL 17 integration 229 passed in 57.08 s. SQLite jobs reported 99% branch-enabled measured coverage, Ruff and strict mypy passed (36 source files).
- [v0.4.0 pre-release](https://github.com/jeffhb60/bingo-studio/releases/tag/v0.4.0) published 2026-12-06 07:15:10 UTC. These results are from actual GitHub CI job logs, not preparation estimates. Real browser/terminal smoke test output was not supplied; the intermittent CLI password issue remains unresolved, and production security and deployment remain future work.

## Increment 4A: application ports

Define service-facing, transport-neutral interfaces, not raw persistence repository interfaces. The existing `AuthenticatedGames` adapter already owns the authentication check and transaction; extracting lower-level operations into a second transaction would weaken ADR-0004.

- `application/game_contracts.py`: relocate the existing immutable `GameVersion`, `SessionSummary`, `SessionView`, and `CommandOutcome` value types. Retain exact fields, command/revision bounds and receipt `to_data()` representation. These internal results are not public HTTP schemas. `SessionView` contains only definition-order matrix, drawn history and progress, never the `StoredSession`, snapshot, shuffled deck or login token. Public response filtering is 4D.
- `application/game_errors.py`: relocate shared repository and command errors without changing the exception hierarchy. `AuthenticationRequired` remains in `application/ownership.py`. Backend errors and arbitrary ValueError are not public response text; error mapping is 4F. Existing infrastructure imports are aliases to the same types, not new subclasses.
- `application/game_ports.py`: define narrow `GameLibraryPort` (list/get/create/revise), `GameSessionPort` (create/get/list/draw/reset/delete/clear-selected), and `PreferencePort` (get/replace). The aggregate `AuthenticatedGamePort` combines all 13 operations. Each operation accepts an opaque token; never an owner ID or a client-supplied authenticated identity. No commit, database session, snapshot, seed or RNG methods in the port. Abstract protocol methods prevent incomplete explicit implementations from being instantiated. These protocols are static contracts, not runtime proof of authorization.
- `AuthenticatedGames` explicitly implements the aggregate port. Preserve the exact 3G authorization lock order, expiry checks, owner-scoped queries, revision and receipt behavior, and transaction commit semantics. Keep existing trusted infrastructure helpers for internal/bootstrap/test use. No changes to login, cookies, CSRF, rate limits, domain behavior, schema, migration or dependencies. Package remains v0.4.0 until 4H acceptance.
- Contract tests verify import independence, every method signature, aliases and exception identity, safe result shape, immutability, and canonical receipt compatibility. Existing authenticated integration tests exercise the same adapter under the portable DB harness.

## Planned remaining increments

| Increment | Scope |
| --- | --- |
| 4B | Application game library services; validation, shared classic bootstrap policy, owner-scoped listing and versions. |
| 4C | Session and preference use cases; atomic draw/reset/replay/delete, safe projections and resume. |
| 4D | Strict typed JSON request/response schemas, bounds and explicit public projections. |
| 4E | Versioned gameplay routes; reuse authentication cookie, origin/CSRF and authenticated application boundary. |
| 4F | Consistent sanitized HTTP errors; not-found privacy, revision/request conflict and contention semantics. |
| 4G | OpenAPI examples and request/response documentation; disposable local smoke test. |
| 4H | Full cross-engine API acceptance, documentation, version/lock update and v0.5.0 pre-release. |

## Acceptance gate for 4A

- [ ] New ports and result/error contracts do not depend on SQLAlchemy, FastAPI or infrastructure.
- [ ] Existing private use cases and secure projections conform to contracts; no client-controlled owner or transaction boundary change.
- [ ] Existing receipt storage format and prior exception imports preserved.
- [ ] Run locked lint (after formatting), format check, strict mypy, Alembic current/check and all tests with warnings as errors; commit and push.
- [ ] Verify real PostgreSQL in Phase 4 PR CI; no new routes or deployment claims in 4A.

### Preparation evidence

Python 3.13.5, reconstructed v0.4.0 source (the exact Git checkout and locked dependency set are not present in the preparation container). Six new tests passed. Full deterministic regression: 448 passed in 61.63 seconds, warnings treated as errors; branch-enabled coverage 99% (1623 statements, 13 missed; 320 branches, 11 partial). Two existing Hypothesis tests were not run because Hypothesis is unavailable. Expected full locked suite: 450 tests. Git patch was checked and applied to a reconstructed baseline with remote source formatting for the changed hunks. Ruff, strict mypy, uv lock verification and live PostgreSQL for 4A remain unverified here. Run the complete checks on the actual branch before committing.

## Increment 4B: game library services

Baseline: remote Phase 4A commit `41638cfbf70e103b489564b56bc6cf8f84e2df6588b5c53769c098ab68240b5c`. The user reports completing 4A; a new local verification transcript was not supplied.

- `GameLibraryService` accepts a `GameLibraryPort` and exposes list, get, create and revise use cases. The port owns the single transaction, including token-derived authorization and commit. No separate authentication lookup, supplied actor ID or trusted repository exposure.
- Creation/revision takes decoded definition data, with exactly `name`, `word`, `columns`, and optional `free_center`; each column takes only `letter` and `items`. The domain retains all existing normalization, heading/position and duplicate invariants. Reject NUL and unencodable Unicode for portable persistence; validation failures do not echo private game content. UUID arguments must already be parsed. Input validation can fail before authorization but never reveals storage data. Transport-level byte and collection-size limits, duplicate JSON key detection, and typed public schemas remain 4D–4E work; do not expose this service directly to unbounded network input.
- List latest accessible version per definition, shared classic first, then case-insensitive name, then definition UUID as a deterministic tie-breaker. Retrieve older accessible versions by their version UUID. Revision appends a new immutable version; existing sessions retain their pinned version. Foreign and absent resources are indistinguishable, including attempts to revise classic. No new copy/import/export/delete definition use cases in 4B; customization remains Phase 6.
- `python -m bingo_studio.cli.games seed-classic` initializes the shared classic definition explicitly after migration. It uses the existing trusted bootstrap repository, commits before reporting success, disposes the engine, and sanitizes recognized failures. Sequential re-runs return the same version; concurrent initialization may fail safely, not create duplicate shared games. Run the command once per database under trusted host control, not in every application worker. No automatic write on import or startup; a not-yet-initialized database may have an empty library.
- No new dependencies, routes, migrations, or package version changes. Authenticated adapter remains unchanged. No production readiness claim.

### Acceptance gate for 4B

- [ ] Domain validation and strict input shape, including attempted actor spoofing and malformed Unicode, pass.
- [ ] Owner-scoped library reads/writes, shared classic ordering, immutable revisions and pinned session behavior pass.
- [ ] Revoked token denial, sequential bootstrap idempotency and rollback tests pass.
- [ ] Run locked lint, format, strict mypy, Alembic current/check and full warnings-as-errors tests; commit and push.
- [ ] Repeat portable tests on PostgreSQL in Phase 4 PR CI.

### Preparation evidence

Python 3.13.5: 21 new tests (17 unit, 4 portable integration) passed in 1.52 s with warnings treated as errors. The reconstructed deterministic suite passed 469 tests in 67.56 s; branch-enabled coverage 99% (1691 statements, 14 missed; 334 branches, 12 partial). Expected locked suite: 471 tests. Disposable SQLite upgrade/current/check succeeded at revision 0002; invoking the actual seed CLI twice returned the same version UUID. The two existing Hypothesis modules were excluded because Hypothesis is unavailable; exact locked dependencies, Ruff, strict mypy and live PostgreSQL remain unverified here. The source baseline was reconstructed from prior packages, with remote Phase 4A contracts and document context checked. Run all checks on the actual branch before committing.

## Increment 4C: gameplay session and preference services

Baseline: remote Phase 4B commit `67e65ffb79e34569553bc5299ad383a88d5c498e2afca6d94b23f19702f0dfff`. User reports completing 4B; no new local verification transcript supplied.

- `GameSessionService` depends on `GameSessionPort` only. Start with a pinned accessible version; get/resume and list existing sessions; draw, reset, delete or clear an explicitly confirmed selection. Accept parsed UUIDs and exact integers in the signed 64-bit nonnegative revision range (reject bool, floats and strings). The existing port owns the transaction and derives the actor from the token. Service calls never pre-authorize separately, generate a request ID, refresh an expected revision, retry a failed command, or fetch a second snapshot after mutation. Return the original committed `CommandOutcome` for draw/reset, including historical replay and exhaustion; later presentation requests may explicitly retrieve the current state.
- List saved sessions newest `updated_at_us` first, UUID ascending for ties. Clear-selected validates and copies the entire supplied mapping before calling the port once. Even an empty selection is authenticated; a mixed-owner, missing or stale selection must roll back as one operation. Sessions created after confirmation are not selected implicitly. Confirmation UI and strict JSON list/duplicate-key/collection bounds belong to 4D–4E and Phase 5. Deletion removes receipts under the existing persistence contract; do not treat delete/create as request-ID-idempotent operations.
- `PreferenceService` depends only on `PreferencePort`. A replacement requires exactly `site_title`, `tagline`, `accent`, `history_limit`, with no actor or extra fields; domain normalization and allowed accents/lengths apply, with UTF-8 portability checks and generic validation failure. No partial patch semantics. The existing store remains last-writer-wins. History limit is a presentation preference only: changing it does not discard saved history or future deck state.
- New tests exercise exact delegation, validation without side effects, conflict propagation without retries, stable listing, full round exhaustion with repeated display values, resume using a fresh adapter, historical receipt replay after further draws/reset, cross-owner denials, atomic selected deletion and preference persistence/isolation. Safe views remain application types, not public HTTP schemas. No new route, dependency, migration or change to authentication/transaction policy. Package version remains 0.4.0.

### Acceptance gate for 4C

- [ ] New application services are framework independent and use only authenticated operation ports; no owner or deck parameters.
- [ ] Revision, request ID, exact replay, exhaustion, resume, reset and confirmed deletion behavior verified; no automatic retries.
- [ ] Preferences validated and isolated, history remains intact, revoked tokens denied.
- [ ] Run locked lint (including after formatting), format check, strict mypy, Alembic current/check and full warnings-as-errors suite; commit and push.
- [ ] Repeat portable integration tests against live PostgreSQL in Phase 4 PR CI.

### Preparation evidence

Python 3.13.5: 30 new tests (27 unit and 3 portable integration) passed in 2.16 seconds with warnings treated as errors. The reconstructed deterministic regression suite passed 499 tests in 74.94 seconds; branch-enabled coverage 99% (1747 statements, 14 missed; 344 branches, 12 partial), including 100% for both new service modules. Expected full locked suite: 501 tests. Disposable SQLite migration upgrade/current/check succeeded at revision 0002 without schema drift. Two existing Hypothesis modules were excluded because Hypothesis is unavailable in preparation. Ruff, strict mypy, exact locked dependencies and live PostgreSQL have not been verified for this increment. The test baseline was reconstructed from prior packages (including reconciliation of earlier formatting-sensitive patches), not a fresh Git checkout. The remote Phase 4B contracts and documentation context were reviewed; run all checks on the actual branch before committing.

## Increment 4D: typed gameplay request and response schemas

Baseline: remote Phase 4C commit `7b7b00bf3afebeac5c05d059d679e2b7e03ec8cadaa06a6cb87f283a4b7030b4`. User reports completing 4C; no new locked local verification transcript supplied.

- `web/game_schemas.py` defines Pydantic v2 strict, extra-forbidden request models for game definition create/revise, session creation, draw/reset commands, deletion, explicit bulk selection, and complete preferences replacement. No request accepts an owner ID, login token, snapshot, shuffled deck, or arbitrary checkpoint. UUIDs are canonical lowercase hyphenated strings on the wire, parsed to UUIDs for service calls; revisions remain exact nonnegative signed 64-bit integers. No coercion from booleans, floats or numeric strings. JavaScript consumers must not round revisions or numeric call inputs beyond safe integer precision; Phase 5 must handle such values losslessly or reject unsafe submissions rather than silently round them.
- Initial transport limits: 256 KiB decoded UTF-8 JSON body bytes, exactly five columns, 1–200 items per column (at most 1000 calls), 128 code points each for game name and text call value, signed 64-bit integer call values, and at most 100 explicitly selected deletion targets. Reject duplicate session IDs. Empty selection remains an authenticated no-op at the service boundary. Preference title/tagline bounds are 60/140 code points, history limit 0–50, and the existing five accents. Bounds apply to raw input before domain trimming. Game headings use ASCII letters; repeated headings remain legal. Service validation continues to enforce cross-field heading alignment, normalization and casefold duplicate rejection. These are network-input limits, not a change to the domain or existing stored data. Output schemas do not impose the new creation bounds on older valid stored definitions.
- `parse_request` bounds raw bytes before decoding, rejects duplicate object keys at any nesting depth, malformed UTF-8/JSON, nonstandard numeric constants, excessive recursion and invalid typed fields. It raises only static `RequestSchemaError` or `RequestTooLarge` messages; do not expose raw Pydantic errors, traceback context, validation inputs or request bodies. Phase 4E must bound bytes during ASGI streaming, require uncompressed JSON, enforce origin/CSRF and route parsed inputs through the existing services. Standardized HTTP error mapping belongs to 4F. The decoder does not by itself prevent oversized network buffering or slow requests.
- Frozen response models explicitly select public fields from application results: definition and version metadata with a shared boolean, session summary, round identity/status, counters, drawn history/current/previous, definition-order matrix, historical command outcome, preferences and deletion count. No owner UUID, internal shared key, raw token, password/hash, snapshots, cursor or future shuffled order. UUIDs serialize as strings; timestamps retain integer microseconds. Draw/reset responses project the original committed historical outcome, not a separate fresh snapshot; clients can explicitly GET current state later. Persistence receipt format is unchanged.
- No gameplay routes, migration or package version changes. Use Pydantic v2 already in the FastAPI dependency lock (remote 2.14.4); no new package or lock modification. Domain and application modules do not import the web models. Future API documentation is 4G; pagination, resource/load testing and production infrastructure limits remain open.

### Acceptance gate for 4D

- [ ] Strict input shape, UUID/revision type and bounds, nested extras and malformed/duplicate JSON are rejected without reflecting submitted content.
- [ ] Valid definitions and preferences pass through existing domain/service validation; old stored definitions remain representable.
- [ ] Response projections omit private ownership and secrets, and expose only drawn history plus definition-order matrix; historical outcomes remain stable.
- [ ] Run locked lint (after formatting), format check, strict mypy, Alembic current/check and full warnings-as-errors suite; commit and push.
- [ ] Streaming bounds, shared HTTP security, routes and error handling are verified in later Phase 4 increments; repeat portable integration tests on live PostgreSQL before v0.5.0.

### Preparation evidence

Python 3.13.5 and Pydantic 2.13.5 (remote lock specifies 2.14.4): 63 new unit tests passed in 0.15 seconds with warnings treated as errors. Reconstructed deterministic regression: 562 passed in 76.41 seconds, 99% overall branch-enabled coverage (1926 statements, 14 missed; 358 branches, 12 partial); schema module 100% (179 statements, 14 branches). Expected full locked suite: 564 tests. Disposable SQLite upgrade/current/check succeeded at revision 0002 without schema drift. Two existing Hypothesis modules were excluded because Hypothesis is unavailable. Ruff, strict mypy, exact locked dependencies and live PostgreSQL remain unverified for this increment. Baseline is reconstructed from earlier packages, not a fresh Git checkout; remote Phase 4C contracts and document context were reviewed. Run all checks on the actual branch before committing.

## Increment 4E: versioned gameplay HTTP routes

Baseline: remote Phase 4D commit `1fa47a7f97e3560037dd69578a8a8ab7d0b17bca8295e9a08ece9385ed430123`. User reports completing 4D; no locked verification transcript supplied.

- The factory wires authentication and `AuthenticatedGames` to the same session factory during lifespan and disposes its engine on shutdown. Optional injected services/ports are trusted composition/test seams, not request arguments; when only one is injected the other uses the configured database. No automatic migration or seed at startup. Routes instantiate the existing library, session and preference services and project explicit 4D response models. Database calls run on worker threads; no owner UUID or raw snapshot enters a response. There is no separate authentication transaction or automatic command retry.
- `BrowserSecurity` is shared by auth and gameplay routers within an app instance. Exact target scheme/Host for every operation, exact Origin and single session-bound signed CSRF header for every unsafe operation. Use the existing `/api/v1/auth/csrf` endpoint; refresh the proof after login/logout/password change. No CORS or forwarded-header trust added. Private API responses carry no-store and nosniff headers. `read_json_body` bounds the actual streamed bytes before decoding, rejects non-JSON/compressed input, duplicate content headers and invalid/mismatched lengths; 4096-byte auth and 256 KiB gameplay caps remain separate. The network/proxy must still enforce header, connection, time and total concurrency bounds before deployment.
- Routes under `/api/v1`: GET/POST `/games`; GET `/games/versions/{version_id}`; POST `/games/{definition_id}/versions`; GET/POST `/sessions`; GET/DELETE `/sessions/{session_id}`; POST `/sessions/{session_id}/draw` and `/reset`; POST `/sessions/clear-selected`; GET/PUT `/preferences`. Create and revise return 201; individual delete returns empty 204 and requires the expected revision in a JSON body; other successes return 200. Bulk delete accepts only the explicit target list. Lists are unpaginated in this development increment. Canonical path UUID validation, strict JSON parsing and application validation are required before executing the service; malformed requests can be rejected before authentication. Unknown/foreign resources are indistinguishable.
- Draw/reset return the committed historical receipt projection, including exact replay after later draws/reset; clients explicitly GET current state for matrix/history. Client chooses request UUID and expected revision. Never refresh either implicitly on retry. Create/revise/delete do not provide request-ID replay; ambiguous failures need reconciliation. Initial sanitized HTTPException mappings: malformed inputs 400, missing/revoked session 401, origin/CSRF 403, absent/foreign resource 404, stale revision/request mismatch 409, large body 413, unsupported media 415, known contention/unexpected failure 503. Final common error envelope and detailed semantics are 4F. No exception text or request body is reflected. Request bodies are manually decoded to avoid automatic input reflection or unbounded buffering. Basic OpenAPI request schemas inline nonrecursive Pydantic definitions; full examples/security documentation remain 4G.
- No new dependency, migration or version change. The app remains a local development pre-release. API performance, rate limiting beyond password operations, pagination, production deployment, real browser testing and operational monitoring remain outstanding.

### Disposable local Swagger smoke test

Use an existing disposable account or create one using the hidden-password CLI. Verify the database URL first. In PowerShell:

```powershell
uv run --locked alembic upgrade head
uv run --locked python -m bingo_studio.cli.games seed-classic
$env:BINGO_AUTH_ORIGIN = "http://127.0.0.1:8000"
$env:BINGO_AUTH_ALLOW_INSECURE_LOOPBACK = "1"
uv run --locked uvicorn bingo_studio.main:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open `http://127.0.0.1:8000/docs`. Obtain a CSRF token using GET `/api/v1/auth/csrf`, then POST `/api/v1/auth/login` using the header and disposable credentials. Obtain a fresh CSRF token after login. GET `/api/v1/games`, copy the shared classic `version_id`, POST `/api/v1/sessions` with `{"version_id":"<UUID>"}` and the fresh CSRF proof. Copy `summary.session_id` and `summary.revision` from the 201 response. For draw/reset, send a canonical UUID request ID (PowerShell `[guid]::NewGuid().ToString()`) and the expected revision in JSON; include the same current CSRF proof. GET `/api/v1/sessions/{session_id}` to inspect history and matrix. Use a new request ID and the current revision for each new command, or replay exactly the same payload to test idempotency. GET `/api/v1/sessions` lists your saved sessions. Logout with the current proof and `{}`. Swagger sends same-origin requests; if the browser omits Origin, use a same-origin client explicitly supplying it. Do not use real credentials or expose this insecure local mode. Stop the server and remove both environment variables after testing.

### Acceptance gate for 4E

- [ ] All 13 gameplay/preference operations reachable through HTTP, with strict inputs and public projections.
- [ ] Shared CSRF/origin/cookie guard, body streaming caps, revocation and cross-owner isolation verified; no separate authorization or retry transaction.
- [ ] Draw/reset receipt replay, conflict, resume, atomic selected deletion and preferences tested with real migrated database.
- [ ] Run locked lint (after formatting), format check, strict mypy, Alembic current/check and complete warnings-as-errors suite; commit and push.
- [ ] Repeat portable tests against live PostgreSQL in Phase 4 PR CI; complete shared error handling and OpenAPI review in 4F–4G.

### Preparation evidence

Python 3.13.5, FastAPI 0.128.2 and Pydantic 2.13.5, reconstructed baseline: five new tests (four portable database HTTP integration and one OpenAPI test) passed. Targeted run including existing HTTP auth and Phase 3 acceptance: 33 passed in 20.73 s. Reconstructed deterministic regression: 567 passed in 84.99 s with warnings treated as errors; overall branch-enabled coverage 99% (2090 statements, 19 missed; 370 branches, 15 partial), gameplay routes 97%, shared browser security 90%. Expected full locked suite: 569. Disposable SQLite upgrade/current/check passed at 0002 with no schema drift. Two existing Hypothesis modules were excluded because Hypothesis is unavailable. Ruff, strict mypy, exact lock, live PostgreSQL and actual Swagger browser smoke test remain unverified here. Run the full locked checks on the actual branch. Minor whitespace/test assertion layout cleanup followed the full run; targeted tests repeated against packaged files.


## Increment 4F: standardized API errors

Baseline: remote Phase 4E commit `5f490c62f00e7014a1d2bc0ede8d5a4d3cdda4e881eb39bfe498d94c165fd6fc`. The earlier packaging failure was a patch-context mismatch; the corrected integration was committed. The user reported proceeding after correction; final locked test output for 4E was not supplied.

`web/api_errors.py` defines a frozen typed error envelope, `{"error":{"code":"...","message":"..."}}`, static error specifications, typed `ApiError`, and framework handlers. This intentionally replaces the earlier FastAPI `detail` error body within `/api/v1` only. The development API is not yet a released v0.5.0 contract. Success responses and status codes are unchanged, including empty 204. Health and other non-API framework responses remain unchanged. Machine clients branch on the code, not the human-readable text.

| HTTP | Code | Client behavior |
| --- | --- | --- |
| 400 | `invalid_request` | Correct input; never replay invalid payloads automatically. Framework request validation also maps to this code. |
| 401 | `authentication_required` | For private routes, authenticate again as needed; for login/password failures, report generic denial. |
| 403 | `origin_denied` | Check configured origin; do not bypass security. |
| 403 | `csrf_failed` | Obtain a fresh same-origin proof; do not silently submit a different command. |
| 403 | `forbidden` | Generic framework denial. |
| 404 | `resource_not_found` | Missing or inaccessible resource; no ownership disclosure. |
| 405 | `method_not_allowed` | Check supported HTTP method; preserve framework Allow header. |
| 409 | `revision_conflict` | Retrieve current state and require a new deliberate action. Do not replace the revision on a pending command. |
| 409 | `request_conflict` | Request ID was used for a different command/revision; do not reuse it for a new action. |
| 413 | `request_too_large` | Reduce payload. |
| 415 | `unsupported_media_type` | Use uncompressed application/json. |
| 429 | `rate_limited` | Respect Retry-After (existing 60 s or 1 s concurrency throttle). |
| 503 | `database_contention` | Known transaction rollback, Retry-After: 1. An explicitly retried draw/reset must use the identical request ID and revision. |
| 503 | `service_unavailable` | Unexpected service/adapter failure; outcome may be ambiguous. Reconcile state before repeating non-idempotent writes; no automatic retry hint. |
| 500 | `internal_error` | Unexpected API boundary failure before response starts; reconcile as appropriate. |
| Other | `http_error` | Unclassified framework error; generic message and original HTTP status. |

- Shared browser guard and streaming body reader raise typed errors; preserve exact target/Origin/CSRF checks, request limits, and password throttles. Authentication and gameplay use the same 401 envelope, independent of account existence, password validity, expiry or revocation. Foreign and absent resources use the same 404 envelope. Distinguish stale revision and reused request ID without echoing identifiers, values or current revisions.
- Known contention is classified by the existing transaction adapter only; other exceptions are not inferred to be safe retries. No change to locking, authorization, receipts, or database transactions. Unknown service exceptions map to static 503; the outer API middleware sanitizes unexpected pre-response exceptions with 500. API responses retain no-store and nosniff. No arbitrary exception details or headers are emitted; framework 405 retains Allow and explicitly classified throttle/contention retains Retry-After. Transport/network failures or errors after streaming response start cannot be guaranteed an envelope. Sanitized operational logging, audit policy and observability remain Phase 7 work.
- No additional dependency, route, migration or package version change. Full OpenAPI error model declarations, examples and documentation are 4G. Existing clients must switch from `detail` to `error.code`/`error.message` before the v0.5.0 API pre-release.

### Acceptance gate for 4F

- [ ] Shared error shape and static codes, framework 404/405/validation handling, no-store/nosniff and non-API compatibility tested.
- [ ] Known contention, unknown failures, rate limiting, CSRF/origin, malformed inputs and no private data reflected; retry and method headers correct.
- [ ] Actual database verifies ownership privacy, stale revision, request conflict, exact replay and no additional draw; no automatic retries or weakened security.
- [ ] Run locked Ruff (after format), format check, strict mypy, Alembic current/check and full warnings-as-errors tests; commit/push.
- [ ] Repeat portable integration tests in live PostgreSQL CI before release; complete OpenAPI in 4G.

### Preparation evidence

Python 3.13.5, reconstructed source: all 14 new tests passed (13 HTTP contract tests using injected services, one real migrated-database HTTP test). Final stable-source deterministic regression: 581 passed in 79.45 seconds with warnings as errors; branch-enabled overall coverage 99% (2167 statements, 19 missed; 378 branches, 16 partial). Expected full locked suite: 583. Disposable SQLite upgrade/current/check succeeded at revision 0002 without schema drift. The two existing Hypothesis modules were excluded because Hypothesis is unavailable. Ruff, strict mypy, exact locked dependencies and live PostgreSQL are unverified for 4F. The six replaced files' original Git blob SHA-256 hashes were matched against the remote 4E commit; the remainder of the source was reconstructed from earlier packages. Deliver full replacement files rather than a formatting-sensitive patch, only for a clean working tree at the specified baseline. Run all locked checks on the actual branch before committing.

## Increment 4G: OpenAPI documentation

Baseline: remote Phase 4F commit `67e8ba5e0630b1d35807f63f4d19063a9c6f67852079ec2df2c67b3a1d56e29e`. User reports completing 4F; no new local verification transcript supplied.

- Enrich the framework-generated OpenAPI document at application composition time. Cover all 18 existing versioned operations (5 authentication, 13 gameplay/preferences); preserve existing operation IDs, runtime routing, response status codes, and successful response schemas. The health endpoint is unchanged. Cache metadata per app, with independent examples and the cookie name for that app's configuration. No new routes or dependency changes.
- Declare browser-managed session-cookie security for private operations and password change, with a required CSRF header for every unsafe operation. CSRF, login and logout need no live session, but login/logout still require a valid proof. Explain the exact origin, local-only configuration, cookie handling and proof refresh. Swagger Authorize cannot set an HttpOnly cookie; use the real same-origin login flow. The documentation does not change or weaken guards.
- Provide synthetic request/response examples, canonical UUID path guidance, exact success codes including empty 204, and explicit authentication response shapes. Use a small five-call demonstration for examples, not a real database or credentials. No examples include session tokens or future draw order. Copy live IDs/revisions before executing requests.
- Document status-specific `ErrorResponse` schemas and example bodies using the actual error definitions, including distinct 409 conflict and 503 contention/service-failure codes. Remove misleading generated API 422 declarations because runtime validation maps to 400. Explain framework 404/405, conditional Retry-After, known rollback versus ambiguous failures, exact draw/reset replay and reconciliation. Network and post-response failures remain outside the guaranteed envelope.
- Add [API guide](API.md) with endpoint inventory, disposable database setup, browser smoke steps, input limits and recovery semantics. Tests exercise operation coverage, security metadata, schema references, request/response example validation, runtime error parity and per-app document independence. Production docs hosting/access policy, real browser acceptance, logging, pagination, distributed throttling and performance work remain outstanding.

### Acceptance gate for 4G

- [ ] OpenAPI describes all 18 versioned operations and actual security/response contracts; examples match existing schemas.
- [ ] Error examples match runtime; no false 422 declarations or success body for 204; all local schema references resolve.
- [ ] Run locked Ruff, format check, strict mypy, Alembic current/check and full warnings-as-errors tests; commit/push.
- [ ] Complete disposable browser smoke procedure and live PostgreSQL CI before final 4H release acceptance.

### Preparation evidence

Python 3.13.5, reconstructed Phase 4F source: 23 new documentation tests and 19 existing gameplay/error tests passed (42 in 4.96 seconds). Full deterministic regression: 604 passed in 78.18 seconds with warnings treated as errors; overall branch-enabled coverage 99% (2268 statements, 19 missed; 418 branches, 17 partial); new documentation module 99%. Expected full locked suite: 606 tests. Disposable SQLite migration upgrade/current/check succeeded at revision 0002 with no schema drift. Two existing Hypothesis modules were excluded because Hypothesis is unavailable in preparation. Ruff, strict mypy, exact locked dependencies, live PostgreSQL and real browser smoke testing remain unverified for 4G. The three replaced files' original Git blob SHA-256 hashes matched the remote Phase 4F commit. All other source was reconstructed from earlier packages; no fresh Git checkout or remote edits. Run all locked checks on the actual branch before committing.

## Increment 4H: final API release acceptance

Baseline: remote Phase 4G commit `0948bd357f90e6d33de7f9b02e09dc8aa65c8e8b1cb92b135b20d675d066638e`. User reports completing 4G; final local verification transcript was not supplied. The recorded v0.4.0 cross-engine CI evidence is a baseline, not evidence that this release passes on PostgreSQL.

### Review and changes

- FR-01–FR-06: shared classic definition, private game definitions, version-pinned sessions, history, matrix, atomic reset/deletion, exhaustion and exact resumption are implemented through the authenticated API. Explicit host-side seeding is required for shared classic. Confirmation UI remains Phase 5.
- FR-07/FR-08 and NFR-03/NFR-07: use the existing opaque server-side login session, shared origin/CSRF boundary and transactional token-derived authorization. Do not expose private owner IDs, hashes, raw login tokens, snapshots or future deck order. Foreign and nonexistent resources have identical 404 responses; revoked login sessions cannot read or mutate games. Production TLS, logs/audit, rate limits and abuse controls remain Phase 7–8.
- FR-09/FR-10/FR-12: definition creation and append-only revisions, preference replacement, strict JSON schemas, bounded streaming request decoding, machine-readable errors and all 18 versioned operations documented. Import/export/copy/builder parity is Phase 6, not a 4H claim. UI/browser workflows are Phase 5. The API still has unpaginated list operations; no production scale or latency claim.
- NFR-01: test independent application lifespans with real database connections and cookie-authenticated HTTP clients. Restart preserves login (if unexpired), exact deck, drawn history and receipts, while old CSRF proof fails. HTTPS and explicitly enabled HTTP loopback variants both pass in TestClient. Concurrent duplicate request IDs return the same committed result; concurrent distinct IDs at the same revision commit one draw and one receipt, with the other request receiving revision conflict. Test full exhaustion and replay of an exhausted draw without advancing revision. These are portable SQLite/PostgreSQL integration tests, not load benchmarks.
- Verify password-change revocation across separate HTTP clients, unaffected other account, reauthentication using the new password and preserved gameplay. Earlier acceptance tests retain malformed input, cross-owner operations, reset, selected deletion, sanitized errors and documentation parity coverage. Do not weaken or remove prior tests.
- Bump package version and FastAPI OpenAPI info version to 0.5.0; test that they agree with `pyproject.toml`. The endpoint namespace remains `/api/v1`. Update README, API guide and candidate changelog; retain release-candidate wording until acceptance. No new endpoints, gameplay behavior changes, dependencies or schema migration; revision remains 0002. Refresh `uv.lock` locally for the package metadata change and inspect the diff. Do not upgrade unrelated dependencies.
- Development pre-release only. Known limitations include process-local CSRF signing key/throttling, explicit origin/proxy requirements, lack of pagination and operational monitoring, signed-64-bit integer handling in the future JavaScript client, and unverified real browser smoke behavior. The earlier intermittent CLI password issue remains unresolved. No production readiness or full v1 parity claim.

### Release exit gate

- [ ] Run `uv lock` and `uv lock --check`, inspect lock diff, sync locked dev dependencies; verify package/OpenAPI version 0.5.0.
- [ ] Run Ruff lint after formatting, format check, strict mypy, Alembic current/check, and full warnings-as-errors pytest suite; record actual results.
- [ ] Run the disposable local browser/terminal workflow in API.md, including real cookie login, fresh CSRF proof, game creation/draw/replay, saved game recovery, conflict and logout. Use only disposable credentials and database; record actual outcome or outstanding issue.
- [ ] Commit and push Phase 4H. Open PR from feature/phase-4-application-api to main. Require all three jobs: Ubuntu SQLite, Windows SQLite and live PostgreSQL 17 integration. Record verified counts and links in acceptance documentation, and finalize release changelog before merge.
- [ ] Squash and merge only after successful PR CI and acceptance review. Verify merged main CI, then publish v0.5.0 pre-release targeting the accepted main commit. No tag or release before this gate. Phase 5 begins after acceptance.

### Preparation evidence

Python 3.13.5, FastAPI 0.128.2, Pydantic 2.13.5, SQLAlchemy 2.0.50 and HTTPX 0.28.1: seven new tests (six portable database HTTP integration and one version consistency unit test) passed in 6.35 seconds, warnings as errors. Full deterministic reconstructed regression: 611 passed in 84.55 seconds with warnings as errors; overall branch-enabled coverage 99% (2268 statements, 19 missed; 418 branches, 17 partial). Expected full locked suite: 613 tests, including two existing Hypothesis tests excluded in preparation because Hypothesis is unavailable. Disposable SQLite migration upgrade/current/check succeeded at revision 0002 without drift. Ruff, strict mypy, exact locked dependencies (including HTTPX2), real browser smoke testing and live PostgreSQL are not verified here. The six replaced-file baselines (main.py, pyproject.toml, README.md, CHANGELOG.md, docs/API.md, docs/PHASE_4.md) match the exact remote 4G Git blob SHA-256 hashes; remaining source is reconstructed from prior packages, not a fresh checkout. Deliver complete replacement files for the specified clean baseline. The existing lockfile is intentionally not replaced: regenerate it using uv on the actual checkout for the version change. No remote repository edits or release actions performed.

## Release evidence recorded at Phase 5A

Published [v0.5.0 pre-release](https://github.com/jeffhb60/bingo-studio/releases/tag/v0.5.0) at 2026-12-07 00:00:53 UTC (December 6 Eastern). Merged main commit `1b7a948d49ac0d948a49f5134cdb614b2c2434059bb52fa586e02de153a85a03`.

- [Corrected PR CI](https://github.com/jeffhb60/bingo-studio/actions/runs/47719047249): Ubuntu SQLite 613 passed in 75.54 s; Windows SQLite 613 passed in 119.76 s; PostgreSQL 17 integration 261 passed in 78.43 s.
- [Merged main CI](https://github.com/jeffhb60/bingo-studio/actions/runs/47719464274): Ubuntu SQLite 613 passed in 61.57 s; Windows SQLite 613 passed in 98.00 s; PostgreSQL 17 integration 261 passed in 76.10 s. Both SQLite jobs in both runs reported 99% branch-enabled measured coverage (2275 statements, 19 missed; 418 branches, 17 partial). Ruff lint and format check passed; strict mypy passed for 48 source files.
- The earlier failed CI run had one E501 violation in OpenAPI documentation, corrected before PR acceptance. The published release is confirmed. No independent final local transcript or disposable authenticated real-browser smoke result was supplied. Do not infer those checks from TestClient or mark them complete. No production readiness claim.
