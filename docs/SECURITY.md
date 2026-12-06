# Security baseline

Phase 0 is localhost-only; there is no authentication, database or sensitive data. Do not deploy publicly.

Future phases: use Argon2id with reviewed parameters and rehash on login, opaque random server-side revocable sessions stored by token digest, HttpOnly/Secure/SameSite cookies, session expiry and invalidation after password changes, generic login failures and rate limiting. Validate CSRF for cookie-authenticated unsafe requests; no mutation on GET. Trust proxy headers only from configured proxies.

Every private operation must derive ownership from authenticated identity and scope persistence queries. Never expose shuffled future calls. Bound uploads and request sizes, validate JSON and text, escape templates, parameterize database queries, avoid sensitive logs, and audit meaningful administrative changes. Do not add public signup or wagering.

Use HTTPS, least privilege database credentials, secret injection, dependency review and security tests before production. Record threats, mitigations, exceptions and verification evidence in Phase 7.
