# MAHA — Mashnu AI Employee

MAHA is an AI Employee / AI Workforce platform. The first production employee is **Maya**, a Marketing AI Employee, built on a reusable AI Employee Engine.

- Product spec: `docs/00_MASTER_SPEC.md`
- Implementation checklist: `docs/PROJECT_IMPLEMENTATION_CHECKLIST.md`
- Decision log: `docs/DECISIONS.md`

## Repository Structure

```
docs/              Product & engineering specifications
frontend/          Next.js + TypeScript + Tailwind + shadcn/ui
backend/           FastAPI modular monolith (config/, app/, alembic/, tests/)
workers/           Celery worker application
infrastructure/    Deployment & infrastructure configuration
scripts/           Development & ops scripts
docker/            Dockerfiles
tests/             Cross-cutting integration test suite (root level)
.env.example       Environment variable template
docker-compose.yml Local development stack
```

## Quick Start (local development)

Requirements: Python 3.11+, Node.js 20+, Docker (optional for local services).

### Backend

```sh
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp ../.env.example .env
uvicorn app.main:app --reload --port 8000
```

Health check: `GET http://localhost:8000/health`

### Frontend

```sh
cd frontend
npm install
npm run dev
```

### Workers (Celery)

```sh
cd backend
source .venv/bin/activate
cd ..
celery -A workers.celery_app:celery_app worker --loglevel=info
```

### Full stack

```sh
docker compose up --build
```

## Checks

Run the full verification suites before committing (same as CI):

```sh
./scripts/check-backend.sh     # ruff, mypy, pytest, alembic
./scripts/check-frontend.sh    # eslint, tsc, vitest, next build
```

## Development Workflow

- Feature branches + Pull Requests into `main` (see `docs/PROJECT_IMPLEMENTATION_CHECKLIST.md` Phase 0).
- CI runs lint, type checks, tests, and security scans on every PR (`.github/workflows/ci.yml`).
- Never commit secrets; use `.env.example` as the template.
- Phase checkpoints are tagged in git (e.g., `phase-1-foundation`).
