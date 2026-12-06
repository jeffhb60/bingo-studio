# Testing and acceptance

Run all README verification commands before submitting a PR. CI checks Linux and Windows. Test actual behavior, not implementation details; use isolated temporary DBs and app factories. Never require production credentials or network services in unit tests.

Phase 0: app factory independence, GET /health returns 200 and exact JSON, POST rejected, OpenAPI contains health route. Health means process liveness only.

Phase 1: unit and Hypothesis tests for valid/invalid definitions, standard ranges, repeated headers, duplicate detection, exhausted decks, restore and malformed snapshots. Deterministic RNG injection for tests; production randomness from system-backed generator.

Phase 1I: `httpx2` replaces the deprecated `httpx` TestClient backend in development dependencies (see https://starlette.dev/testclient/). Run `uv lock` after this intentional change and commit the regenerated lockfile. Run `uv run --locked pytest -W error` as an additional release acceptance check; do not suppress warnings or remove integration tests. Generated snapshot tests must execute along with the deterministic suite.

Phase 2+: real SQLite and PostgreSQL integration tests, migration paths, rollback on failed write, same-revision concurrent draws (one succeeds), idempotent retry and mismatched payload conflict, reset/delete races. Test owner isolation on every private operation. Verify invalid/expired/revoked login sessions, CSRF and malicious imports. Browser tests cover login, library, draw/resume/reset, matrix, customization and account settings. Use reproducible load and restore tests before deployment.

Coverage targets by v1: 95%+ domain and 85%+ overall, proposed; coverage is not a substitute for explicit invariant tests. Phase 0 reports coverage without an arbitrary enforcement threshold. No pass claims without executed checks and recorded evidence.

Phase 2H: SQLite is the default test backend. Run the same persistence integration tests with `BINGO_TEST_POSTGRES_URL` targeting a dedicated `bingo_test` PostgreSQL database (see [Phase 2](PHASE_2.md)). CI requires a real PostgreSQL 17 service job as well as Windows and Ubuntu SQLite jobs; warning-free results and live database acceptance are mandatory for v0.3.0. Test schemas are isolated and disposable.

Phase 3I: run the complete locked warnings-as-errors suite on both SQLite runners, then the existing live PostgreSQL integration job. New portable acceptance tests bridge real CLI provisioning, HTTP session cookies, transactional game ownership, revocation, restart/CSRF refresh, exact password length/Unicode boundaries and backend failure handling. They supplement rather than replace existing migration, concurrency and negative tests. Record local results and successful PR/main CI links before publishing v0.4.0; TestClient is not a substitute for real browser or production HTTPS acceptance.
