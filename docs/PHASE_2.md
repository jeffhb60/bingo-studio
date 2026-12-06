# Phase 2 — Database persistence

Target: v0.3.0. Development branch: `feature/phase-2-persistence`.

References: FR-04, FR-05, FR-08, FR-09, FR-10, NFR-01, NFR-02, NFR-06 and NFR-07; `ARCHITECTURE.md`; [ADR-0002](adr/0002-persistence-schema.md).

## Increment 2A–2C: relational schema, ORM and migrations

| Table | Responsibility | Key constraints |
| --- | --- | --- |
| users | Account identity foundation | UUID; unique normalized username key; password hash field (no authentication yet) |
| user_preferences | Personal settings | One row per user; history limit 0–50 |
| game_definitions | Shared/private library identity | Exactly one owner or shared key; unique nonnull shared key |
| game_versions | Immutable normalized definition versions | Unique (definition, version number); positive version number |
| game_sessions | Owner, pinned version, monotonic revision | Owner/version FKs, nonnegative revision; referenced versions restricted |
| game_rounds | Round identity, exact private snapshot, round ordering | Unique (session, round number); positive round number; cascade on session deletion |
| command_receipts | Future retry-safe draw/reset results | Composite actor/session/request identity, matching owner FK, nonnegative expected revision, 64-character digest |

Primary and foreign keys use portable SQLAlchemy UUID types; timestamps use UTC epoch microseconds. JSON data are validated by the domain/repositories, not by a database JSON schema. Store only canonical normalized game definitions and v1 snapshots. ORM models are separate from domain objects; no automatic lazy public serialization. The snapshot and receipt outcome columns are deferred on normal ORM reads. Never log snapshot content or password hashes.

The greatest round_number is the active round; create/reset and revision updates must be transactional when the repository command implementation is added. The schema alone does not guarantee that a session has a round, that a session's private version is accessible to its owner, or that a snapshot matches its version. Those are mandatory repository/service invariants for 2D–2G. Shared default seeding, user creation and password hashing are not implemented yet. Authentication sessions and audit tables will follow in their respective phases.

## Local development

From the repository root, regenerate the lock after installing the intentional dependencies; do not use `uv lock --upgrade`.

```powershell
uv lock
uv lock --check
uv sync --locked --dev
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
```

Default URL: `sqlite:///bingo-studio.db`. This file is ignored by Git. Override with `BINGO_DATABASE_URL` when needed (SQLite or `postgresql+psycopg` URL). Use a dedicated, empty test DB for integration testing; never point migrations at a production DB during development. For PostgreSQL SQL preview without a server:

```powershell
$env:BINGO_DATABASE_URL = "postgresql+psycopg://localhost/bingo_test"
uv run --locked alembic upgrade head --sql
Remove-Item Env:BINGO_DATABASE_URL
```

Do not run downgrade on a database containing data you need. Tests exercise upgrade, no-op upgrade, downgrade and re-upgrade only on disposable databases. CLI and HTTP startup remain independent of migrations.

## Acceptance evidence

Preparation environment (Python 3.13.5, SQLAlchemy 2.0.50, Alembic 1.18.4): 17 new schema tests passed against actual temporary SQLite files and offline PostgreSQL DDL. 163 deterministic combined tests passed, 99% overall coverage; two existing Hypothesis modules were excluded because Hypothesis is unavailable in this environment. The PostgreSQL engine branch has not been executed against a live server. No locked uv install, Ruff or mypy verification performed in preparation. Expected full suite: 165 tests.

- [ ] Review schema, ownership and deletion choices in ADR-0002.
- [ ] Regenerate and review `uv.lock`, verify locked installation.
- [ ] Ruff lint and formatting, mypy and full pytest with warnings as errors.
- [ ] Run real SQLite migration upgrade and metadata check locally.
- [ ] Record actual local results, commit and push 2A–2C.
- [ ] Live PostgreSQL migration, repository and concurrency tests (mandatory before final Phase 2 acceptance).

## Remaining increments

- 2D: Definition and version repositories, owner-scoped queries, shared default seeding and immutability.
- 2E: Session and round repositories with validated exact restoration; ownership and pinned-definition checks.
- 2F: User and preferences repositories; normalization and validation. Authentication is Phase 3.
- 2G: Atomic draw/reset/delete, revision compare-and-swap, idempotency receipts, rollback and concurrency; no partial successful writes.
- 2H: Live SQLite and PostgreSQL integration/CI, migrations and regression evidence, documentation, version 0.3.0 and release acceptance.
