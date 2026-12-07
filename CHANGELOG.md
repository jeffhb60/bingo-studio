# Changelog

## Unreleased — planned 0.6.0

- Establish a dark-first, accessible design-token and component foundation with all five supported accents, a standalone responsive component specimen and contrast regression tests (5A). No live UI routes yet.

- Serve a public responsive HTML shell using reusable autoescaped Jinja templates and package-local CSS, with semantic landmarks, keyboard navigation and restrictive page headers (5B). Add the direct Jinja2 dependency and layout regression tests; private APIs are unchanged.

## 0.5.0 — 2026-12-06

- Define application-owned authenticated game library, session and preference ports, immutable result contracts and operation errors (4A).
- Retain existing transaction and authorization behavior; no gameplay HTTP routes or schema changes.

- Add authenticated game library use cases, strict definition validation and deterministic latest-version listing (4B).
- Add explicit host-only, sequentially idempotent classic Bingo initialization and cross-engine acceptance tests; preserve existing version-pinned sessions.

- Add authenticated session use cases with strict ID/revision validation, deterministic listing and explicit bulk-delete selection (4C).
- Add personal preference replacement validation and session/preference acceptance tests; preserve receipt semantics, safe projections and pinned definitions.

- Add strict Pydantic gameplay request schemas, bounded JSON decoding and explicit secret-free response projections (4D).
- Reject duplicate JSON keys, malformed identifiers, coercion, extra fields and duplicate bulk targets; preserve domain validation and historical receipt semantics. No gameplay HTTP routes yet.

- Wire 13 authenticated gameplay and preference operations under `/api/v1`; share the browser CSRF/origin guard and bounded streaming JSON reader (4E).
- Add portable HTTP acceptance tests covering version pinning, gameplay replay, isolation, deletion, preferences and sanitized failures.

- Standardize authentication and gameplay API failures with static machine-readable codes and safe messages (4F).
- Distinguish revision conflicts, request ID conflicts, confirmed contention and ambiguous service failures; preserve retry and method headers and privacy guarantees.

- Document all 18 versioned API operations with cookie security, CSRF instructions, validated examples, and typed error responses (4G).
- Add a disposable Swagger smoke guide and OpenAPI contract regression tests; leave runtime routes and security unchanged.

- Add portable HTTP release-gate tests for restart persistence, exact receipt replay, concurrent duplicate and competing draws, password-change revocation and exhausted rounds (4H).
- Align package and OpenAPI versions at 0.5.0; no new schema or dependencies. PR and merged-main CI passed all three jobs; see Phase 4 release evidence. Real browser smoke testing was not independently verified.

## 0.4.0 — 2026-12-06

- Establish server-derived authenticated identity and password hashing contracts (3A).
- Introduce Argon2id with explicit reviewed current and legacy profiles, random salts, strict PHC parsing and verified legacy rehash (3B).
- Require 15–128 characters for new passwords; preserve exact UTF-8 input and bound verification work.
- Strengthen credential repository validation; replace placeholder test hashes with genuine test-only hashes.
- Add real cryptographic and cross-engine credential integration tests; local 3A–3B suite passed 308 tests.
- Add committed credential login, generic denial, dummy verification and conditional legacy-hash upgrades (3C).
- Add digest-only opaque login sessions, absolute expiry, logout and cleanup; migration 0002 preserves existing account/game data (3D).
- Add migration, restart, stale-credential and rollback integration tests. HTTP transport, CSRF and ownership enforcement remain pending.

- Add host-only account provisioning and safe account listing CLI with interactive hidden password confirmation, transaction-owned writes and sanitized errors (3E).
- Add CLI and account provisioning integration tests.

- Add trusted password-reset, disable and enable CLI commands with atomic account-wide session revocation (3F).
- Add internal self-service password change requiring a live token and current credential, with transactional recheck and full revocation.
- Exercise credential/disable races, competing self-changes, rollback and cross-account revocation isolation. Public authentication transport remains deferred.

- Add token-derived ownership enforcement within the same transaction as private game, session and preference operations (3G).
- Share transaction-bound gameplay command logic; project safe session views without future draw order.
- Add cross-account, revoked-token and concurrent logout/disable authorization regression tests.
- Add versioned HTTP authentication endpoints, cookie security, exact-origin and session-bound signed CSRF validation (3H).
- Bound JSON authentication requests and per-process password attempts/concurrency; sanitize authentication failures and add HTTP integration tests.
- Require explicit loopback-only HTTP development mode; production transport, distributed rate limits and final cross-engine acceptance remain outstanding.

- Reject ambiguous duplicate Host and CSRF proof headers; preserve existing exact-origin policy (3I).
- Distinguish trusted CLI username/password policy errors from unexpected backend errors without revealing credentials. Preserve the password policy and note the unresolved intermittent entry observation.
- Add integrated CLI/HTTP/game authorization, restart/CSRF, special-character boundary, sanitized backend failure and duplicate-header acceptance tests.
- Prepare version 0.4.0; migration remains 0002. Final locked local and all three cross-engine CI checks are required before tagging.

