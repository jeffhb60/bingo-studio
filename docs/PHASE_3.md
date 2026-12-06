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

## Remaining increments

- 3F: password change/reset, account disabling, safe credential updates and atomic session revocation.
- 3G: authenticated owner enforcement and cross-user isolation tests.
- 3H: CSRF, cookies, rate limiting, input/resource bounds and security failure handling.
- 3I: final cross-engine tests, review, version bump and release acceptance.
