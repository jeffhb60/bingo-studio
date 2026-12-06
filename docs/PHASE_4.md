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
