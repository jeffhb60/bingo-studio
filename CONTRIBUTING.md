# Contributing

Use Python 3.13 and uv. Follow the setup and verification commands in README.md.

Branch from current main using `feature/phase-N-description` or `fix/description`. Keep commits focused and use conventional prefixes such as `feat(domain):`, `fix(sessions):`, `test:`, and `docs:`.

Open a pull request against main. Include scope, verification evidence, outstanding risks, and the relevant phase acceptance checklist. Require passing CI and review before merge. The maintainer must configure main branch protection in GitHub; CI configuration alone does not enforce protection.

Use semantic versioning; pre-1.0 versions mark completed engineering phases. Create a tag and release only after the phase is accepted and merged. Keep the changelog current. Preserve LICENSE and NOTICE.
