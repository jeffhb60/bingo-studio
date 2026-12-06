# Engineering roadmap

No phase is complete until tests, acceptance evidence, docs, PR review and merge are recorded. Versions are proposed milestones; tag only accepted releases.

| Phase | Subphases | Exit gate | Version |
| --- | --- | --- | --- |
| 0 | A repo; B tooling/scaffold; C requirements; D architecture; E quality checks; F CI; G workflow; H acceptance | Fresh clone, committed lock, local/CI checks, health smoke, reviewed docs | 0.1.0 |
| 1 | A models; B standard definition; C validation; D deck; E lifecycle; F history; G matrix; H snapshots; I tests | All game invariants and restore tested independently | 0.2.0 |
| 2 | A schema; B ORM; C migrations; D game repo; E session repo; F users/preferences repo; G transactions/concurrency; H tests | Both engines tested; atomic/retry-safe draws and migrations | 0.3.0 |
| 3 | A identity; B hashes; C login/logout; D sessions; E admin CLI; F password/disable; G ownership; H CSRF/rate limits; I tests | Auth, revocation and cross-user isolation tests pass | 0.4.0 |
| 4 | A ports; B game services; C session services; D schemas; E routes; F errors; G OpenAPI; H tests | Contract and service tests pass | 0.5.0 |
| 5 | A design; B layout; C account; D home; E selection; F caller; G matrix; H sessions; I browser tests | Core workflows work across supported devices | 0.6.0 |
| 6 | A builder; B numeric/text; C import/export; D copy; E versions; F appearance; G history; H legacy JSON; I parity review | All v1 functional requirements demonstrated | 0.7.0 |
| 7 | A threat model; B authorization; C dependencies; D concurrency; E load; F logs/audit; G recovery; H backups; I accessibility; J readiness | Security and reliability evidence; no unresolved critical/high release blockers | 0.8.0 |
| 8 | A container; B compose; C config; D HTTPS; E migrations; F monitoring; G backup; H staging; I UAT; J release | Production acceptance, restore and rollback drill | 1.0.0 |
| 9 | Optional projector, cards, winner validation, multiplayer, auto-call, organizations | Separate requirements and acceptance per feature | 1.x |

## Phase 0 checklist

- [ ] 0A confirm new repo, license/NOTICE, feature branch.
- [ ] 0B commit scaffold and uv.lock; verify clean install.
- [ ] 0C review requirements and scope.
- [ ] 0D accept architecture and ADR; review preliminary contracts.
- [ ] 0E run lint, format, mypy and pytest, record results.
- [ ] 0F verify both GitHub Actions jobs on the PR.
- [ ] 0G confirm main protection and PR/release workflow.
- [ ] 0H confirm health route, review all evidence, merge and tag v0.1.0.
