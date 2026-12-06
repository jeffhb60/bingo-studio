# Security baseline

The Phase 3 release candidate provides development-only HTTP authentication, persistent sessions, transactional owner checks and bounded password work. Do not deploy publicly until the remaining acceptance, security and deployment phases pass. See [Phase 3](PHASE_3.md) for actual settings, verification evidence and limitations.

Implemented baseline: Argon2id with reviewed parameters and rehash on login, opaque random server-side revocable sessions stored by token digest, HttpOnly/Secure/SameSite cookies (explicit loopback HTTP exception), session expiry and invalidation after password changes, generic login failures and process-local rate limiting. Validate CSRF for cookie-authenticated unsafe requests; no mutation on GET. Trust proxy headers only from configured proxies.

Every private operation must derive ownership from authenticated identity and scope persistence queries. Never expose shuffled future calls. Bound uploads and request sizes, validate JSON and text, escape templates, parameterize database queries, avoid sensitive logs, and audit meaningful administrative changes. Do not add public signup or wagering.

Use HTTPS, least privilege database credentials, secret injection, dependency review and security tests before production. Record threats, mitigations, exceptions and verification evidence in Phase 7.

The development CSRF signing key and limiter are per process; deploy only a single local worker for now. Before production, review proxy trust, distributed rate limits, request/header/time bounds, TLS/HSTS, resource and log policies, and disable or self-host the API documentation. No third-party scripts should receive production credentials.

## Phase 3I acceptance review

The development authentication boundary denies ambiguous duplicate Host, Origin and CSRF proof headers. Trusted CLI input errors identify username or password policy rejection without echoing submitted values; unexpected configuration/storage failures remain sanitized. These are narrow hardening changes, not a root-cause fix for the intermittent Windows password issue.

Before public deployment, Phase 7–8 must review compromised-password screening, Unicode policy, dependency vulnerabilities, password/resource timing and memory budgets, proxy trust, distributed rate limits, persistent/shared CSRF key strategy, secret-safe observability, expiry cleanup, HTTPS/HSTS, request/header/time bounds, and browser content security. Development Swagger uses externally hosted assets; do not enter production credentials there. Confirm secure cookie behavior in a real browser, configure the production origin, and disable or self-host documentation. Do not treat high test coverage or a successful development release as a production security certification.
