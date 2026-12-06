# Phase 3 — Authentication and user isolation

Target v0.4.0. Branch `feature/phase-3-authentication`.

References: FR-07, FR-08, NFR-03, NFR-07, `ARCHITECTURE.md`, `SECURITY.md`, [ADR-0003](adr/0003-password-security.md).

## Increment 3A–3B: identity and password security

- `application/auth_contracts.py`: immutable authenticated identity and verification result, password-hasher protocol and sanitized backend error. No database or HTTP imports. Identity validates UUID and canonical username shape; the future authenticated server-side service, not construction of this record, establishes trust.
- `domain/password_policy.py`: 15–128 code points for new passwords, valid UTF-8, exact input with no truncation or composition requirements. Bounded verification accepts previously issued shorter passwords. The 128-code-point limit also bounds UTF-8 to 512 bytes.
- `infrastructure/auth/passwords.py`: real Argon2id via `argon2-cffi`, current 64 MiB / 3 iterations / 1 lane, legacy 19 MiB / 2 / 1. Both use v19, 16-byte salt and 32-byte digest. Strict PHC structure and cost allowlist; malformed or unsupported hashes never reach the expensive verifier. Successful legacy verification yields a replacement hash without automatically writing it; failed verification does not rehash. Hashing/verification backend errors are sanitized. Rehash is only a cryptographic upgrade, not a password-policy upgrade.
- `UserRepository` validates encoded hashes on create and credential read using the same parser. Structural validity is not proof of password authenticity. Normal account records remain free of credential material. Existing database schema and migration 0001 are unchanged. Fake Phase 2 test hashes are replaced by a real test-only fixture; no data conversion or real account provisioning occurs.
- New runtime dependency: `argon2-cffi>=25.1,<26`. Regenerate the lock with `uv lock`, not `--upgrade`, and commit the lock. Package version stays 0.3.0 until Phase 3 acceptance.
- No login/logout, session table, public registration, password-change service, authorization, cookies or rate limiting yet. Do not deploy this increment. See ADR-0003 for remaining security considerations.

### Preparation evidence

Python 3.13.5, argon2-cffi 25.1.0: 36 new tests passed, including real salted hashes, incorrect passwords, Unicode/space preservation, legacy verification and rehash, parameter/encoding rejection before backend verification, sanitized backend errors, identity validation, and real credential storage on migrated SQLite. Combined reconstructed suite: 306 tests passed with warnings as errors, 99% overall coverage (922 statements, 5 missed, 200 branches, 5 partial); new identity, password policy and hashing modules and updated user repository each reached 100% measured coverage. Two existing Hypothesis modules were not executed because Hypothesis was unavailable. Expected full locked suite: 308 tests. Live PostgreSQL, exact uv lock, Ruff and mypy remain unverified for this increment. Prior Phase 2 CI evidence is not Phase 3 verification.

### Acceptance checklist

- [ ] Review identity trust boundary and explicit hash profiles in ADR-0003.
- [ ] New passwords validate length and exact UTF-8; incorrect/invalid inputs fail closed.
- [ ] Real Argon2id salts differ; legacy verification produces replacement only after successful verification.
- [ ] Unsupported hash formats/costs rejected before Argon2; repository rejects malformed stored credentials.
- [ ] Password/hash values excluded from ordinary record representations and error messages.
- [ ] Regenerate lock, run locked lint, formatting, mypy, Alembic check and full pytest with warnings as errors; commit and push.
- [ ] Live PostgreSQL integration and complete authentication/security tests before final Phase 3 acceptance.

## Increment 3A–3B local verification

User-reported Windows run: 308 tests passed in 32.67 seconds, 99% overall coverage; new authentication modules reached 100%. The remote commit `ce0e183` contains 3A–3B. Full Phase 3 CI remains pending.

## Increment 3C–3D: committed authentication and revocable login sessions

