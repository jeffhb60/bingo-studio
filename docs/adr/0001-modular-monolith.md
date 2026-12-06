# ADR 0001: Modular monolith and incremental stack

Status: proposed for Phase 0 acceptance.

Context: the reference caller stores user accounts in SQLite and gameplay in JSON files; process locks constrain it to one worker. New repository aims for reliability without unnecessary infrastructure.

Decision: Python 3.13, uv, FastAPI and server-rendered Jinja; pure domain and service ports; SQLAlchemy/Alembic with local SQLite and production PostgreSQL. Add Jinja/database/security libraries when first needed. Use synchronous DB transactions for initial simplicity; revisit only with evidence. Version JSON APIs. Preserve legacy game import, not necessarily legacy HTTP routes.

Consequences: clear module boundaries and testability, database migration and dual-engine testing overhead. Multiple workers depend on transactional correctness and production validation. No microservices, queues, or SPA framework until justified. Phase 0 CI will target Windows and Linux.
