# Phase 5 — Visual interface

Target v0.6.0; branch `feature/phase-5-visual-interface`. Baseline: published v0.5.0 pre-release, merged main `1b7a948d49ac0d948a49f5134cdb614b2c2434059bb52fa586e02de153a85a03`. See verified PR and main CI evidence in [Phase 4](PHASE_4.md). Package and API version remain 0.5.0 until 5I. References: FR-01–FR-12, NFR-01–NFR-04, NFR-07, architecture, ADR-0004, API.md. Do not implement Phase 6 customization or production features here.

## 5A — Design system

Preserve the original Bingo app's recognizable dark navy surfaces, vivid lime and uncluttered caller. Review of legacy CSS/templates informs the style only; new routes must use the v0.5.0 security and application contracts, not legacy form actions. Use system fonts; no externally loaded fonts, icon packs or JavaScript libraries. Dark-first only at this milestone. All five existing accent names map to fixed CSS selectors (`data-accent`), never user-provided CSS or inline style values. User title/tagline are text only. No new logo, theme preference, dependency or database change.

`src/bingo_studio/web/static/design.css` contains reusable `bs-` design tokens and component styles. `docs/design-preview.html` is a standalone specimen with fictional game data and visual-only sample buttons; it is not a runtime route. Open it from the checkout. The separate self-contained HTML download is an optional viewing copy, not a source file to commit.

| Token | Value / direction |
| --- | --- |
| Background | #0b101b |
| Panel / raised | #141c29 / #1d2939 |
| Text / secondary | #f4f7fa / #a6b3c3 |
| Boundary | #68788c |
| Lime / sky / rose / violet / amber | #c4fa74 / #7dd3fc / #fda4af / #c4b5fd / #fcd34d |
| On accent | #152311 |
| Destructive / warning | #ff9b9d / #ffd580 |
| Spacing | 4, 8, 12, 16, 24, 32, 48 px at default font size |
| Radius | 14 px panels, 10 px buttons, 8 px fields |
| Typography | 16 px default, responsive headings, tabular counters; numeric current call large, text call smaller and wrapping |
| Layout | 76 rem max container, auto-fit cards, 5-column matrix above 40 rem, stacked positional columns below |

Use contrast targets 4.5:1 for ordinary text, 3:1 for meaningful control boundaries and focus indicators; 44 px minimum interactive control height. Use semantic headings, labeled fields, visible keyboard focus, skip link, accessible progress and textual state indicators. Respect reduced motion and forced colors. Do not claim WCAG conformance from token tests; live keyboard, screen reader, zoom/reflow and multi-browser assessment remain acceptance work. Avoid color-only drawn/latest states. In the live matrix, preserve column index even when letters repeat; never reorder by shuffled deck. Long custom text must wrap without hiding actions. Full matrix is a call record, not automatic winner validation.

## Planned increments and constraints

| Increment | Deliverable |
| --- | --- |
| 5B | Layout shell, static assets and Jinja templates; responsive navigation, page landmarks and safe escaped rendering. Add direct dependencies only when needed and refresh lock intentionally. |
| 5C | Account/login/password/logout; invite-only; browser-managed cookies and proof refresh. No secrets in URL, browser storage, logs or HTML examples. |
| 5D | Home dashboard, meaningful empty/loading/error states and continue-playing links. |
| 5E | Game selection: shared classic first, private latest versions, explicit start; show correct version. |
| 5F | Interactive caller: ready/active/exhausted, current/previous/progress/history, pending state; commit-backed draw/reset. |
| 5G | Full matrix, drawn/latest text indicators and accessible checking workflow. |
| 5H | Saved sessions, resume/delete/clear selected, confirm destructive actions; account preferences access. |
| 5I | Real browser tests across supported layouts, acceptance, docs and v0.6.0 release preparation. |

Architecture: Jinja for HTML layout, same-origin limited JavaScript for interactive API operations, no second persistence or authorization path. Choose actual route design in 5B. Use textContent or escaped templates for private content. Do not render raw HTML or accept arbitrary CSS. Browser fetch uses existing exact origin, CSRF header, JSON limits and HttpOnly cookies. Login/session revocation, 401/403, invalid request, missing resource, revision/request conflicts and contention must have clear distinct recovery behavior. Disable pending commands, retain identical request ID and revision for deliberate retry; never silently change a pending command or auto-draw after conflict. On ambiguous writes reconcile via GET; do not expose snapshots/future order. Reject unsafe JS integer inputs before use or implement lossless encoding. Draw and reset return historical receipts: explicitly retrieve current state where needed. No new routes in 5A.

## 5A acceptance and evidence

- Seven new portable pytest token tests: match domain accent choices, five accent combinations, semantic text and boundary contrast. Executed against existing domain with warnings as errors: 7 passed. Lowest tested foreground/background text pair is muted on raised surface (6.90:1); lowest accent on tested dark surface is rose (7.77:1); lowest accent-button pair is rose (8.67:1); minimum tested boundary contrast 3.26:1. These are calculated token pairs, not a full accessibility audit.
- Headless Chromium 144.0.7559.96 rendered the same HTML and CSS in memory at 320, 375, 768 and 1440 CSS-pixel widths. No horizontal document overflow; all sample buttons/links at least 44px high; keyboard skip link moved focus to main, visible focus outline on next target; all five positional matrix groups and 15 sample cells present with explicit Latest label. Local file navigation in the preparation browser was blocked by its environment policy, so the specimen was tested with in-memory HTML, not actual file navigation or FastAPI serving. Actual authenticated browser flows are not tested by this specimen.
- No new Python runtime modules or dependencies, migrations, routes, or API version changes. Full locked regression suite expected 620 tests (613 verified baseline plus 7 new); full suite, Ruff and mypy have not been rerun for 5A in preparation. Run them locally, then commit/push. Full live PostgreSQL and browser acceptance remain for Phase 5 CI/5I. All four replaced documentation baselines match remote main blob hashes. No remote repository writes.

### Gate

- [ ] Review static visual direction, all accents and narrow layout on actual browser.
- [ ] Run locked lint after formatting, format check, strict mypy, Alembic current/check and complete warnings-as-errors suite; commit and push.
- [ ] Preserve prior API security and regression evidence; test actual browser workflows and supported devices at 5I before release.