- `application/login_contracts.py` defines the server-only login interface and immutable `LoginGrant` (identity, expiry, secret token excluded from repr). Never serialize or log the grant; later transport delivers the token only as a secure cookie.
- `AuthenticationService` verifies bounded candidate input and normalized usernames; wrong passwords, invalid usernames, missing/disabled accounts and corrupt credential records return the same denial (`None`). Missing/disabled/corrupt accounts perform dummy Argon2 verification against a random per-service hash. This reduces obvious timing differences but is not a constant-time guarantee, especially with legacy profiles. Backend or database failures are not treated as valid authentication. Phase 3H must enforce resource limits and generic HTTP errors.
- Password verification occurs outside a database write transaction. Login then begins with a conditional UPDATE matching the verified user, exact old credential, canonical username and enabled flag. A changed account causes denial; a legacy replacement hash and the new session are committed together. The no-op UPDATE for current credentials deliberately obtains a write lock; Phase 3F must use the same account-first write order for password changes, disable and revocation. No automatic retry on ambiguous commit or database contention.
- Migration `0002` adds `login_sessions` (SHA-256 token digest primary key, user FK with cascade, creation/expiry UTC microseconds, expiry and user indexes). Tokens use 32 random bytes encoded as URL-safe strings; raw tokens are not persisted. Multiple independent sessions per user are allowed. Absolute lifetime is 12 hours, no sliding expiry. Resolve joins the session and enabled account on every call, checks expiry and canonical identity, and returns no token/hash. Logout deletes only the supplied session and is idempotent. Explicit host-side cleanup deletes expired rows. Re-enable could restore an unexpired session if the low-level enabled flag is toggled directly; 3F must atomically revoke all sessions on disable/password changes and prevent such resurrection. This increment does not expose HTTP endpoints or claim authorization for gameplay operations.
- Existing accounts and game data remain intact on upgrade; downgrade to 0001 removes only login sessions, forcing fresh login. Never downgrade a data-bearing database without a backup/review. No new dependencies, version change, public login routes, cookies, CSRF or rate limits. Use the existing migrated SQLite/PostgreSQL test harness.

### Preparation evidence

Python 3.13.5: 23 new integration tests passed on migrated SQLite, including real Argon2, missing/disabled/corrupt accounts, token digest storage, independent sessions, reconnect, exact expiry boundary, logout, pruning, legacy rehash, account mutation during verification, token collision rollback, schema constraints and migration downgrade/re-upgrade. Combined reconstructed deterministic suite: 329 passed with warnings as errors; 99% measured overall coverage (1034 statements, 6 missed; 222 branches, 6 partial); login adapter 98%. Expected full suite 331 tests. The two Hypothesis modules were excluded because Hypothesis is unavailable here; live PostgreSQL, Ruff, mypy and exact locked versions remain unverified for 3C–3D.

### Acceptance checklist

- [ ] Upgrade local database to 0002; Alembic metadata check passes.
- [ ] Valid login creates a committed digest-only session; invalid login cannot create one.
- [ ] Expiry, independent logout, reconnect, disabled-account resolution and legacy upgrade/rollback tested.
- [ ] Credential changes between verification and session issuance reject the stale attempt.
- [ ] Locked lint, format, mypy and full warnings-as-errors tests pass; commit/push.
- [ ] Live PostgreSQL and complete auth/security acceptance before v0.4.0.

## Increment 3E: host-side account administration

The remote branch contains the 3C–3D implementation at `e6b0793`; the user reported completion. No full 3C–3D local verification transcript was provided. Final locked regression and live PostgreSQL acceptance remain required.

- `application/account_admin.py` defines a trusted provisioning use case, safe `ManagedAccount` metadata and an account administration store port. Validate canonical username and new-password policy, then perform real Argon2id hashing outside the write transaction.
- `DatabaseAccountAdminStore` uses a new transaction for account creation, including default preferences, and returns only after commit. Listing uses a short-lived read session and returns only username, UUID and enabled status. Existing username conflicts are reported explicitly; concurrent uniqueness/lock failures are sanitized as storage failures. Reconcile ambiguous commit failures by listing accounts before retrying. There is no public registration endpoint.
- Run `uv run --locked python -m bingo_studio.cli.accounts create USERNAME` from a trusted interactive terminal. Password and confirmation are read using `getpass`, not arguments, environment variables, redirected stdin or visible prompts. Noninteractive input, echo fallback, mismatch, EOF and cancellation fail closed. Invalid command-line arguments are not echoed by the parser. Secrets passed incorrectly as shell arguments may still be recorded by the shell or OS; never pass them that way.
- Run `uv run --locked python -m bingo_studio.cli.accounts list` to display canonical username, enabled/disabled status and UUID, sorted by username. Account metadata is private administrative output; do not publish it. Host/database access is the administrator trust boundary, not an application role. The CLI uses the configured `BINGO_DATABASE_URL` (default local SQLite). Confirm the target before provisioning; migrate to head explicitly. It does not automatically migrate or create a schema. Database and password backend failures are reported without raw exception text.
- Only create and list are exposed. Password changes/resets, disabling/re-enabling and atomic account-wide session revocation follow in 3F. No HTTP routes, dependencies, migration or package version changes. Account creation is not a public invitation or email workflow; administrator communicates credentials securely outside the application. Compromised-password screening, resource limits, and production security review remain outstanding.

