# ADR-0004 — Transactional authorization for private operations

Status: accepted for Phase 3G development; live PostgreSQL and final security acceptance pending.

## Context

The Phase 2 repositories accept trusted actor UUIDs. Phase 3 adds opaque login
sessions and account-wide revocation. Resolving a token in one transaction and
then calling a gameplay command in another would leave a revocation race.

## Decision

`AuthenticatedGames` is the only intended private game/session/preferences entry
point for future untrusted transport. It takes a raw login token, not a supplied
owner UUID or client-constructed identity. A transaction first locks an enabled
account selected via the token digest, then locks and rechecks the matching
login session and its expiry, then invokes the owner-scoped repositories. The
clock is sampled after the token lock. Return a generic authentication denial
for invalid, missing, expired, revoked or inconsistent identities. Owner-scoped
resource queries return the same not-found error for foreign and absent IDs.

Use portable no-op UPDATE/RETURNING statements to acquire write locks before
reads, under SQLite and PostgreSQL READ COMMITTED. Order: account, login session,
then resource rows (multiple session IDs in sorted order). Logout only locks the
login-session row; account lifecycle operations lock account before session rows.
A revocation which commits first prevents authorization; an operation which
acquires the authorization locks first may finish before revocation commits.
Expiry is checked at authorization, not continuously during the operation.

Extract transaction-bound `GameCommandOperations` so the authenticated facade
and the trusted Phase 2 host wrapper share the same receipt and revision logic.
Never call the standalone transaction-owning wrapper after resolving identity
in another transaction. Only the encompassing transaction commits. Safe session
projections include definition-order matrix, drawn history, current/previous,
status and counters, not snapshots, shuffled decks or credentials. Shared classic
is readable and usable by any authenticated account, but cannot be edited via
this boundary. Trusted bootstrap and admin methods remain host-only.

## Consequences

Even reads and receipt replay acquire write locks. This is a conservative
correctness-first design, not a latency or throughput claim. PostgreSQL requests
for the same account serialize; SQLite serializes writers globally. Measure
contention and consider a carefully reviewed alternative in Phase 7. Do not add
unbounded or slow work inside these transactions. Known contention is surfaced
for retry after rollback; no automatic retry of ambiguous failures. Future HTTP
adapters must enforce input limits, CSRF, cookie policy and rate limiting; no
public routes are added in 3G. No new dependency or database migration.
