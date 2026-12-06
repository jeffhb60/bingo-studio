# Bingo Studio

A customizable, multi-user Bingo caller built with Python and FastAPI. The target is reliable game calling, persistent game sessions, private custom game libraries, and a responsive web interface.

**Status:** Phase 1 core engine (v0.2.0 candidate). In-memory gameplay supports classic and custom definitions, shuffled rounds, call history, matrices, and exact snapshot restoration. The HTTP application still exposes only its liveness endpoint and documentation. Persistence, authentication and the browser caller are not yet implemented; local development only.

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
- [Security](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Contributing](CONTRIBUTING.md)

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for attribution and the original project URL.
