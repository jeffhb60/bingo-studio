# Architecture

## Style

Modular monolith, one deployable Python package. FastAPI routes and CLI call application services. Services depend on pure domain models and repository/transaction interfaces. Infrastructure implements these interfaces. Composition root wires concrete adapters; domain imports neither infrastructure nor web. Browser and API use the same services.

## Initial structure

- `domain/`: game definitions, call identity, deck, round and invariants.
- `application/`: commands, queries, ownership policy, service ports and unit of work.
- `infrastructure/`: SQLAlchemy repositories, migrations, auth adapters.
- `web/`: FastAPI routes, Pydantic transport models, Jinja templates, CSS and limited JavaScript.
- `cli/`: host-side account administration.
- `main.py`: application factory and composition root.

Phase 0 contains only the package skeleton and a liveness endpoint. Add dependencies and concrete adapters in their own phases.

## Proposed data contracts (freeze detailed schema in Phases 1–2)

- `GameDefinition`: name, 5-letter word, free_center bool, ordered five columns; each has a matching letter and ordered normalized items. Legacy JSON import accepts strings and ints (not bool), trims, rejects blanks and case-insensitive duplicates per column.
- `Call`: column index (0–4) and normalized value; display letter derived from the definition. Identity is positional, not display text.
- `Round`: immutable definition version and shuffled deck, cursor 0..deck size. History is prefix of deck. Current/previous and matrix derived from same revision. Never expose future draws to clients.
- `GameSession`: owner, version reference, round identity, revision, state, timestamps. Reset atomically creates a fresh round and advances revision; exact reset/audit retention policy finalized in Phase 2.
- `DrawCommand`: authenticated actor, session ID, expected revision, request ID. Same actor/session/request ID and same payload replay original committed outcome; mismatched payload or stale revision returns conflict. Commands and idempotency record commit together.
- `User`: immutable ID, normalized unique username, Argon2id hash, enabled flag; authentication session independent from game session.
- `Preferences`: user ID, history limit, title/tagline, allowed accent.

Persistence: SQLite for local use, PostgreSQL for production, SQLAlchemy and Alembic. Proposed tables: users, login_sessions, game_definitions, game_versions, game_sessions, game_rounds, command_receipts, user_preferences, audit_events. Prefer portable SQL and transactions; enforce foreign keys on SQLite and test conditional writes on both engines. A DB migration must preserve data and be tested from the prior schema.

API: `/api/v1/` with JSON schemas, predictable errors (400/422 validation, 401 unauthenticated, 403 forbidden action, 404 absent/inaccessible resource, 409 stale/conflicting command). All private queries are scoped by server-authenticated user. Browser cookies require CSRF validation for unsafe requests. The health endpoint is liveness only, not readiness.

## Decisions

See [ADR-0001](adr/0001-modular-monolith.md). Deployment topology, detailed schema, API contract and auth policy will be finalized before implementation in the relevant phases.
