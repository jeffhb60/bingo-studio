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

## Increment 2A–2C local verification

- User-reported Windows locked verification: 42 packages resolved, SQLite migration `0001 (head)`, `alembic check` reported no drift, Ruff and mypy passed, 165 tests passed with warnings as errors; 99% overall coverage. Commit `9c4aa82` verified on the feature branch.
- Live PostgreSQL remains pending; offline DDL is not live validation.

## Increment 2D–2E: definition, session and round repositories

### Contracts

`GameDefinitionRepository(db)` provides `seed_classic()`, `create_private(owner_id, definition)`, `get_version(owner_id, version_id)`, `list_latest(owner_id)` and `append_version(owner_id, definition_id, definition)`. Results are immutable domain-backed `GameVersion` records, not ORM rows. The shared key `classic-bingo` is reserved for trusted bootstrap; repeated sequential seeding returns the existing canonical classic definition. Shared games and private games owned by someone else cannot be edited through this repository. Private edits append a new version and leave existing version IDs and contents untouched. Concurrent version allocation or bootstrap may fail with a unique constraint or database contention error; rollback and retry in a fresh transaction. No public definition deletion is implemented yet.

`GameSessionRepository(db)` provides `create(owner_id, version_id, rng=...)`, `get(owner_id, session_id)`, `list_sessions(owner_id)`, `save_progress(owner_id, session_id, expected_revision, state)` and `delete(owner_id, session_id, expected_revision)`. Creation pins an accessible version and creates round 1 with a system-shuffled deck (deterministic RNG available for tests). Session lists return only metadata. Reads select the session and latest round together, restore canonical snapshot data, and verify the snapshot definition against the pinned immutable version. Invalid or inaccessible data fails closed. The greatest round number is active; earlier rounds remain stored.

Checkpointing is an internal, trusted forward-only storage primitive: the complete deck and definition must remain identical, the cursor cannot rewind, and a change advances the session revision by one. A checkpoint can cover multiple draws, so the revision is a write counter, not the draw count. An unchanged checkpoint is a no-op. An owner-scoped conditional revision update and snapshot write share one caller-controlled transaction. Deletion also requires the current revision; foreign keys cascade to rounds and receipts. These are storage primitives, not the public draw/reset/delete command API. Phase 2G must implement one-call draw semantics, reset, idempotent receipts, handling of concurrent contention on both engines, and exact retry behavior. No caller may submit arbitrary checkpoint state from an untrusted client.

Repositories flush but never commit or rollback. Callers must use short-lived transactions (e.g. `with factory.begin() as db:`), roll back on any failed operation, and report success only after commit. Owner IDs must come from a trusted caller; repository predicates do not authenticate anyone. The shared seed operation is not a user operation. Authentication, disabled account policy, HTTP authorization and response projection are deferred. `StoredSession.state` and stored snapshots contain private future calls: do not log or directly serialize them to clients. Structural validation is not cryptographic tamper detection.

The canonical definition encoder in the existing snapshot module is now exposed as `serialize_definition` so version records and snapshots cannot diverge in encoding. The version-1 snapshot format is unchanged. No database schema, migration, runtime dependency, or application version change is required in this increment.

### Preparation evidence

Python 3.13.5, SQLAlchemy 2.0.50 and Alembic 1.18.4: all 18 new repository integration tests passed. The reconstructed combined deterministic suite passed 181 tests with warnings treated as errors; overall coverage was 99%, with game repository at 100% and session repository at 95%. The uncovered session branches cover conditional writes losing a race or missing the active round; exercise these during 2G–2H. Both existing Hypothesis modules were excluded in this environment because Hypothesis is unavailable. Expected complete locked suite: 183 tests. Ruff, mypy, exact locked installation and live PostgreSQL were not verified here.

### Acceptance checklist

- [ ] Shared classic seed, private creation, append-only versions and owner-scoped list/read/update tested.
- [ ] Session creation pins an accessible version; cross-owner access, writes and deletion rejected.
- [ ] Checkpoint validates deck identity, forward progress and expected revision; caller rollback restores both revision and snapshot.
- [ ] Dispose and reopen a real file-backed database; restore exact future draws after a definition edit.
- [ ] Malformed, noncanonical and mismatched stored data rejected; latest round selected; session deletion cascades.
- [ ] Locked local lint, format, typing, full regression suite and warnings-as-errors pass.
- [ ] Live PostgreSQL and concurrent command/retry tests in 2G–2H remain mandatory.