### Preparation evidence

Python 3.13.5: 19 new tests passed, including real password hashing and login for a newly provisioned account, canonical duplicate rejection, default preferences, rollback after flushed account and preference inserts, safe listing, CLI output, password confirmation, cancellation, noninteractive rejection, echo-fallback rejection and sanitized errors. Reconstructed deterministic suite: 348 passed in 17.55 seconds with warnings as errors; 99% coverage (1153 statements, 7 missed; 234 branches, 7 partial). Application admin and database adapter 100%; CLI 98% (module entry point not exercised by coverage). Expected full locked suite: 350. The two existing Hypothesis modules, exact locked environment, Ruff, mypy, actual interactive terminal echo behavior and live PostgreSQL were not verified here. Portable database tests are included in the existing PostgreSQL CI job.

### Acceptance checklist

- [ ] Create account with hidden password confirmation; verify successful login and default preferences.
- [ ] Reject invalid/duplicate input, cancelled or insecure password entry; do not expose credentials in output.
- [ ] Roll back account/default preferences on failed storage; safe list contains no credentials.
- [ ] Run locked lint, format, mypy, Alembic check and full warnings-as-errors tests; commit/push.
- [ ] Manually verify hidden prompt on supported terminal and live PostgreSQL CI before Phase 3 acceptance.

## Increment 3F: account lifecycle and atomic revocation

Remote 3E commit `1a20d9f` contains host-side account administration. User reported completion; exact locked 3C–3E local transcripts were not supplied. The reconstructed 3F regression includes these tests.

- Extend the host-only admin store and CLI with `reset-password USERNAME`, `disable USERNAME`, and `enable USERNAME`. Reset uses the same hidden confirmed interactive password prompt as create. New passwords meet the 15–128 code-point policy and are hashed outside the database write transaction. Missing accounts receive an explicit administrative error; no credentials are included in output. Reset preserves enabled/disabled state. No account deletion or public registration is introduced.
- `UserRepository.set_enabled` and `replace_password_hash` take the account write lock before deleting all login-session rows for that account, including expired rows. Every explicit status command, even repeated enable/disable, revokes sessions intentionally. The admin adapter obtains the account lock using the canonical username as its first database statement. Only the current reviewed Argon2id profile is accepted for new credential replacement. The row update and all session deletions are committed together; failure rolls back both. A legitimate legacy login rehash is still a conditional credential upgrade, not a password change, and does not revoke other sessions. Direct SQL administration bypasses these guarantees and is unsupported as an account lifecycle path.
- `AuthenticationService.change_password(token, current, replacement)` validates the new-password policy, resolves the account solely from a live token, verifies the current password outside the write transaction and hashes the replacement. A conditional no-op account UPDATE matches the verified credential, canonical identity and enabled state, acquiring the same account-first write lock as login. It then conditionally deletes the current token row only if it still belongs to that user and remains unexpired. This serializes against logout and checks expiry again after hashing. Only then does it replace the hash and revoke every remaining login session, all in the same transaction. Returns `True` only after commit, `False` for failed/stale authentication, and raises `ValueError` for invalid replacement policy. The user must log in again after success. Internal backend exceptions propagate; the future HTTP boundary must sanitize errors and enforce rate limits/CSRF. No caller-supplied actor UUID is accepted by this operation.
- Independent concurrent login/reset or login/disable operations serialize on the user row. A stale verified credential cannot issue a new session after a password reset; a session issued before reset is deleted by reset. Two competing self-changes from the same verified hash cannot both succeed. Revocation prevents previously issued tokens from returning on re-enable. A login using the still-valid password that overlaps a disable followed immediately by re-enable may succeed if the account is enabled at its conditional write; no permanent authentication epoch is introduced here. Operations already authorized before revocation are not forcibly interrupted; Phase 3G must define and test transactional identity/ownership boundaries for gameplay. A commit/network failure may be ambiguous; do not blindly retry administrative changes.
- No schema, dependency or version changes; migration remains 0002. No public HTTP login, password-change routes, roles, cookies, CSRF or rate limits are introduced. Compromised-password screening, load/resource review and full security acceptance remain outstanding.

