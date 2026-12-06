# Engineering instructions

Read this file and the relevant architecture, requirements, and roadmap sections before changing code.

- Work on one scoped phase or subphase at a time. Do not implement later milestones without approval.
- Inspect Git status and existing instructions; never discard unrelated work or commit secrets, private data, credentials, or generated caches.
- Keep domain logic independent of FastAPI, SQLAlchemy, filesystem, and HTTP. Application services own use cases; adapters implement ports.
- Share business logic across web and API. Validate inputs at boundaries and enforce invariants in the domain.
- Resolve ownership from authenticated server-side identity; deny access by default. Do not trust client-provided owner IDs.
- Persist gameplay changes atomically. Never return a successful mutation before commit. Use revision checks and retry-safe commands.
- Add tests before or alongside behavior, including failure cases. Never weaken tests or silently skip checks to make a phase pass.
- Use uv and commit the lockfile. Add dependencies only when needed and document major architecture decisions in an ADR.
- Run lint, format check, mypy, and tests; report actual results and all unverified checks. Never claim production readiness without evidence.
- Update documentation and changelog; do not merge or tag releases before acceptance review.
