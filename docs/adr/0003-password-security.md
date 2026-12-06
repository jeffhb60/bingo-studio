# ADR 0003: Explicit password hashing and trusted identity boundary

Status: proposed for Phase 3 acceptance.

## Context

Phase 2 stores account records and credentials but does not authenticate users. The original application used Argon2id with 19 MiB memory, two iterations and one lane. The new application must not allow untrusted user IDs or malformed hashes to become authenticated identities.

## Decision

- `AuthenticatedIdentity` is an immutable application contract containing an account UUID and canonical username, not a token or evidence of authentication. Only the future authentication service constructs it after verifying credentials/session and checking account state. No owner identity from an untrusted request is accepted as authorization.
- New passwords require 15–128 Unicode code points (at most 512 UTF-8 bytes). No forced character mixtures or truncation. Exact UTF-8 bytes are preserved, including spaces and Unicode composition, for compatibility with the legacy implementation. Existing passwords may verify below the new minimum. This is not a claim of full NIST compliance; compromised-password screening, Unicode normalization policy review, and rate limits are outstanding before production.
- Use the high-level `argon2-cffi` API with Argon2id v19, 65,536 KiB memory, 3 iterations, 1 lane, a fresh 16-byte library-generated salt and a 32-byte digest. Preserve only the original 19,456 KiB / 2 / 1 profile as an accepted legacy profile. These explicit choices avoid silently inheriting library default changes. Review latency, resource limits and worker concurrency before production.
- Accept only the two reviewed PHC profiles with exact salt/digest lengths and canonical unpadded base64. Validate before invoking Argon2 to prevent attacker-controlled resource costs from corrupt or maliciously supplied hashes. A correctly formed string is not proof of a real password. Repository creation and credential reads share the structural guard. Existing Phase 2 placeholder hashes are replaced only in tests; real unsupported hashes fail closed and require a trusted reset. No legacy account bulk migration is planned.
- Verify using the library, not a handwritten comparison. An incorrect password or invalid candidate/hash fails closed. Backend failures raise a sanitized exception. Rehash a correct legacy password into the current profile with a fresh salt; return the replacement only to the trusted caller, never to HTTP clients or logs. The future service must recheck the account/old hash and commit the replacement safely; this increment does not write on verification.
- No password values in record repr, error strings, configuration, logs or test production data. Internal verification results and credentials containing hashes must never be serialized to public responses. Do not claim constant-time authentication across users yet; Phase 3C must address generic failure messages and dummy verification work for missing/disabled accounts. Rate limiting, session issuance, CSRF and password-change revocation follow in their scoped subphases.

## References

- OWASP Password Storage Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html (Argon2id minimum 19 MiB, 2 iterations, 1 lane).
- NIST SP 800-63B-4: https://pages.nist.gov/800-63-4/sp800-63b.html (15-character single-factor minimum; additional requirements apply).
- argon2-cffi API: https://argon2-cffi.readthedocs.io/en/stable/api.html

## Consequences

The new profile is intentionally more memory-intensive. The hash parser permits only two known profiles, so future parameter changes must explicitly add a migration/compatibility policy. Correct legacy credentials can be upgraded, even when below the new provisioning minimum; this does not make a weak password stronger. Hashing is isolated from the pure domain and HTTP layer. Full authentication, account lifecycle concurrency, and denial-of-service protections remain required before deployment.

## 3C–3D extension: session issuance

Use 32-byte random opaque tokens and SHA-256 digests in the database, 12-hour absolute expiry, per-request enabled-account checks, idempotent single-session deletion, and explicit expired-session cleanup. Verify credentials outside the write transaction; then conditionally update the verified account row before session insertion. The account-first write lock is a deliberate portable concurrency policy; password/disable operations must follow it in 3F and revoke all sessions atomically. The low-level flag-only account update does not yet provide that guarantee. Login remains a server-side contract until transport protections are implemented. Dummy verification mitigates but does not eliminate timing variation. No public endpoints or production-readiness claims.


## 3F extension: credential replacement and revocation

All supported account status and password replacement mutations take the same account-first write lock as session issuance. Explicit reset, enable or disable revokes every login session in the same transaction; repeated status commands also revoke. Self-change derives identity from a valid session, verifies the old credential outside the transaction, then conditionally locks the exact enabled account/credential and consumes the current still-unexpired session before replacing the hash and deleting all other sessions. Failed authentication leaves credentials and sessions unchanged; any failed write rolls back the entire change. No raw password or token is persisted. A cryptographic legacy-profile upgrade at login is not a password replacement. Prior successful authorization is not retroactively interrupted; define transactional authorization for private commands in 3G. Public exposure remains blocked on transport protections, resource limits and security acceptance.