### Preparation evidence

Python 3.13.5: 25 new integration tests against migrated SQLite files; 373 combined deterministic tests passed in 34.92 seconds with warnings as errors, 99% measured coverage (1243 statements, 9 missed; 258 branches, 9 partial). Account admin application and store 100%, CLI 98%, user repository 98%, login adapter 97%. Tests cover owner-scoped revocation, reset of a disabled account, no resurrection on re-enable, failed/current/expired token paths, rollback after actual DELETE, both login/reset orderings with independent threads, competing self-changes, and CLI commands. Two existing Hypothesis modules were excluded because Hypothesis is unavailable in preparation. Expected full locked suite: 375. Exact locked dependencies, Ruff, mypy, live PostgreSQL and actual interactive terminal prompt behavior remain unverified in this preparation environment. Shared integration tests are included in existing PostgreSQL CI.

### Acceptance checklist

- [ ] Self-change requires current password and live token, rechecks both after password work and commits only after full revocation.
- [ ] Trusted reset and status changes revoke only target-account sessions; reset preserves status and re-enable never restores old tokens.
- [ ] Concurrent login and credential change, competing self-changes, logout/expiry race and failed revocation tested.
- [ ] CLI accepts no password argument, prompts securely and reports missing accounts/storage failure without secrets.
- [ ] Run locked lint, formatting, mypy, Alembic check and full warnings-as-errors tests; commit/push.
- [ ] Run portable lifecycle tests against live PostgreSQL before Phase 3 acceptance.

## Manual acceptance observation — password entry

During 3F manual testing on Windows/PyCharm, the administrator reported an
intermittent generic invalid username/password/database configuration message
for an apparently valid, matching password. Disposable `#`-containing input
passed policy validation, Argon2id hashing, and exact interactive prompt checks;
other account creations succeeded. The original symptom later stopped without
an identified change. Root cause is unknown; do not claim it was a terminal
fault or a special-character restriction. No password or hash from the user was
collected. If it recurs, use the hidden-prompt stage diagnostic (character count,
validation/hash/encoded-hash pass/fail and exception type only); do not log or
request the password. Improve trusted CLI validation messages and add a specific
regression when reproducible. No policy relaxation or speculative fix in 3G.

## Increment 3G: authenticated ownership enforcement

Remote 3F commit `0b39b81` contains the lifecycle implementation. User reported
successful account creation after the intermittent issue above; full locked 3F
verification transcript was not supplied.

- See [ADR-0004](adr/0004-transactional-authorization.md) for the transactional trust boundary and lock ordering. `AuthenticatedGames` takes only a live token and resource-specific arguments, never a client-supplied owner ID. Missing, malformed, expired, revoked, disabled or inconsistent identity raises `AuthenticationRequired`.
- Derive the account from the token digest, acquire the account write lock and then lock/recheck the matching session and expiry. Execute the private operation in that same transaction. A logout or lifecycle operation that commits first denies access; if the authorized operation acquires both locks first, it may commit before revocation. Expiry is evaluated at authorization. The transaction returns only after commit; known contention is retryable after rollback.
- All current private game library/version, saved session/create/list/read/draw/reset/delete/clear-selected and preference read/replace operations use the boundary. Cross-owner and absent resources produce the same not-found response; bulk deletion rolls back all selected changes if any target is inaccessible. Shared classic is read-only and may be used to create a private session. No seed, credentials, administrative functions or arbitrary checkpoints exposed.
- Extract `GameCommandOperations` from `GameCommands`; both callers share existing revision checks and receipt handling. Trusted host APIs remain for internal migration/bootstrap/regression use only. Future HTTP routes must call the authenticated boundary, not accept owner IDs from transport. Safe immutable session projections expose only definition, metadata, history, current/previous, progress and definition-order matrix. No future order or raw snapshot in the projection.
- No schema, dependency or version changes; migration remains 0002. Locking even for reads and replay is deliberate and requires later load testing. HTTP routes, cookies, CSRF, rate limiting and final live PostgreSQL security acceptance remain pending.

