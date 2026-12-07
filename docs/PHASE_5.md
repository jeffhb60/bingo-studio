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

## 5B — Responsive application layout

Preparation baseline: the published main commit above and the exact delivered 5A package. The Phase 5 feature branch was not found on GitHub when inspected; local 5A completion and formatting are not independently verified. Apply only after installing and committing 5A on a clean feature branch. No remote edits.

- Add direct runtime dependency `jinja2>=3.1.6,<4`; regenerate `uv.lock` on the actual checkout without upgrading unrelated dependencies. The package remains at 0.5.0. Jinja uses package-local templates, automatic escaping (including attribute contexts for quoted text), and strict undefined variables. No `safe` filter or user-provided markup. CSS accent remains a fixed trusted default at this increment; later authenticated pages must use only allowed accent names, not arbitrary CSS. No new database migration.
- Mount `/assets` from the package static directory only (no symlink following). Serve `GET /` as a public, read-only, synthetic shell, excluded from OpenAPI. It performs no authentication, database lookup, mutation or cookie issuance. No private data, URL-supplied identity or user preferences are rendered. Shell page sends no-store, nosniff, no-referrer and restrictive CSP (local assets/connect/form targets only; no inline scripts/styles, no framing or base URI). This is a page policy, not a full deployment security audit. API security headers, endpoints, services, error semantics and health behavior remain unchanged.
- Base template supplies semantic header, main navigation, one main landmark and footer; skip link focuses main. Responsive navigation wraps without a JavaScript hamburger. Home is the only available page; planned Play, Sessions and Account entries are noninteractive text, not broken links. The public shell is explicitly labelled a preview; no dummy private state or simulated successful gameplay. Footer links to the existing development Swagger page. Future pages will extend the base and use `/login`, `/account`, `/games`, `/sessions`, `/sessions/{session_id}` and `/settings` as appropriate; no future routes are registered now. Full caller/matrix and preferences behavior remain later increments.
- Design and layout CSS stay separate. Hero and cards stack at narrow widths; links have minimum 44px height. System fonts, fixed navy/lime theme and no external resources. No new JS in 5B. Keep local development only, with browser-managed cookies and existing origin/CSRF contract in 5C onward.

### Acceptance gate

- [ ] Confirm clean 5A baseline, run `uv lock`, inspect intended Jinja/metadata lock changes, then `uv lock --check` and `uv sync --locked --dev`.
- [ ] Run locked Ruff after formatting, format check, strict mypy, Alembic current/check and full pytest warnings-as-errors; record results and commit/push.
- [ ] Start local server, open `/`, inspect desktop/mobile layout, tab to skip link and verify assets load. Confirm `/health` and `/docs` remain functional.
- [ ] No private content, working account actions or live gameplay in 5B. Complete actual browser workflow and cross-engine acceptance by 5I.

### Preparation evidence

Eight new layout tests plus seven design-token and 23 OpenAPI tests passed (38 total in 1.80 s) in reconstructed source with Python 3.13.5, Jinja2 3.1.6 and FastAPI 0.128.2. Tested HTML landmarks, ignored query inputs, security headers, local asset MIME and missing files, all 18 API operations, health and template escaping. A real local Uvicorn HTTP request returned 200. Chromium 144.0.7559.96 blocked direct localhost navigation by environment policy; rendered exact TestClient HTML with served CSS inlined in memory instead, at 320, 375, 768 and 1440 px. No horizontal overflow, all regular links at least 44px tall and keyboard skip target passed. This does not verify CSP/asset loading in a real browser navigation, browser authentication, or full accessibility conformance. Expected full locked suite: 628 tests (620 from 5A plus 8). Lock regeneration, Ruff, mypy and live PostgreSQL must be run on the actual checkout.

Full reconstructed deterministic regression: 626 passed in 85.03 seconds with warnings as errors; branch-enabled overall coverage 99% (2285 statements, 19 missed; 418 branches, 17 partial). The two existing Hypothesis modules could not run because Hypothesis is unavailable. Disposable SQLite upgrade/current/check passed at revision 0002 with no schema drift. The earlier 5A documents are copied from the delivered package, not a verified committed feature branch. The local package source baseline is reconstructed, not a fresh Git checkout.
