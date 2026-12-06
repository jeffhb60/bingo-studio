# ADR 0002: Portable relational persistence and private round snapshots

Status: proposed for Phase 2 acceptance.

## Context

Phase 1 produces immutable definitions and rounds. Storage must retain exact deck order, preserve game versions, enforce ownership boundaries, and support atomic mutations on SQLite and PostgreSQL.

## Decision

- Synchronous SQLAlchemy 2.0 typed ORM, Alembic revisions, psycopg 3 for PostgreSQL. Use one schema with portable UUID, integer, string and JSON types. Store timestamps as UTC Unix epoch microseconds in `BIGINT`; avoid differing SQLite/PostgreSQL timezone conversion behavior. Generate IDs/timestamps in later repositories/services.
- Separate users, user preferences, game definitions, immutable game versions, sessions, rounds and command receipts. Authentication sessions and audit-event tables are deferred to their owning phases (3 and 7).
- Each session pins a game version; a referenced version cannot be deleted. A round stores the canonical private v1 snapshot, not redundant history/counts. Repositories must validate snapshot definition equality to the pinned game version. Version immutability is a repository invariant, not a DB trigger.
- Active round is the greatest round_number in a session. Creation and reset must atomically create the first or next round, respectively. Retain prior rounds until session deletion. No circular session/round foreign keys. The session revision is monotonic across resets and draws; it is not the cursor.
- Deleting a session removes its rounds and receipts. Draw/reset receipts replay committed outcomes while the session exists. IDs are never reused; a repeated delete can be handled as absent/idempotent at the application boundary, with exact API semantics decided later. Retention and clear-all behavior reviewed in 2G.
- Receipt key is `(session_id, actor_id, request_id)` with a composite foreign key ensuring actor equals session owner. Command, expected revision, canonical request digest and safe outcome are stored atomically with mutation in 2G. Do not store a complete snapshot as a receipt outcome.
- Enable SQLite foreign keys on every connection, use Python 3.13 nonlegacy transaction mode, hide SQL bind parameters and disable SQL echo. No implicit migration at import or HTTP startup; schema migrations are explicit deployment actions.
- No SQLAlchemy imports in domain. No ORM objects are returned directly to clients. Authentication is not implemented here: repository predicates and authorized service calls remain necessary. A database constraint is not an authorization policy.

## Consequences

Initial migration contains frozen explicit DDL and does not import ORM metadata to create tables. Check ORM drift against a migrated database. Test both real engines before accepting Phase 2. Offline PostgreSQL DDL compilation is only an early portability check. SQLite cannot enforce all VARCHAR lengths or domain JSON invariants: validate inputs and canonical content in later repositories. Never downgrade a populated database without a reviewed recovery plan and backup; the initial downgrade drops all seven tables.