### Preparation evidence

Python 3.13.5: 17 new integration tests against migrated SQLite files. The reconstructed deterministic suite passed 390 tests in 44.78 seconds with warnings as errors; overall coverage 99% (1337 statements, 9 missed; 264 branches, 9 partial). New ownership modules reached 100%; shared command implementation 99%. The tests exercised all private entry points with missing, malformed, unknown, expired and revoked tokens; cross-owner denial; shared read-only game; safe views; atomic mixed-owner bulk deletion; expiry after token lock; both concurrent logout/gameplay orderings and disable-first denial. A disposable migration check detected no schema drift. Expected full locked suite: 392. Two existing Hypothesis modules were excluded because Hypothesis is unavailable here. Exact locked dependencies, Ruff, mypy and live PostgreSQL remain unverified; the portable integration tests are included in the existing PostgreSQL CI job.

### Acceptance checklist

- [ ] Every private operation requires a live token; invalid or revoked identities fail closed.
- [ ] Cross-user library, version, session and preference isolation tested; shared classic cannot be changed.
- [ ] Draw/replay/reset/delete preserve revision and transaction semantics; mixed-owner bulk deletion rolls back.
- [ ] Concurrent logout/disable and gameplay tested; safe projections omit the shuffled deck.
- [ ] Locked lint, formatting, mypy, Alembic check and full warnings-as-errors tests pass; commit/push.
- [ ] Live PostgreSQL verification and HTTP security gates before Phase 3 release.

## Increment 3G local verification

Remote commit `506196b` contains 3G. The user reported passing tests and committing; no full local transcript was supplied. The full 3H regression includes the ownership tests.

## Increment 3H: HTTP authentication security

- `create_app()` now wires `AuthenticationService` in application lifespan and disposes the engine on shutdown; no migrations or connections at import time. `/health` remains liveness-only. Authentication routes under `/api/v1/auth`: `GET /csrf`, `POST /login`, `GET /me`, `POST /logout`, and `POST /password`. Only identity metadata or status is returned, never the login grant or password/hash. Existing account administration remains host-only. Gameplay HTTP routes are not added until Phase 4.
- Auth requests must target the configured exact scheme and Host (`BINGO_AUTH_ORIGIN`, default `https://127.0.0.1:8000`). Every unsafe auth request also requires the exact Origin header and signed `X-CSRF-Token`. `GET /csrf` issues a random HttpOnly nonce cookie and returns an HMAC token bound to the nonce and current login cookie (or anonymous state). The browser must obtain a new token after login/logout/password change; previous tokens cannot authorize the new session. Do not expose CSRF responses through CORS or place secrets in URLs. This GET may issue a nonce but does not change account or gameplay state. No cross-origin support. The ephemeral per-process signing key invalidates CSRF proofs across application restarts; refresh the proof, not the login session.
- Login cookie `__Host-bingo_session` is Secure, HttpOnly, SameSite=Strict, Path=/, no Domain, Max-Age=43200; server expiry remains authoritative. The CSRF cookie uses corresponding attributes. Login creates a fresh random session, not a client-chosen token. Independent prior sessions remain valid until expiry/revocation. Logout deletes the supplied session; password change invokes the existing atomic revocation service. Cookies are cleared only after successful service completion. A failed or ambiguous backend operation returns generic 503, not success; no raw exception text or secrets in responses. No-store and nosniff headers on auth responses. Application-level request logging/diagnostics must not log credentials, cookies, CSRF headers or request bodies.
- HTTPS is the default; only explicit `BINGO_AUTH_ALLOW_INSECURE_LOOPBACK=1` with an HTTP loopback origin permits separately named insecure development cookies. Bind Uvicorn to loopback, use `--no-proxy-headers`, and use only disposable local accounts while testing. Do not run this configuration on a network interface. Do not trust caller-supplied forwarding headers. Production proxy configuration, HTTPS, HSTS, local/self-hosted or disabled API docs, and external request/header/time limits remain Phase 7–8 responsibilities.
- Auth mutations accept only uncompressed application/json, 4096 bytes maximum (both declared and streamed length checked), exact field sets and string values, duplicate JSON keys rejected, UTF-8 input, bounded username/password lengths. Invalid inputs and policy violations return generic 400; wrong media/encoding 415; oversized body 413; invalid credentials/session 401; origin/CSRF 403. No validation echo or user-supplied owner IDs. Login and password change rate limits run before password work: global 60 admitted requests per process per fixed 60-second window, 10 per peer IP, 5 per canonical login username (invalid usernames share one bucket) or password-change token digest. Attempts count even when valid; no permanent lockout. Two concurrent password operations maximum, nonblocking rejection; 429 includes Retry-After. Map size is bounded by global admissions. Limits use monotonic time, not client-supplied timestamps. They are intentionally simple, process-local, reset on restart, and allow bursts at window boundaries. The auth service also rejects malformed inputs directly. A distributed limiter, network-level protection, trusted proxy/IP configuration, abuse monitoring, and resource/load measurements are required before production; this limiter does not prevent all denial of service. Phase 4 must reuse the same cookie/origin/CSRF boundary for unsafe gameplay routes and continue using `AuthenticatedGames` for transactional ownership checks.
- No new dependency, schema or package version changes. Migration remains 0002. No public signup, password-in-URL, API bearer token, automatic session renewal, or deployment readiness claim. The earlier intermittent CLI password issue remains noted; successful special-character login and password change are exercised by the new tests, but the original cause is unresolved.

