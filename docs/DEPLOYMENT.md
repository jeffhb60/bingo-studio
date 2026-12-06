# Deployment plan

Phase 0 is local development only. Bind Uvicorn to 127.0.0.1; /health is liveness and not database readiness. No production configuration is provided.

Phase 8 target: Docker Compose on a Linux host, HTTPS reverse proxy (Caddy or Nginx), FastAPI container, PostgreSQL persistent storage, off-host encrypted backups. Restrict network exposure to the reverse proxy. Run migrations as a single controlled release step before application rollout, not independently in each worker. Test DB readiness, logging, monitoring, backups, restoration, rollback and concurrent workers in staging. Define backup retention and recovery objectives before release.

Do not expose the development server or enable production users until security and deployment acceptance passes.
