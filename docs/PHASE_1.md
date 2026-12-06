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

## Next

1D–1F: shuffled deck, round lifecycle and derived history/statistics. 1G–1H: matrix and versioned snapshot validation. 1I: property tests and full phase acceptance. Do not tag v0.2.0 until all Phase 1 subphases are accepted.