### Local browser smoke test

Use a disposable local development account only. In PowerShell, from the repo root:

```powershell
$env:BINGO_AUTH_ORIGIN = "http://127.0.0.1:8000"
$env:BINGO_AUTH_ALLOW_INSECURE_LOOPBACK = "1"
uv run --locked alembic upgrade head
uv run --locked uvicorn bingo_studio.main:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open `http://127.0.0.1:8000/docs` (not localhost unless the configured origin is changed). Execute `GET /api/v1/auth/csrf`; copy the returned `csrf_token` into the `X-CSRF-Token` header field for `POST /api/v1/auth/login`, with JSON username and password. The browser handles cookies. Execute `GET /api/v1/auth/me`; after login, obtain a fresh CSRF token before executing `POST /api/v1/auth/logout` with `{}`. A same-origin browser supplies Origin automatically; if not, use a same-origin client that sends the header. The interactive docs are development tools, not a production login UI; do not expose them or enter real credentials. Stop the server and remove the two temporary environment variables after testing. Passwords must never be included in shell arguments, logs or screenshots.

### Preparation evidence

Python 3.13.5: 34 new tests passed using the actual application, migrated SQLite and real Argon2id (HTTP TestClient plus deterministic unit tests for the limiter and CSRF). The reconstructed deterministic suite passed 424 tests in 58.02 seconds with warnings treated as errors, 99% overall measured coverage (1590 statements, 13 missed; 320 branches, 11 partial). HTTP routes 97%, security policy and composition root 100%. A disposable database upgrade to head and Alembic metadata check passed without schema drift. Expected locked suite: 426 tests. Two existing Hypothesis modules were excluded because Hypothesis was unavailable. Exact locked dependency versions (including HTTPX2), Ruff, mypy, actual browser smoke testing and live PostgreSQL remain unverified for 3H. The portable HTTP integration tests are included in the existing PostgreSQL CI job. The previous 3G local pass is user-reported; no transcript was supplied. The coverage result is not evidence of comprehensive security or production readiness.

### Acceptance checklist

- [ ] Real HTTP login, identity, password change, logout, session expiry and cookie properties reviewed; no secret JSON responses.
- [ ] Missing, mismatched and stale CSRF/Origin checks reject unsafe requests; old token fails after rotation.
- [ ] Rate limits, concurrent password work limit, strict JSON/body bound and sanitized failures tested.
- [ ] Loopback-only insecure development mode explicitly enabled; verify Swagger local smoke test and clear temporary configuration.
- [ ] Locked lint, formatting, mypy, Alembic check, full warnings-as-errors suite, commit and push.
- [ ] Live PostgreSQL, security review and final Phase 3 acceptance before v0.4.0.