## Increment 2D–2E local verification

User-reported locked Windows verification: 183 tests passed with warnings as errors in 28.78 seconds, 99% overall coverage, Ruff and mypy passed, Alembic reported no schema drift. The user reported committing/pushing; remote inspection during 2F preparation still returned 2A–2C commit `9c4aa82`, so confirm the 2D–2E commit before installing 2F. Live PostgreSQL remains pending.

## Increment 2F: account and preference repositories

Reference: FR-07, FR-08, FR-10, NFR-03 and NFR-07. This increment preserves the legacy username and appearance policies from `bingo/auth.py` and `bingo/storage.py` in the original repository.

- `normalize_username` trims and lowercases ASCII usernames; length 3–40, initial letter, remaining letters, digits, dot, underscore or hyphen. The canonical normalized value is used for both stored username and unique username key. Sequential duplicates raise `UsernameConflict`; concurrent duplicates are rejected by the database unique constraint or contention handling. Roll back a failed transaction; no public registration endpoint.
- `Preferences` is an immutable validated domain value. Defaults: Bingo Studio, Your game night, made simple., lime, history limit 5. Title 1–60 and tagline 1–140 trimmed characters; embedded NUL rejected on both engines. Allowed accents: lime, sky, rose, violet, amber. History limit is a strict integer from 0 to 50 (booleans rejected).
- `UserRepository(db)` is a trusted host-side adapter with `create`, `get`, `find_by_username`, `list_accounts`, `credentials`, and `set_enabled`. Creation inserts a user and default preferences in one caller-controlled transaction. Account records exclude password hashes; the explicit internal credential record hides its hash from repr but must never be serialized or logged. Account disable/enable stores the flag only; enforcement, credential changes and session revocation belong to Phase 3.
- Creation accepts a precomputed encoded Argon2id hash from a trusted caller. Its prefix/ASCII/length guard rejects obvious plaintext but does not validate the actual PHC encoding or prove that a hash is valid. Phase 3 must generate and verify genuine Argon2id hashes, validate their parameters, manage credential updates and implement authentication; tests use nonproduction placeholder hashes. Never pass a raw password to this repository.
- `PreferenceRepository(db).get(owner_id)` and `.replace(owner_id, preferences)` scope each operation to a trusted actor UUID. A missing user produces `RecordNotFound`; missing preferences for an existing user or corrupt persisted settings produce `PersistenceIntegrityError`. Preferences are replaced as a whole; concurrent updates are last-writer-wins. Actor UUIDs are not authentication: services must supply authenticated identities, never untrusted owner parameters. Administrative user methods are not user-facing endpoints.
- No independent commits, ORM rows in return values, schema changes, migrations, or new dependencies. Roll back failed operations and report success only after the surrounding transaction commits. No login, registration, password hashing, session revocation or authorization enforcement added in this increment.

### Preparation evidence

Python 3.13.5: 50 new tests passed, and 231 combined deterministic tests passed with warnings treated as errors. Overall measured coverage 99%; accounts, user repository and preference repository each 100%. Two Hypothesis modules were excluded because Hypothesis is unavailable in preparation. Expected full locked suite: 233 tests. Ruff, mypy, exact locked dependencies and live PostgreSQL remain unverified in this environment.

### Acceptance checklist

- [ ] User and defaults persist atomically; creation rollback removes both.
- [ ] Username normalization, unique identity, account lookups, enabled flag and input validation tested.
- [ ] Preferences retain legacy defaults, validate limits and accents, and remain scoped to each owner.
- [ ] Account results exclude credential data; internal credential access is separate; malformed storage fails closed.
- [ ] Rollback, missing-record and corrupt-record behavior exercised against migrated SQLite.
- [ ] Locked lint, format, typing, migration check and full warnings-as-errors suite pass; commit and push.
- [ ] Live PostgreSQL integration and concurrent transaction tests before final acceptance.

## Remaining increments

- 2G: Atomic draw/reset/delete, revision compare-and-swap, idempotency receipts, rollback and concurrency; no partial successful writes.
- 2H: Live SQLite and PostgreSQL integration/CI, migrations and regression evidence, documentation, version 0.3.0 and release acceptance.
