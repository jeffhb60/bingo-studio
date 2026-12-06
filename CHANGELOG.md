# Changelog

## Unreleased — planned 0.2.0

- Add immutable game definitions, column models, and positional call identity (Phase 1A).
- Provide a built-in classic 75-number Bingo definition (Phase 1B).
- Validate and normalize custom legacy-compatible definitions (Phase 1C).
- Add unit tests for standard ranges, validation, normalization, and identity.
- Verify Phase 1A–1C locally: 46 tests passed and 99% overall coverage; lint, formatting and typing passed.
- Add immutable shuffled decks and exact call-pool validation (Phase 1D).
- Add immutable round transitions, reset and exhaustion behavior (Phase 1E).
- Derive chronological history, current and previous calls, lifecycle status and progress statistics (Phase 1F).
- Add deterministic lifecycle, validation and Hypothesis-generated custom-game tests.
- Verify Phase 1D–1F locally: 83 tests passed including Hypothesis, 99% overall coverage, locked checks passed.
- Add immutable call matrix with positional drawn/latest markers and no future order disclosure (Phase 1G).
- Add canonical versioned internal round snapshots and exact no-reshuffle restoration (Phase 1H).
- Add matrix and snapshot regression tests covering all cursors, custom games, invalid snapshots and future-order privacy.
- Verify Phase 1G–1H locally: 139 tests passed including Hypothesis, 99% overall coverage, locked checks passed.
- Add direct-constructor validation regression and cross-component engine acceptance tests (Phase 1I).
- Add generated snapshot restoration tests with mixed text/numeric calls, varying cursors and seeds.
- Replace deprecated development-only HTTPX TestClient dependency with HTTPX2; preserve existing integration tests.
- Bump package metadata to 0.2.0 and update the README, testing guidance and Phase 1 acceptance record.
- Final locked installation, full test suite, warning-free verification, CI and release acceptance remain pending.

## 0.1.0 — 2026-12-05

- Establish a Python 3.13 and uv project scaffold.
- Add minimal FastAPI application factory and liveness route.
- Establish tests, linting, type checking, CI, and engineering documentation.
- Verify locked installation, local quality checks, and Windows and Ubuntu CI; merge Phase 0.
- Upgrade checkout to v7.0.1 for SHA-256 repository compatibility.