## Increment 3I: final development security acceptance

Remote 3H commit `6aa50ca` contains the HTTP authentication implementation. Final 3H local test output was not supplied; the full 3I regression gate covers it.

### Review and changes

- Review FR-07/FR-08, NFR-03/NFR-07, ADR-0003/0004 and the current authentication implementation. Identity is derived from opaque tokens; private storage is reachable through the transactional owner boundary, not a public owner parameter. Cookie-authenticated mutations require exact configured origin and signed CSRF proof. No public signup or gameplay HTTP routes are introduced in this increment.
- Reject duplicate Host and X-CSRF-Token header fields, including identical repeated proofs, rather than choosing an arbitrary value. Existing duplicate Origin denial remains in force.
- Trusted administrative CLI now reports invalid username or password policy separately, without echoing user input. Unexpected ValueError/backend failures remain sanitized. No password-policy change and no claimed root-cause fix for the earlier intermittent password observation. Add exact 15/128-code-point test inputs with special characters, leading spaces and Unicode across CLI provisioning and HTTP login.
- Exercise complete host provisioning → HTTP login → authenticated gameplay/receipt replay → cross-account denial → disable/enable revocation → reauthentication and preserved gameplay → logout. Verify persisted login survives application recreation while old CSRF proof fails; failed logout/password backend responses preserve cookies and return generic 503. These are real database and TestClient tests, not browser end-to-end tests.
- Package version 0.4.0 candidate; regenerate and commit uv.lock. No dependency additions, schema changes, or migration beyond 0002. Retain all existing Windows, Ubuntu and live PostgreSQL CI jobs, without skipping earlier tests.

### Development release review

| Area | Evidence and remaining gate |
| --- | --- |
| FR-07 accounts | Trusted create/list/reset/enable/disable, HTTP login/logout/password change and atomic revocation tested; no public signup. |
| FR-08 isolation | Transactional token-derived identity, shared read-only classic, cross-owner game/session/receipt and preference tests. |
| NFR-03 auth security | Explicit Argon2id profiles, digest-only tokens, expiry, CSRF, origin checks, Secure cookies, and bounded per-process password work; real production HTTPS and distributed enforcement still pending. |
| NFR-07 privacy | Safe account and session projections, no raw token/hash in JSON, sanitized errors; operational logging and audit review deferred. |
| Database | Migration 0002 and schema consistency; repeat all portable integration tests on live PostgreSQL 17. |

The v0.4.0 pre-release is for local development only. No production readiness or standards compliance claim. Phase 7–8 still require dependency/security review, password screening, distributed rate limiting/shared CSRF secret configuration, proxy/TLS and resource controls, logging/audit, load testing, backup and deployment checks. A real browser smoke test remains a separate gate. See SECURITY.md for the limitations.

### Preparation evidence

Python 3.13.5: 18 new tests, including seven portable integration tests and eleven CLI validation cases, passed. The reconstructed deterministic suite passed 442 tests in 68.34 seconds with warnings as errors, 99% measured overall coverage (1604 statements, 13 missed; 320 branches, 11 partial). Disposable SQLite migration reports 0002 (head) and no schema drift. Two existing Hypothesis modules were excluded because Hypothesis is unavailable in preparation. Expected full locked suite: 444 tests. Exact locked dependencies (including HTTPX2), Ruff, mypy, actual interactive browser and terminal behavior, and live PostgreSQL have not been verified in this environment. All portable integration tests are included in existing PostgreSQL CI. Prior release PostgreSQL evidence does not establish Phase 3 acceptance.

### Exit gate

- [ ] Run locked lint (including after formatting), formatting, mypy, Alembic current/check and full warnings-as-errors test suite; record actual results.
- [ ] Verify local hidden prompt and disposable browser login/me/logout smoke test, without real credentials.
- [ ] Review unresolved intermittent password observation; do not claim a fix without reproduction.
- [ ] PR CI passes all three jobs: Ubuntu SQLite, Windows SQLite, PostgreSQL 17 live integration. Record links and test counts.
- [ ] Finalize acceptance evidence/changelog, merge and verify main CI; publish v0.4.0 pre-release only after successful acceptance.

Phase 4 starts after this gate; it adds typed gameplay/application service and API contracts using the existing authenticated boundary.

