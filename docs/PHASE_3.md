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

## Remaining increments

- 3C: credential authentication and login/logout application contract; generic failures and missing-account dummy verification. HTTP session issuance may be completed with 3D.
- 3D: revocable opaque login sessions, token digest, expiration, database migration and transaction-safe issuance.
- 3E: host-side administrative CLI, secure password entry and invite-only provisioning.
- 3F: password change/reset, account disabling, safe credential updates and atomic session revocation.
- 3G: authenticated owner enforcement and cross-user isolation tests.
- 3H: CSRF, cookies, rate limiting, input/resource bounds and security failure handling.
- 3I: final cross-engine tests, review, version bump and release acceptance.
