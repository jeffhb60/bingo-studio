# Bingo Studio

A customizable, multi-user Bingo caller built with Python and FastAPI. The target is reliable game calling, persistent game sessions, private custom game libraries, and a responsive web interface.

**Status:** Phase 5 visual interface development following the v0.5.0 pre-release. The versioned API passed Windows/Linux SQLite and live PostgreSQL 17 CI on PR and merged main. The public HTML layout is served at `/`; login and live gameplay screens are still upcoming. Local development only; do not deploy publicly.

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

Run `uv sync --locked --dev` using the committed lockfile. From the repository root, `uv run --locked alembic upgrade head` creates the default local SQLite database (`bingo-studio.db`). `uv run --locked alembic current` shows its revision; `uv run --locked alembic check` checks metadata drift. Set `BINGO_DATABASE_URL` to override the connection URL; never commit credentials. See [Phase 2](docs/PHASE_2.md) for limitations and PostgreSQL verification.

## Initialize shared classic Bingo

After applying migrations, from a trusted terminal in the repository root, run:

```sh
uv run --locked python -m bingo_studio.cli.games seed-classic
```

Verify the database target first. This is an explicit host-side operation, not a public endpoint or automatic startup write. Repeating it returns the same shared classic version without creating duplicates. A failed initialization rolls back; inspect the database configuration and migrations before retrying.

## Host-side account administration

After `uv run --locked alembic upgrade head`, run these commands from a trusted interactive terminal in the repository root:

```sh
uv run --locked python -m bingo_studio.cli.accounts create alice
uv run --locked python -m bingo_studio.cli.accounts list
uv run --locked python -m bingo_studio.cli.accounts reset-password alice
uv run --locked python -m bingo_studio.cli.accounts disable alice
uv run --locked python -m bingo_studio.cli.accounts enable alice
```

Creation and password reset require a hidden password prompt and confirmation (15–128 characters). Never put passwords on the command line or in shell scripts. Verify `BINGO_DATABASE_URL` targets the intended database before creating an account. Listing displays only username, status and UUID. Host access is the administrative trust boundary; there is no public sign-up. Password resets and every explicit enable/disable command revoke all login sessions for the target account. Reset does not enable a disabled account. HTTP login is available only through the development authentication endpoints described below.

## Authentication development

The authentication endpoints are available under `/api/v1/auth` with interactive documentation at `/docs`. The default authentication configuration expects HTTPS. For an explicit local-only HTTP smoke test, follow [Phase 3](docs/PHASE_3.md#local-browser-smoke-test), including the configured origin, `--no-proxy-headers` and loopback binding. Use disposable development credentials; do not expose the interactive docs or insecure cookies publicly. Account creation remains host-only via `uv run --locked python -m bingo_studio.cli.accounts create USERNAME`.

## Gameplay API development

See the [API guide](docs/API.md) for all 18 operations, strict request/response contracts, cookie and CSRF requirements, error codes, and a disposable local Swagger gameplay walkthrough. Shared classic Bingo must be explicitly seeded after migration. The API preserves version-pinned sessions and exact draw/reset receipt replay. The actual visual caller is not implemented yet.

## Visual design development

Open [the static component preview](docs/design-preview.html) locally in a browser after cloning the repository. It uses synthetic data and does not call the API. See [Phase 5](docs/PHASE_5.md) for design tokens, accessibility targets and planned screen behavior. Start the development server as above and visit http://127.0.0.1:8000/ for the responsive public layout. The layout uses local stylesheets and Jinja templates; it does not read private data or initiate gameplay. For later authenticated workflows, use the exact local origin and disposable database configuration in [API guide](docs/API.md).

## Verification

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest --cov=bingo_studio --cov-report=term-missing -W error
```

## Engineering documentation

- [Requirements](docs/REQUIREMENTS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Testing](docs/TESTING.md)
- [Phase 1 engine and acceptance](docs/PHASE_1.md)
- [Phase 2 persistence and acceptance](docs/PHASE_2.md)
- [Phase 3 authentication and acceptance](docs/PHASE_3.md)
- [Phase 4 application and API acceptance](docs/PHASE_4.md)
- [API developer guide](docs/API.md)
- [Security](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Contributing](CONTRIBUTING.md)

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for attribution and the original project URL.
