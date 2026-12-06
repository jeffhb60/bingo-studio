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
