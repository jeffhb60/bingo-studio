# Phase 1 — Core Bingo engine

## Increment 1A–1C: definitions and call identity

Reference: `docs/REQUIREMENTS.md` FR-01, FR-02, FR-09 and `docs/ARCHITECTURE.md`.

- `GameDefinition` and `GameColumn` are frozen, slotted dataclasses with tuple-backed content.
- Exactly five ASCII heading letters; uppercase normalization; repeated letters allowed.
- Each column matches its positional heading and contains at least one normalized item.
- Legacy input uses decoded JSON objects and arrays. Strings and integers normalize to trimmed strings; bool, floats, blanks and casefold-equivalent duplicates within a column are rejected. `free_center` defaults to true and is metadata only.
- `Call` uses zero-based column position and normalized value. Equal labels in different positions remain distinct. Formatting derives the letter from the definition.
- The standard definition supplies the five traditional ranges, 1–75. The domain never reads a resource file or imports an adapter.
- `from_data` validates decoded objects, not raw JSON bytes; upload size checks and JSON parsing are later boundary concerns.
- No database, web, draw engine, or snapshot changes in this increment. No new dependencies.

## Acceptance checklist

- [ ] Standard definition has exactly 75 distinct positional calls in correct ranges.
- [ ] Custom definitions normalize and validate all five columns.
- [ ] Repeated headings and values across columns retain distinct identities.
- [ ] Definitions cannot be mutated by modifying input containers.
- [ ] Invalid definitions and invalid call positions fail with a domain error.
- [ ] Local lint, formatting, typing and tests pass; CI passes before acceptance.

## Increment 1A–1C local verification

- Local Windows verification: 46 tests passed, 99% overall coverage, Ruff and mypy passed, locked dependencies verified. Commit `fc942ce` on the Phase 1 branch.
- Full phase CI remains pending. The existing Starlette TestClient deprecation warning is non-blocking and tracked for later review.

## Increment 1D–1F: draw deck, lifecycle and statistics

Reference: FR-03, FR-05, NFR-01, NFR-07 and the Round contract in `docs/ARCHITECTURE.md`.

- `DrawDeck(definition, calls)` validates an immutable tuple as an exact permutation of the full positional call pool. `DrawDeck.shuffled(definition, rng=...)` shuffles once using `SystemRandom` by default; seeded `Random` can be injected for deterministic tests.
- `Round.start(definition, rng=...)` creates a ready round at cursor zero. `Round(deck, cursor)` validates that the cursor is an integer in bounds (bool is rejected).
- `Round.draw()` returns `(call, next_round)`. The original round remains unchanged, the new state shares its immutable deck, and drawing from an exhausted round returns `(None, original_round)`.
- `Round.reset(rng=...)` creates a fresh ready round with a new shuffle and the same immutable definition. It does not alter the prior round. Identical shuffle orders are possible by chance and are valid.
- Status is derived from the cursor: READY before any draws, ACTIVE while partially drawn, EXHAUSTED after the last draw.
- `history` is the chronological prefix of the deck; `current` and `previous` are positional calls or `None`. `RoundStatistics(total, drawn)` provides remaining and fractional completion (0 to 1). Display formatting stays in `GameDefinition.format_call`.
- Future draw order stays internal. Deck and round repr omit the draw order; do not serialize these dataclasses directly to public API responses or logs. Phase 4 will define explicit response projections.
- Session IDs, round IDs, revisions, concurrent/stale request protection, durable storage and reset retention belong to later phases. This pure in-memory engine is not a concurrency or persistence mechanism.
- No changes to dependencies, CI, web routes, database, matrix or snapshot schema in this increment.

### Increment 1D–1F acceptance

- [ ] Standard and custom decks contain exactly every positional call, without omissions, duplicates or foreign values.
- [ ] Production shuffle uses system-backed randomness and injected test RNGs yield reproducible results.
- [ ] Round transitions preserve the original state and deck; no reshuffle occurs during a draw.
- [ ] All lifecycle states, current/previous/history and counts are correct at every cursor.
- [ ] Exhaustion is a no-op; reset creates a fresh ready state without altering previous history.
- [ ] Invalid decks, cursors and statistics fail with a domain error.
- [ ] Generated custom games satisfy the same invariants (Hypothesis).
- [ ] Run all locked local quality checks and full CI before Phase 1 acceptance.

## Increment 1D–1F local verification

- Local Windows verification: 83 tests passed (including Hypothesis), 99% overall coverage; deck and round modules at 100%. Ruff formatting and mypy passed; lock and lint checks passed. Commit `633eb27` on the Phase 1 branch.
- Full phase CI remains pending. Existing Starlette TestClient deprecation warning remains non-blocking.

## Increment 1G–1H: verification matrix and internal snapshots

Reference: FR-04, FR-06, NFR-07 and the Round contract in `docs/ARCHITECTURE.md`.

- `build_call_matrix(state)` returns five frozen `MatrixColumn` projections with positional index, heading, and ordered `MatrixCell` tuples. Each cell contains its positional `Call` and `drawn`/`latest` booleans. The matrix follows definition order, supports uneven columns, and exposes no future draw order. It is not a player-card or winner validator.
- `serialize_round(state)` produces a detached JSON-compatible dictionary for trusted internal persistence. Version 1 contains exactly `schema_version` (integer 1), `definition` (name, word, ordered columns and free_center), `deck` (ordered list of column/value objects), and `cursor` (integer count of calls drawn). History, status, current/previous and statistics are derived, never stored redundantly.
- `restore_round(data)` validates decoded snapshot objects, rejects unsupported versions, missing/extra fields, noncanonical definitions/calls, invalid cursor types/bounds and nonpermutation decks. Unlike legacy definition import, snapshot restoration requires canonical normalized data. It constructs a `DrawDeck` directly without shuffling, so restoration preserves the exact remaining sequence.
- Snapshots contain the secret future draw order. Never send them to browser clients, expose them in API responses or log them. Validation errors do not include private call values. Structural validation detects invalid state, not malicious replacement with another valid state; persistence access control and integrity remain later concerns.
- No session IDs, ownership, revisions, timestamps, database storage, migration or HTTP changes. JSON parsing, size limits and durable storage are boundary concerns; this increment works on decoded data only. No new dependencies.