## 0.3.0 — 2026-12-06

- Introduce SQLAlchemy persistence models, explicit engine/session factories, and SQLite foreign-key enforcement.
- Add initial Alembic revision 0001 for seven relational tables and portable constraints.
- Add SQLite migration and schema integration tests, plus offline PostgreSQL DDL verification.
- Record schema and transaction decisions in ADR-0002.
- Verify Phase 2A–2C locally: migration revision 0001, no schema drift, 165 tests passed without warnings, 99% overall coverage, Ruff and mypy passed.
- Add owner-scoped game definition/version repositories with trusted classic seeding and append-only versions (2D).
- Add version-pinned sessions, exact round restoration, forward-only revision-checked checkpoints, scoped list and delete operations (2E).
- Reuse canonical definition encoding between version rows and v1 round snapshots; snapshot format unchanged.
- Add real migrated SQLite integration tests for repository isolation, restart recovery, rollback and corrupt state rejection. Full concurrency and idempotency remain in 2G.
- Verify Phase 2D–2E locally: 183 tests passed without warnings, 99% overall coverage, Ruff and mypy passed; no schema drift.
- Add normalized account identities, trusted user storage, atomic default preferences and enabled flag updates (2F).
- Preserve legacy preference defaults, accents and validation; add owner-scoped preference reads and replacements.
- Add account/preference integration and validation tests; authentication and password hashing remain deferred to Phase 3. Locked 2F verification remains pending.
- Add transaction-owning draw/reset commands with owner-scoped locking, revision checks and versioned replay receipts.
- Preserve historical rounds on reset; add atomic revision-checked deletion of explicitly selected sessions.
- Translate known database contention into retryable conflicts; roll back command state and receipts together on failure.
- Add SQLite concurrency, replay, rollback, privacy and revision-limit integration tests (Phase 2G).

- Add live PostgreSQL acceptance job alongside Ubuntu and Windows SQLite checks; reuse migration, repository, rollback and concurrency tests against both engines.
- Isolate each PostgreSQL test in its own disposable schema; preserve SQLite-specific checks and test database-enforced receipt failures on both engines.
- Add backend-selection and SQLSTATE classification regression tests; require warning-free CI. Bump package metadata to 0.3.0; regenerate the lockfile and verify all acceptance gates before release.

- Final Windows local verification: 272 tests passed, 99% overall coverage, no test warnings and no schema drift. Corrective PR #4 and post-merge CI passed on both SQLite runners (272 tests each) and PostgreSQL 17 (124 integration tests). v0.3.0 published as a pre-release.

## 0.2.0 — 2026-12-05

- Add immutable game definitions, column models, and positional call identity (Phase 1A).
- Provide a built-in classic 75-number Bingo definition (Phase 1B).
- Validate and normalize custom legacy-compatible definitions (Phase 1C).
- Add unit tests for standard ranges, validation, normalization, and identity.
- Verify Phase 1A–1C locally: 46 tests passed and 99% overall coverage; lint, formatting and typing passed.
- Add immutable shuffled decks and exact call-pool validation (Phase 1D).
- Add immutable round transitions, reset and exhaustion behavior (Phase 1E).
- Derive chronological history, current and previous calls, lifecycle status and progress statistics (Phase 1F).
- Add deterministic lifecycle, validation and Hypothesis-generated custom-game tests.
- Verify Phase 1D–1F locally: 83 tests passed including Hypothesis, 99% overall coverage, locked checks passed.
- Add immutable call matrix with positional drawn/latest markers and no future order disclosure (Phase 1G).
- Add canonical versioned internal round snapshots and exact no-reshuffle restoration (Phase 1H).
- Add matrix and snapshot regression tests covering all cursors, custom games, invalid snapshots and future-order privacy.
- Verify Phase 1G–1H locally: 139 tests passed including Hypothesis, 99% overall coverage, locked checks passed.
- Add direct-constructor validation regression and cross-component engine acceptance tests (Phase 1I).
- Add generated snapshot restoration tests with mixed text/numeric calls, varying cursors and seeds.
- Replace deprecated development-only HTTPX TestClient dependency with HTTPX2; preserve existing integration tests.
- Bump package metadata to 0.2.0 and update the README, testing guidance and Phase 1 acceptance record.
- Local Windows evidence: 148 tests passed, 100% statement/branch coverage, and warnings-as-errors passed after HTTPX2 migration.
- PR CI and main CI succeeded; v0.2.0 pre-release published (December 5 local time, December 6 UTC).

## 0.1.0 — 2026-12-05

- Establish a Python 3.13 and uv project scaffold.
- Add minimal FastAPI application factory and liveness route.
- Establish tests, linting, type checking, CI, and engineering documentation.
- Verify locked installation, local quality checks, and Windows and Ubuntu CI; merge Phase 0.
- Upgrade checkout to v7.0.1 for SHA-256 repository compatibility.
