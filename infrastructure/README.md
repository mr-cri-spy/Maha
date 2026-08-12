# MAHA production deployment scaffolding.

## Topology
# Cloudflare (DNS/HTTPS/WAF) in front of:
#   employee.mashnu.com -> Next.js (frontend, port 3000)
#   api.mashnu.com      -> FastAPI (backend, port 8000)
#   docs.mashnu.com     -> documentation
#   admin.mashnu.com    -> admin panel (future)
# Data layer: PostgreSQL + pgvector, Redis, object storage (R2/S3).
# Async: Celery worker (shares the backend image).
#
# Target: one small VPS with Docker, or managed services (Settings §30).
# No Kubernetes for the MVP (Settings §19).

## Deploy steps (mirrors Settings §22 CD pipeline)
# 1. Merge PR -> GitHub Actions builds Docker images, tags version.
# 2. Push images to registry.
# 3. Deploy to staging, run migrations (alembic upgrade head), smoke tests.
# 4. Manual approval -> production deploy.
# 5. Backups enabled immediately; restore tested.
