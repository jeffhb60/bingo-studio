# Bingo Studio

A customizable, multi-user Bingo caller built with Python and FastAPI. The target is reliable game calling, persistent game sessions, private custom game libraries, and a responsive web interface.

**Status:** Phase 2 persistence development, following the released v0.2.0 core engine. In-memory gameplay supports classic and custom definitions, shuffled rounds, call history, matrices, and exact snapshot restoration. The HTTP application still exposes only its liveness endpoint and documentation. The initial database schema and migrations are available; repository operations, authentication and the browser caller are not yet implemented. Local development only.

## Local development

Install Git and [uv](https://docs.astral.sh/uv/), then run from the repository root:

```sh
uv python install 3.13
uv lock
uv sync --locked --dev
uv run --locked uvicorn bingo_studio.main:create_app --factory --host 127.0.0.1 --port 8000
```

`uv lock` is needed once to create the initial lockfile (or when intentionally changing dependencies). Commit `uv.lock`; normal installs must use `uv sync --locked --dev`.

Open http://127.0.0.1:8000/health for the liveness endpoint or http://127.0.0.1:8000/docs for API documentation. Stop the server with Ctrl+C.

## Database development

Run `uv lock` after the intentional Phase 2 dependency changes, then `uv sync --locked --dev`. From the repository root, `uv run --locked alembic upgrade head` creates the default local SQLite database (`bingo-studio.db`). `uv run --locked alembic current` shows its revision; `uv run --locked alembic check` checks metadata drift. Set `BINGO_DATABASE_URL` to override the connection URL; never commit credentials. See [Phase 2](docs/PHASE_2.md) for limitations and PostgreSQL verification.

## Verification

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest --cov=bingo_studio --cov-report=term-missing
```

## Engineering documentation

- [Requirements](docs/REQUIREMENTS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Testing](docs/TESTING.md)
- [Phase 1 engine and acceptance](docs/PHASE_1.md)
- [Phase 2 persistence and acceptance](docs/PHASE_2.md)
- [Security](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Contributing](CONTRIBUTING.md)

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for attribution and the original project URL.
