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

## Next

1G–1H: matrix and versioned snapshot validation. 1I: full phase acceptance, additional regression/property tests as needed, version and lockfile update. Do not tag v0.2.0 until all Phase 1 subphases are accepted.