### Increment 1G–1H acceptance

- [ ] Matrix contains every positional call in definition order at every cursor; exactly one latest marker after the first draw.
- [ ] Repeated headings and values are independent; uneven columns and reset are supported.
- [ ] Changing future deck order without changing history cannot change the public matrix.
- [ ] JSON round-trips preserve the immutable definition, exact deck, cursor, history, status and remaining draws for ready, active and exhausted rounds.
- [ ] Restore does not shuffle or share mutable input containers.
- [ ] Invalid/noncanonical snapshot data and unsupported versions fail with `SnapshotValidationError`.
- [ ] All locked quality checks and regression tests pass locally; full CI passes before phase acceptance.

## Increment 1G–1H local verification

- User-reported Windows verification: 139 tests passed, including Hypothesis, with 99% overall coverage. Matrix and snapshot modules reached 100% coverage. Locked install, lint, formatting and typing passed. One existing Starlette TestClient deprecation warning remained.
- Matrix and snapshot files were subsequently committed and merged as part of the Phase 1 release.

## Increment 1I: acceptance and release preparation

### Audit results

| Contract | Evidence / boundary |
| --- | --- |
| FR-01, FR-02 | Standard ranges, strict five-column validation, normalization and distinct positional calls verified by definition tests. |
| FR-03 | Exact deck permutation, immutable draw transitions, no replacement, status and counts verified by lifecycle tests. |
| FR-04 | Canonical v1 round snapshots restore definition, deck and cursor without reshuffle. Durable restart recovery is Phase 2. |
| FR-05 | Reset creates fresh state; session management and confirmation belong to later phases. |
| FR-06 | Matrix derives drawn/latest indicators in definition order; not a winner validator. |
| NFR-02 | Pure domain, deterministic tests, system-backed production shuffle. Full locked CI remains pending. |
| NFR-07 | Public matrix does not disclose future order; internal snapshots remain private. Logging and authorization enforcement are later adapter responsibilities. |

The previously uncovered direct-constructor `free_center` rejection is now exercised by regression tests. Additional deterministic acceptance tests cover mixed-value uneven APPLE games, matrix privacy, JSON restoration, full remaining sequence, exhaustion, and reset. A new Hypothesis test generates varied definitions, cursors and RNG seeds to verify exact restoration through exhaustion.

The review found no need to modify gameplay implementation. Snapshot validation is structural, not cryptographic authentication of stored state. Repeated reads of the history/matrix and snapshot validation scale with call-pool size; no latency or load claims have been established. Phase 2 must enforce transactional revisions, idempotency and durable integrity; Phase 4 must use explicit safe response projections.

### Dependency maintenance

- The dev-only `httpx` requirement is replaced by `httpx2>=2,<3` as recommended by [Starlette TestClient documentation](https://starlette.dev/testclient/). Existing FastAPI TestClient imports and health assertions are unchanged. No warning suppression is introduced.
- Package metadata is updated to 0.2.0. Regenerate `uv.lock` locally using `uv lock` (without `--upgrade`), then inspect the lock diff; avoid unrelated upgrades.
- The new HTTPX2 backend and exact locked dependency set have not yet been executed in the preparation environment.

### Evidence and exit gate

Preparation environment: reconstructed Phase 0–1H packages plus new acceptance tests, Python 3.13.5, older installed FastAPI/Starlette/HTTPX; 146 deterministic tests passed and 100% measured statement/branch coverage. Both Hypothesis modules were explicitly excluded because Hypothesis was unavailable. This is supplemental evidence only, not acceptance of the migrated environment. Expected full collection: 148 tests.

- [ ] Confirm 1G–1H files and commit on the correct feature branch; review Git status.
- [ ] Regenerate and review `uv.lock`; `uv lock --check` and `uv sync --locked --dev` succeed.
- [ ] Ruff lint, format check and strict mypy pass.
- [ ] Full pytest suite, including both property tests, passes with coverage; record actual results.
- [ ] `uv run --locked pytest -W error` passes with the new backend and no deprecation warning.
- [ ] Verify Windows and Ubuntu PR CI; record run URLs and conclusions.
- [ ] Review acceptance evidence, update the changelog from Unreleased to the actual release date, and merge.
- [ ] Verify main CI, tag and publish v0.2.0 only after acceptance.

## Release closeout (recorded at Phase 2 entry)

- v0.2.0 published as a pre-release on 2026-12-05 Eastern time (2026-12-06 UTC).
- User-provided Windows log: 148 passing tests, 262 statements and 70 branches covered (100%), no warnings; `pytest -W error` also passed. HTTPX2 2.18.0 installed, 34 locked packages, mypy and formatting passed. The reported Ruff import-order issue was corrected in the final pushed commit.
- [PR CI](https://github.com/jeffhb60/bingo-studio/actions/runs/47601646054) and [main CI](https://github.com/jeffhb60/bingo-studio/actions/runs/47601947956) succeeded, as verified via GitHub.
- This closeout supersedes earlier pending-verification notes in the historical increment records. The changelog release entry is corrected during Phase 2 entry.

## Next

Phase 2: persistence schema, repositories, migrations and transactional concurrency controls. Do not start Phase 2 until Phase 1 is accepted.
